"""Starting the independent updater and closing/reopening Hermes. Standard library only.

A running Hermes locks its own files on Windows, so the installation cannot run inside it: a copy of this skill, run by a
copy of Hermes' Python in the state folder, closes Hermes, installs, checks, goes back if needed, and opens Hermes again.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .common import NO_WINDOW, SKILL, WHICH_HERMES, KtaError, private_dir, remove_tree, run
from .updater import RELEASE, desktop_running, hermes_exe


def clean_env(ctx):
    """The user's own environment, for the updater and the Hermes it stops and opens again: a model key the user keeps there
    must still be there afterwards. The updater itself passes only `common.safe_env` on to builds, tests and Git."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("HERMES_", "PYTHON", "ELECTRON_", "VIRTUAL_ENV", "UV_")) or WHICH_HERMES.fullmatch(k)}
    return {**env, "HERMES_HOME": str(ctx.home), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def detached(cmd, env, cwd):
    """Start a program that outlives this process, its console and (Windows) its job object."""
    kw = {"env": env, "cwd": str(cwd), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
          "close_fds": True}
    cmd = [str(c) for c in cmd]
    if os.name != "nt":
        return subprocess.Popen(cmd, start_new_session=True, **kw)
    group = subprocess.CREATE_NEW_PROCESS_GROUP | NO_WINDOW
    try:
        return subprocess.Popen(cmd, creationflags=group | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kw)
    except PermissionError:  # the surrounding job forbids it
        return subprocess.Popen(cmd, creationflags=group, **kw)


def runner(ctx):
    """A private copy of the skill's scripts and of the Python that runs them: nothing the update replaces is in use."""
    root = ctx.state_dir / "runner"
    remove_tree(root)
    private_dir(root)  # the program that will run: no other account may change it
    shutil.copytree(SKILL, root / "skill", ignore=shutil.ignore_patterns("__pycache__", "dist", ".git", "tests"))
    source = Path(sys.base_prefix)
    if os.name != "nt" or not (source / "python.exe").exists():
        return Path(sys.executable), root / "skill"
    shutil.copytree(source, root / "python", ignore=shutil.ignore_patterns("__pycache__", "*.pdb", "include", "libs", "test",
                                                                           "site-packages", "Scripts"))
    return root / "python" / "python.exe", root / "skill"


def start(ctx, *args):
    python, skill = runner(ctx)
    return detached([python, "-B", skill / "scripts" / "worker.py", "--hermes-home", ctx.home, "--state", ctx.state_dir, *args],
                    clean_env(ctx), ctx.state_dir).pid


# ── closing and reopening (Windows source installation) ───────────────────────

def processes(ctx):
    """[(pid, program, command line)] of everything that runs from this Hermes home, except this updater."""
    code, out = run(["powershell", "-NoProfile", "-Command",
                     "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | Where-Object "
                     "{ $_.ExecutablePath } | ForEach-Object { \"$($_.ProcessId)`t$($_.ExecutablePath)`t"
                     "$(($_.CommandLine -replace '\\s+',' '))\" }"], check=False, timeout=60)
    if code:
        raise KtaError("Çalışan programlar okunamadı; Hermes'in kapandığı doğrulanamadı.")
    home, own = os.path.normcase(str(ctx.home)) + os.sep, os.path.normcase(str(ctx.state_dir)) + os.sep
    found = []
    for line in out.splitlines():
        pid, _, rest = line.partition("\t")
        path, _, args = rest.partition("\t")
        p = os.path.normcase(path)
        if pid.isdigit() and int(pid) != os.getpid() and p.startswith(home) and not p.startswith(own):
            found.append((int(pid), path, args))
    return found


def gateway_running(ctx):
    return any(re.search(r"\bgateway run\b", args) for _, _, args in processes(ctx))


def close(ctx, wait=40):
    """Ask Hermes to close; end what is left of it after `wait` seconds. Only programs of this Hermes home."""
    env = clean_env(ctx)
    if gateway_running(ctx):
        run([hermes_exe(ctx), "gateway", "stop"], cwd=ctx.home, whole_env=env, check=False, timeout=120)
    app = os.path.normcase(str(ctx.checkout / RELEASE / "Hermes.exe"))

    def mine():
        return [p for p in processes(ctx) if os.path.normcase(p[1]) == app
                or re.search(r"[\\/](python|hermes)[\w.]*\.exe$", p[1], re.I)]
    for pid, path, args in mine():
        if os.path.normcase(path) == app and "--type=" not in args:
            run(["taskkill", "/PID", pid], check=False, timeout=30)  # the same as closing its window
    end = time.time() + wait
    while mine() and time.time() < end:
        time.sleep(1)
    for pid, _, _ in mine():
        run(["taskkill", "/F", "/PID", pid], check=False, timeout=30)
    end = time.time() + 20
    while (mine() or desktop_running(ctx)) and time.time() < end:
        time.sleep(1)
    if mine() or desktop_running(ctx):
        raise KtaError("Hermes kapatılamadı; hiçbir şey değiştirilmedi.")


def reopen(ctx, gateway):
    env = clean_env(ctx)
    if gateway:
        run([hermes_exe(ctx), "gateway", "start"], cwd=ctx.home, whole_env=env, check=False, timeout=180,
            log=ctx.state_dir / "work" / "gateway-start.log")
    exe = ctx.checkout / RELEASE / "Hermes.exe"
    if exe.exists():
        detached([exe], env, exe.parent)
