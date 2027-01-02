"""Backend of the 🇹🇷 window, mounted by Hermes at /api/plugins/kayl-turkish-autoupdate/ on this computer."""
import asyncio
import os
import re
import sys
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
# After an update of this plugin Hermes loads this file again in the same process, where the modules of the version before
# are still in memory. They would not fit this file.
if f"version: {getattr(sys.modules.get('ktalib'), 'VERSION', '')}" not in (ROOT / "plugin.yaml").read_text(encoding="utf-8").splitlines():
    for name in [m for m in sys.modules if m == "ktalib" or m.startswith("ktalib.")]:
        del sys.modules[name]
from ktalib import approval, auto, builder, launch, ledger, updater  # noqa: E402
from ktalib.common import Context, KtaError, lock, own_version, read_pack, version_key  # noqa: E402
from ktalib.releases import newest_plugin  # noqa: E402

PLUGIN = "kayl-turkish-autoupdate"
RELAYED = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip", "cf-connecting-ip", "true-client-ip", "via")


def from_this_computer(request: Request):
    """On top of Hermes' own sign-in, which has already accepted the request: only a program on this computer may use this
    API. What changes the installation is asked again on this computer's screen (ktalib.approval)."""
    peer = request.client.host if request.client else ""  # Hermes' plugin host passes no address; the headers it does pass
    if peer not in ("", "127.0.0.1", "::1", "::ffff:127.0.0.1") or any(request.headers.get(h) for h in RELAYED):
        raise HTTPException(403, "Bu pencere yalnızca Hermes'in kurulu olduğu bilgisayarda kullanılabilir.")


router = APIRouter(dependencies=[Depends(from_this_computer)])
_guard = threading.Lock()
_current = {"thread": None, "job": None}


def context():
    from hermes_constants import get_hermes_home
    home = Path(get_hermes_home())
    if home.parent.name == "profiles":  # the program and the language pack belong to the computer, not to one agent
        home = home.parent.parent
    return Context(home)


def ask(messages):
    """The user's active model through Hermes: its credentials, its quota. This plugin never sees a key.
    A gateway that serves several profiles lets work outside a chat read keys only inside its own profile's scope."""
    from agent.plugin_llm import PluginLlm
    from hermes_constants import get_hermes_home
    from tui_gateway.launch_profile_policy import launch_profile_runtime_scope
    with launch_profile_runtime_scope(get_hermes_home()):
        return PluginLlm(plugin_id=PLUGIN).complete(messages, temperature=0.2, max_tokens=8000, timeout=300,
                                                    purpose="Turkish interface translation").text


def alive(pid):
    if pid == os.getpid():
        t = _current["thread"]
        return bool(t and t.is_alive())
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
        k.CloseHandle(ctypes.c_void_p(h))
        return code.value == 259
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def job_state(ctx):
    j = auto.Job(ctx).read()
    if j.get("status") in auto.ACTIVE and not alive(j.get("pid", 0)) and time.time() - j.get("at", 0) > 15:
        j["status"] = "interrupted"  # Hermes was closed, or the power failed
    if j.get("status") == "approval" and not builder.packages(ctx).get(j.get("tag")):
        j["status"] = "idle"
    if "compare" in j.get("steps", []) and j.get("status") in ("failed", "cancelled", "interrupted"):
        # An old failure must not stand beside a package that is ready now, nor after an update of this plugin that may cure it.
        target = auto.decide(ctx, online=False)
        if target["target"] != j.get("tag") or target["action"] != "prepare" or j.get("made_by") != own_version():
            j["status"] = "idle"
        else:
            j["phase"] = "prepare"
    j["step_names"] = auto.STEPS
    return j


def last_backup(ctx):
    """The backup "go back" uses, if it is certainly unchanged."""
    path = newest_backup(ctx)
    return path if path and ledger.proves(ctx, path) else None


def newest_backup(ctx):
    """Of an installation that was cut off (power failure), else of the last finished one."""
    pending = (ctx.state.get("pending") or {}).get("backup")
    if pending and (Path(pending) / "backup.json").exists():
        return pending
    raw = auto.Job(ctx).read()
    if raw.get("status") == "installing" and not alive(raw.get("pid", 0)):
        started = time.strftime("%Y%m%dT%H%M%S", time.localtime(raw["started"]))
        cut_off = [p.parent for p in (ctx.state_dir / "backups").glob("*/backup.json") if p.parent.name >= started]
        if cut_off:
            return str(max(cut_off))
    path = (ctx.state.get("installed") or {}).get("backup")
    return path if path and (Path(path) / "backup.json").exists() else None


def support_url(ctx):
    url = str(ctx.cfg.get("support_url") or "").strip()
    return url if re.match(r"https://[\w.-]+\.\w+(/|$)", url) else ""


def status(online):
    ctx = context()
    try:
        d = auto.decide(ctx, online=online)
    except KtaError as e:
        if not online:
            raise
        d = {**auto.decide(ctx, online=False), "warning": str(e)}
    backup = last_backup(ctx)
    return {**d, "plugin": plugin_state(ctx, online), "job": job_state(ctx), "support_url": support_url(ctx), "backup_refused": bool(not backup and newest_backup(ctx)),
            "backup_from": builder.load_json(Path(backup) / "backup.json")["from"] if backup else None}


def plugin_state(ctx, online):
    """This plugin's own version, and a newer published one. Hermes itself installs it (the window asks Hermes)."""
    if online:
        try:
            ctx.save_state(plugin_latest=newest_plugin(ctx))
        except (KtaError, OSError):
            pass  # not reachable: what was known stays
    latest = ctx.state.get("plugin_latest") or ""
    newer = bool(latest) and version_key(latest) > version_key("v" + own_version())
    return {"version": own_version(), "latest": latest if newer else None, "repo": auto.PROJECT, "git": (ROOT / ".git").exists()}


def busy(ctx):
    return job_state(ctx)["status"] in auto.ACTIVE


async def call(fn, *args):
    try:
        return await asyncio.to_thread(fn, *args)
    except KtaError as e:
        raise HTTPException(409, str(e)) from None


@router.get("/status")
async def get_status():
    return await call(status, False)


@router.post("/check")
async def check():
    return await call(status, True)


@router.get("/job")
async def get_job():
    return await call(lambda: job_state(context()))


def installed_pack():
    """The Turkish texts installed on this computer, for a window that is connected to another machine's Hermes."""
    ctx = context()
    if not updater.pack_fits(ctx, updater.installed_version(ctx)):
        return {"translations": {}}
    return {"translations": read_pack(ctx.locale_file)}


@router.get("/pack")
async def get_pack():
    return await call(installed_pack)


def begin_prepare():
    ctx = context()
    with _guard:
        if busy(ctx):
            raise KtaError("Bir işlem zaten sürüyor.")
        d = auto.decide(ctx, online=False)
        if d["action"] in ("none", "external"):
            raise KtaError("Yapılacak bir güncelleme yok.")
        job = auto.Job(ctx)
        t = threading.Thread(target=auto.prepare, args=(ctx, d["target"], d["mode"], ask, job), name="kayl-turkish", daemon=True)
        _current.update(thread=t, job=job)
        t.start()
    time.sleep(0.3)
    return job_state(ctx)


@router.post("/prepare")
async def prepare():
    return await call(begin_prepare)


@router.post("/cancel")
async def cancel():
    if _current["job"]:
        _current["job"].cancel.set()
    return await call(lambda: job_state(context()))


def make_plan():
    ctx = context()
    d = auto.decide(ctx, online=False)
    if d["action"] != "approve":
        raise KtaError("Onaylanacak hazır bir paket yok.")
    p = updater.plan(ctx, d["target"], d["mode"], will_close=True)
    f = ctx.work(d["target"]) / "report.json"
    r = builder.load_json(f) if f.exists() else {}
    m = builder.load_json(builder.packages(ctx)[d["target"]] / "manifest.json")
    return {k: p[k] for k in ("tag", "mode", "installed", "blocked", "notes", "commit", "approval_code")} | {
        "counts": r.get("counts") or m.get("counts"), "keys": m["keys"], "patches": r.get("patches") or {},
        "desktop_files": r.get("desktop_files")}


@router.get("/plan")
async def plan():
    return await call(make_plan)


def begin_install(code):
    ctx = context()
    with _guard:
        if busy(ctx):
            raise KtaError("Bir işlem zaten sürüyor.")
        d = auto.decide(ctx, online=False)
        if d["action"] != "approve":
            raise KtaError("Onaylanacak hazır bir paket yok.")
        p = updater.examine(ctx, d["target"], d["mode"], will_close=True)
        if p["blocked"]:
            raise KtaError(" ".join(p["blocked"]))
        approval.check(ctx, "install", p["facts"], code)  # used up where the question is asked: here (pack) or in the updater
        job = auto.Job(ctx)
        if p["mode"] == "pack":  # one file, Hermes stays open
            job.start("installing", ["confirm", "backup", "install", "check"], tag=p["tag"], mode="pack")
            try:
                with lock(ctx):
                    r = updater.install(ctx, p["tag"], "pack", code, lambda t: job.write(detail=t))
                job.write(status="done", fraction=1, detail="", backup=r["backup"])
            except approval.Declined as e:
                job.write(status="cancelled", error=str(e))
            except KtaError as e:
                job.write(status="failed", error=str(e))
            return job_state(ctx)
        job.start("installing", ["confirm", "close", "backup", "install", "check", "reopen"], tag=p["tag"], mode=p["mode"])
        job.write(pid=launch.start(ctx, "--tag", p["tag"], "--mode", p["mode"], "--approval", code))
    return job_state(ctx)


@router.post("/install")
async def install(body: dict = Body(...)):
    return await call(begin_install, body.get("approval_code"))


def make_rollback_plan():
    ctx = context()
    backup = last_backup(ctx)
    if not backup:
        raise KtaError("Geri dönülecek bir yedek yok.")
    p = updater.rollback_plan(ctx, backup)
    return {k: p[k] for k in ("from", "to", "mode", "at", "approval_code")}


@router.get("/rollback-plan")
async def rollback_plan():
    return await call(make_rollback_plan)


def begin_rollback(code):
    ctx = context()
    with _guard:
        if busy(ctx):
            raise KtaError("Bir işlem zaten sürüyor.")
        backup = last_backup(ctx)
        if not backup:
            raise KtaError("Geri dönülecek bir yedek yok.")
        job, p = auto.Job(ctx), updater.examine_rollback(ctx, backup)
        approval.check(ctx, "rollback", p["facts"], code)
        pack = p["mode"] == "pack"
        job.start("rolling-back", ["confirm", "rollback"] if pack else ["confirm", "close", "rollback", "reopen"], tag=p["to"])
        if pack:
            try:
                with lock(ctx):
                    updater.rollback(ctx, backup, approved=updater.authorize_rollback(ctx, p, code))
                job.write(status="rolled-back", restored=p["to"], fraction=1)
            except approval.Declined as e:
                job.write(status="cancelled", error=str(e))
            except KtaError as e:
                job.write(status="failed", error=str(e))
        else:
            job.write(pid=launch.start(ctx, "--rollback", backup, "--approval", code))
    return job_state(ctx)


@router.post("/rollback")
async def rollback(body: dict = Body(...)):
    return await call(begin_rollback, body.get("approval_code"))


@router.post("/seen")
async def seen():
    ctx = context()
    if not busy(ctx):
        auto.Job(ctx).write(seen=True)
    return {"ok": True}
