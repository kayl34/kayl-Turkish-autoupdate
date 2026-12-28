#!/usr/bin/env python3
"""Kayl Turkish AutoUpdate - Turkish localization for Hermes Desktop, kept up to date.
Developed by İlkay Engin · Firstmoon Projects. Free, MIT.

  kta.py integrate                    add the 🇹🇷 button and window to Hermes Desktop (as an ordinary Hermes plugin)
  kta.py status                       installed version, package, last run
  kta.py check                        is there a new stable release? (read-only, no model call)
  kta.py prepare [TAG]                compare, reuse, list missing texts; builds the package when none is missing
  kta.py todo TAG [--limit N]         texts to translate, as JSON
  kta.py import TAG FILE              check and store translations {key: Turkish}
  kta.py test TAG [--full]            verify the package; --full builds Desktop in an isolated folder
  kta.py plan TAG --mode MODE         Turkish summary + approval code (changes nothing)
  kta.py install TAG --mode MODE --approval CODE     only after the user's explicit approval; asks on this computer's screen
  kta.py backups | rollback [DIR] [--restore-db]     going back also asks on this computer's screen
  kta.py export TAG DIR               hand the package to another guard or a remote machine
"""
import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ktalib import approval, builder, integrate, ledger, updater  # noqa: E402
from ktalib.common import Context, KtaError, load_json, lock, version_key  # noqa: E402
from ktalib.releases import fetch_releases, latest_stable  # noqa: E402


def log(text):
    print(text, file=sys.stderr, flush=True)


def newest(ctx):
    return latest_stable(fetch_releases(ctx.cfg["releases"]))["tag_name"]


def cmd_status(ctx, a):
    s = ctx.state
    return {"hermes": updater.installed_version(ctx), "installed_package": s.get("installed"),
            "packages": sorted(builder.packages(ctx), key=version_key), "processed": s["processed"],
            "core_update_owner": updater.core_owner(ctx), "next_candidate": s.get("next_candidate"), "unfinished": s.get("pending")}


def cmd_check(ctx, a):
    release = latest_stable(fetch_releases(ctx.cfg["releases"]))
    latest, current = release["tag_name"], updater.installed_version(ctx)
    tag = max(latest, current, key=version_key)
    done = ctx.state["processed"].get(tag, {}).get("status")
    if tag in builder.packages(ctx):
        done = "ready"
    if tag == current and updater.pack_fits(ctx, current):
        action = "none"
    else:
        action = {"ready": "ask-user", "no-desktop-change": "none", "needs-translation": "translate",
                  "patch-conflict": "fix-patches"}.get(done, "prepare")
    if a.quiet and action == "none":
        return None  # nothing to report: a scheduled run stays silent
    return {"installed": current, "latest_stable": latest, "published": release.get("published_at"),
            "target": tag, "action": action}


def cmd_prepare(ctx, a):
    tag = a.tag or newest(ctx)
    previous = ctx.state["processed"].get(tag, {})
    if not a.force and (tag in builder.packages(ctx) or previous.get("status") == "no-desktop-change"):
        return {"tag": tag, "status": previous.get("status", "ready"), "note": "zaten işlendi; tekrar yapılmadı"}
    with lock(ctx):
        r = builder.prepare(ctx, tag, log)
        if r["status"] == "no-desktop-change":  # the older package also fits this version
            compatible = ctx.state.get("compatible", {})
            compatible.setdefault(r["base"], [])
            if tag not in compatible[r["base"]]:
                compatible[r["base"]].append(tag)
            ctx.save_state(compatible=compatible)
        return r


def cmd_todo(ctx, a):
    path = ctx.work(a.tag) / "todo.json"
    if not path.exists():
        raise KtaError(f"{a.tag} için liste yok; önce 'prepare' çalıştırın.")
    todo = load_json(path)
    todo["total"] = len(todo["items"])
    todo["items"] = todo["items"][:a.limit]
    return todo


def cmd_import(ctx, a):
    with lock(ctx):
        return builder.import_translations(ctx, a.tag, a.file)


def cmd_test(ctx, a):
    pkg = builder.packages(ctx).get(a.tag)
    if not pkg:
        raise KtaError(f"{a.tag} için hazır paket yok.")
    with lock(ctx):
        result = builder.verify(ctx, pkg, builder.verified_repo(ctx, a.tag))
        if a.full:
            result["full"] = builder.full_test(ctx, a.tag, log)
    return result


def cmd_plan(ctx, a):
    p = updater.plan(ctx, a.tag, a.mode)
    print(builder.summary(ctx, a.tag))
    print(f"\nKurulu Hermes: {p['installed']}  ·  Kurulum türü: {a.mode}")
    for n in p["info"]:
        print("-", n)
    for n in p["notes"]:
        print("- Dikkat:", n)
    if p["blocked"]:
        print("\nKurulum şu an yapılamaz:")
        for b in p["blocked"]:
            print("-", b)
    else:
        print(f"\nOnay kodu: {p['approval_code']}  (yalnızca kullanıcı açıkça onaylarsa kullanılır)")


def cmd_install(ctx, a):
    with lock(ctx):
        return updater.install(ctx, a.tag, a.mode, a.approval, log)


def cmd_backups(ctx, a):
    return [{"dir": str(p.parent), "restorable": ledger.proves(ctx, p.parent), **{k: load_json(p)[k] for k in ("from", "target", "mode", "at")}}
            for p in sorted((ctx.state_dir / "backups").glob("*/backup.json"))]


def cmd_rollback(ctx, a):
    with lock(ctx):
        target = a.dir or (ctx.state.get("pending") or ctx.state.get("installed") or {}).get("backup")
        if not target:
            raise KtaError("Geri dönülecek bir kurulum yok. 'backups' ile yedekleri listeleyin.")
        return updater.rollback(ctx, target, a.restore_db)


def cmd_integrate(ctx, a):
    return integrate.integrate(ctx)


def cmd_export(ctx, a):
    return updater.export(ctx, a.tag, a.dir)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hermes-home")
    ap.add_argument("--state", help="work/packages/backups folder (default: <HermesHome>/kayl-turkish)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("integrate")
    sub.add_parser("status")
    sub.add_parser("check").add_argument("--quiet", action="store_true")
    p = sub.add_parser("prepare")
    p.add_argument("tag", nargs="?")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("todo")
    p.add_argument("tag")
    p.add_argument("--limit", type=int, default=80)
    p = sub.add_parser("import")
    p.add_argument("tag")
    p.add_argument("file")
    p = sub.add_parser("test")
    p.add_argument("tag")
    p.add_argument("--full", action="store_true")
    for name in ("plan", "install"):
        p = sub.add_parser(name)
        p.add_argument("tag")
        p.add_argument("--mode", choices=updater.MODES, default="pack")
        if name == "install":
            p.add_argument("--approval", required=True)
    sub.add_parser("backups")
    p = sub.add_parser("rollback")
    p.add_argument("dir", nargs="?")
    p.add_argument("--restore-db", action="store_true")
    p = sub.add_parser("export")
    p.add_argument("tag")
    p.add_argument("dir")
    a = ap.parse_args(argv)
    approval.terminal = True
    try:
        result = globals()[f"cmd_{a.cmd}"](Context(a.hermes_home, a.state), a)
    except KtaError as e:
        print(f"HATA: {e}", file=sys.stderr)
        return 1
    if result is not None:
        print(builder.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
