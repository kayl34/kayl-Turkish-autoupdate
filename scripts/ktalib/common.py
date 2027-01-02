"""Shared helpers: configuration, processes, hashing, the language-pack file format. Standard library only."""
import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import threading
import time
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
# v1.0.8 but not the old date-style tags (v2026.9.24), which would otherwise look like the newest version.
STABLE = re.compile(r"^v(\d{1,3})\.(\d+)\.(\d+)$")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # started from Hermes there is no console: do not flash one
# Everything a program started by this tool gets from the environment. Only names on this list: API keys, session tokens and
# other secrets that Hermes keeps in its environment never reach a build, a test or any other child process.
SAFE_ENV = re.compile(
    r"PATH|PATHEXT|HOME|USER|LOGNAME|SHELL|TERM|LANG|LANGUAGE|LC_\w+|TZ|TMPDIR|TEMP|TMP|DISPLAY|WAYLAND_DISPLAY|XDG_\w+_(?:DIR|HOME|DIRS)"
    r"|SYSTEMROOT|SYSTEMDRIVE|WINDIR|COMSPEC|OS|USERNAME|USERPROFILE|USERDOMAIN|COMPUTERNAME|HOMEDRIVE|HOMEPATH|PUBLIC|APPDATA"
    r"|LOCALAPPDATA|PROGRAMDATA|ALLUSERSPROFILE|PROGRAMFILES(?:\(X86\))?|PROGRAMW6432|COMMONPROGRAM\w+(?:\(X86\))?|PSMODULEPATH"
    r"|NUMBER_OF_PROCESSORS|PROCESSOR_\w+|SSL_CERT_(?:FILE|DIR)|NODE_EXTRA_CA_CERTS|GIT_SSL_CAINFO|CURL_CA_BUNDLE|REQUESTS_CA_BUNDLE",
    re.I)
PROXY = re.compile(r"(?:HTTPS?|ALL|NO)_PROXY", re.I)
# Of Hermes' own variables only the ones that say *which* Hermes this is; they go to Hermes itself, not to builds.
WHICH_HERMES = re.compile(r"HERMES_(?:HOME|RUNTIME_DIR|DESKTOP_USER_DATA_DIR|DESKTOP_SKIP_PROTOCOL_REGISTRATION"
                          r"|DESKTOP_ISOLATED_BACKEND|DESKTOP_SKIP_QUIT_CONFIRM)")
PACK_LINE = re.compile(r'^("(?:[^"\\]|\\.)*"): ("(?:[^"\\]|\\.)*")$')


def own_version():
    f = SKILL / "plugin.yaml"  # the updater's own copy of the scripts has none
    m = re.search(r"^version: (\S+)", f.read_text(encoding="utf-8"), re.M) if f.exists() else None
    return m[1] if m else ""


class KtaError(Exception):
    """An expected failure with a message for the user. Nothing has been left half done when it is raised."""


def version_key(tag):
    m = STABLE.match(tag or "")
    if not m:
        raise KtaError(f"Kararlı bir sürüm etiketi değil: {tag!r} (beklenen biçim: v1.2.3)")
    return tuple(int(x) for x in m.groups())


def load_json(path):
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())  # after a power failure there is the old file or the new one, never an empty one
    os.replace(tmp, path)


def write_json(path, data, sort=False):
    write_text(path, json.dumps(data, ensure_ascii=False, indent=1, sort_keys=sort) + "\n")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class Stopped(Exception):
    """The user stopped the work."""


stop = threading.local()  # .event: set by whoever runs work that the user can stop


def end_tree(p):
    """End a program this tool started, with everything it started itself."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    p.kill()


def safe_env():
    """The part of this process' environment that child programs may see. A proxy address with a password in it is left out."""
    return {k: v for k, v in os.environ.items() if SAFE_ENV.fullmatch(k) or PROXY.fullmatch(k) and "@" not in v}


def run(cmd, cwd=None, env=None, check=True, timeout=1800, log=None, stdin=None, whole_env=None):
    """Run a command and return (exit code, output). With `log`, the output is also kept in that file.

    The program sees `safe_env()` plus `env`. `whole_env` replaces both; only starting and stopping Hermes itself uses it."""
    full_env = whole_env if whole_env is not None else {**safe_env(), **(env or {})}
    cmd = [str(c) for c in cmd]
    event, end = getattr(stop, "event", None), time.monotonic() + timeout
    try:
        with open(stdin or os.devnull, "rb") as source:
            p = subprocess.Popen(cmd, cwd=cwd, env=full_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 stdin=source, creationflags=NO_WINDOW, start_new_session=os.name != "nt")
    except FileNotFoundError:
        code, out = 127, f"komut bulunamadı: {cmd[0]}"
    else:
        late = stopped = False
        while True:
            try:
                raw = p.communicate(timeout=10 if late or stopped else 1 if event else max(end - time.monotonic(), 0.1))[0]
                break
            except subprocess.TimeoutExpired as e:
                if late or stopped:  # something outside the tree still holds the pipe
                    raw = e.stdout or b""
                    break
                stopped = bool(event and event.is_set())
                late = not stopped and time.monotonic() >= end
                if late or stopped:
                    end_tree(p)
            except BaseException:
                end_tree(p)
                raise
        code, out = p.returncode, raw.decode("utf-8", "replace")
        if late:
            code, out = 124, out + f"\nzaman aşımı ({timeout} sn)"
        if stopped:
            raise Stopped
    if log:
        write_text(log, out)
    if check and code:
        raise KtaError(f"Komut başarısız ({code}): {' '.join(cmd[:6])}\n{out.strip()[-1500:]}")
    return code, out


def git(repo, *args, check=True, env=None, timeout=900):
    return run(["git", "-C", repo, *args], check=check, env=env, timeout=timeout)


def remove_tree(path):
    """Delete a directory this tool created (links inside it are unlinked, never followed)."""
    def retry(func, p, _exc):
        for wait in (0, 1, 3, 6):  # read-only files, and files a virus scanner still holds
            time.sleep(wait)
            try:
                os.chmod(p, stat.S_IWRITE)
                return func(p)
            except FileNotFoundError:
                return None
            except PermissionError:
                continue
        raise KtaError(f"Dosya kullanımda, silinemedi: {p}")
    if Path(path).exists():
        try:
            shutil.rmtree(path, onexc=retry)
        except TypeError:  # Python < 3.12
            shutil.rmtree(path, onerror=retry)


def is_link(path):
    """A symbolic link or a Windows junction: something that leads elsewhere."""
    try:
        s = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(s.st_mode) or getattr(s, "st_reparse_tag", 0) == 0xA0000003


def inside(root, name):
    """The path of `name` (written with /) below `root`, or an error if it could lead anywhere else."""
    parts = name.split("/") if isinstance(name, str) else [""]
    odd = r'[\\:*?"<>|\x00-\x1f]|[ .]$' if os.name == "nt" else r"\x00"  # Windows: drive, stream, or a name it would change
    if any(p in ("", ".", "..") or re.search(odd, p) for p in parts):
        raise KtaError(f"Güvenli olmayan dosya yolu: {str(name)[:120]!r}")
    path = Path(root)
    for p in parts:
        path = path / p
        if is_link(path):
            raise KtaError(f"Bağlantı üzerinden dosya değiştirilmez: {path}")
    return path


def strangers(path):
    """Other accounts with access to `path`; also not empty when that cannot be found out."""
    if os.name != "nt":
        return ["*"] if os.stat(path).st_mode & 0o077 else []
    from . import winacl
    try:
        return winacl.strangers(path)
    except OSError as e:
        return [str(e)]


def private_dir(path):
    """Create `path` if needed and close it to the computer's other accounts, also on Windows. If that fails, the work stops."""
    path, why = Path(path), ""
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
        if os.name == "nt" and strangers(path):
            from . import winacl
            winacl.protect(path)
    except OSError as e:
        why = f"; {e}"
    open_to = strangers(path)
    if open_to:
        raise KtaError(f"Klasör bilgisayarın diğer hesaplarına kapatılamadı ({path}; erişimi olan: {', '.join(open_to)}{why}). "
                       "NTFS biçimli bir sürücü kullanın. İşlem durduruldu.")
    return path


def move(source, target):
    """Move a file or directory, also to another drive and with read-only files inside (plugin .git folders)."""
    source, target = Path(source), Path(target)
    try:
        os.rename(source, target)
        return
    except OSError:
        pass
    if is_link(source):  # the link itself goes, what it leads to stays
        if source.is_dir():
            shutil.copytree(source, target, symlinks=True)
            os.rmdir(source) if os.name == "nt" else os.unlink(source)
        else:
            shutil.copy2(source, target)
            os.unlink(source)
    elif source.is_dir():
        shutil.copytree(source, target, symlinks=True)
        remove_tree(source)
    else:
        shutil.copy2(source, target)
        os.chmod(source, stat.S_IWRITE)
        source.unlink()


def read_pack(path):
    """Strict reader for tr.desktop.yaml: one `"key": "text"` per line (JSON quoting, valid YAML)."""
    pack = {}
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise KtaError(f"{path}: UTF-8 biçiminde değil") from None
    for no, line in enumerate(text.split("\n"), 1):
        if not line.strip() or line.startswith("#"):
            continue
        m = PACK_LINE.match(line)
        if not m:
            raise KtaError(f"{path}:{no}: bozuk satır: {line[:80]!r}")
        try:
            key, value = json.loads(m[1]), json.loads(m[2])
        except ValueError as e:
            raise KtaError(f"{path}:{no}: bozuk metin: {e}") from None
        if key in pack:
            raise KtaError(f"{path}:{no}: anahtar iki kez geçiyor: {key}")
        pack[key] = value
    if not pack:
        raise KtaError(f"{path}: dil paketi boş")
    return pack


def find_hermes_home():
    cands = [os.environ.get("HERMES_HOME")]
    if os.environ.get("LOCALAPPDATA"):
        cands.append(os.path.join(os.environ["LOCALAPPDATA"], "hermes"))
    cands.append(os.path.expanduser("~/.hermes"))
    for c in cands:
        if c and (Path(c) / "config.yaml").exists():
            return Path(c)
    raise KtaError("Hermes klasörü bulunamadı. --hermes-home ile belirtin.")


class Context:
    """Resolved paths + configuration (config.default.json, overridden by <state>/config.json)."""

    def __init__(self, hermes_home=None, state=None):
        self.home = (Path(hermes_home) if hermes_home else find_hermes_home()).resolve()
        self.state_dir = Path(state).resolve() if state else self.home / "kayl-turkish"
        moved = self.state_dir / "location.json"  # {"state": DIR}: work and backups on another drive
        if not state and moved.exists():
            self.state_dir = Path(load_json(moved)["state"]).resolve()
        self.cfg = load_json(SKILL / "config.default.json")
        local = self.state_dir / "config.json"
        if local.exists():
            self.cfg.update(load_json(local))
        self.checkout = Path(self.cfg["checkout"]) if self.cfg.get("checkout") else self.home / "hermes-agent"
        self.locale_file = self.home / "locales" / "tr.desktop.yaml"
        self.state_file = self.state_dir / "state.json"

    @property
    def state(self):
        return load_json(self.state_file) if self.state_file.exists() else {"processed": {}, "installed": None}

    def save_state(self, **changes):
        s = self.state
        s.update(changes)
        write_json(self.state_file, s)

    def work(self, tag):
        return self.state_dir / "work" / tag

    def hermes_env(self):
        """For Hermes' own commands: which Hermes, nothing secret. Hermes reads its keys from its own files."""
        return {**{k: v for k, v in os.environ.items() if WHICH_HERMES.fullmatch(k)}, "HERMES_HOME": str(self.home)}

    def tool_env(self):
        """PATH with Hermes' own newest node and pnpm first, so no separate Node.js install is needed."""
        def number(p):
            return tuple(int(x) for x in re.findall(r"\d+", p.name)[:3])
        dirs = []
        for name in ("node", "pnpm"):
            found = sorted((self.home / "tools").glob(f"{name}-[0-9]*"), key=number)
            if found:
                dirs += [str(found[-1]), str(found[-1] / "bin")]
        return {"PATH": os.pathsep.join([*dirs, os.environ.get("PATH", "")])}

    def tool(self, name):
        return shutil.which(name, path=self.tool_env()["PATH"]) or name

    def hermes_python(self):
        """Python of the environment Hermes recorded for its install (for its own locale loader), or None."""
        for facts in sorted((self.home / "installs").glob("*/facts.json"), key=os.path.getmtime, reverse=True):
            env = Path(load_json(facts)["packages"]["venv"]["environment"])
            for py in (env / "Scripts" / "python.exe", env / "bin" / "python"):
                if py.exists():
                    return py
        return None


@contextlib.contextmanager
def lock(ctx):
    """One run at a time. The operating system holds the lock, so it is released even if a run is killed."""
    from . import ledger
    ledger.close(ctx)
    path = ctx.state_dir / "run.lock"
    with open(path, "a+") as fh:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise KtaError("Başka bir Türkçe paket işlemi sürüyor; bitmesini bekleyin.") from None
        yield
