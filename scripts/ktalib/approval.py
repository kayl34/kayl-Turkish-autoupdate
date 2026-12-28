"""The user's consent to one installation or one rollback.

Two things are needed. A one-time code that belongs to exactly what was shown: operation, package, commit, installed version,
backup. And a "Yes" in a window of the operating system on this very computer, which neither a remote connection nor
another agent's request to the Hermes API can press. Without a screen on this computer the answer is no.
"""
import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import time

from .common import NO_WINDOW, KtaError, load_json, safe_env, write_json

VALID, ANSWER = 15 * 60, 120  # seconds a shown code is valid; seconds the question stays open
TITLE = "Kayl Turkish AutoUpdate"
terminal = False  # the command line sets this: a computer without a screen may answer in its own terminal


class Declined(KtaError):
    """The user said no, or did not answer. Nothing was changed."""


class Approved:
    """Consent given in this process, for one operation, good for one use."""

    def __init__(self, operation, facts):
        self.key, self.used = digest(operation, facts), False

    def fits(self, operation, facts):
        if self.used or self.key != digest(operation, facts):
            raise KtaError("Onay geçerli değil: onaydan sonra bir şey değişti. Hiçbir şey yapılmadı; yeniden onaylayın.")

    def use(self, operation, facts):
        self.fits(operation, facts)
        self.used = True


def digest(operation, facts):
    return hashlib.sha256(json.dumps([operation, facts], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _file(ctx, operation):
    return ctx.state_dir / f"approval-{operation}.json"


def offer(ctx, operation, facts):
    """A new code for what the user is shown now. It replaces the earlier one; only its hash is kept."""
    for old in ctx.state_dir.glob("approval-*.used"):
        if time.time() - old.stat().st_mtime > 2 * VALID:
            old.unlink(missing_ok=True)
    code = secrets.token_hex(16)
    write_json(_file(ctx, operation), {"code": hashlib.sha256(code.encode()).hexdigest(), "for": digest(operation, facts),
                                       "at": time.time()})
    return code


def check(ctx, operation, facts, code):
    """Refuse a code that is unknown, used, expired or given for something else. Does not use it up."""
    try:
        known = load_json(_file(ctx, operation))
    except (OSError, ValueError):
        known = {}
    given = hashlib.sha256(code.encode()).hexdigest() if isinstance(code, str) else ""
    if not given or not hmac.compare_digest(given, str(known.get("code", ""))):
        raise KtaError("Onay kodu geçerli değil veya daha önce kullanıldı. Özeti ('plan') yeniden gösterip açık onay alın.")
    if not 0 <= time.time() - known["at"] <= VALID:
        raise KtaError("Onayın süresi doldu. Özeti ('plan') yeniden gösterip açık onay alın.")
    if known["for"] != digest(operation, facts):
        raise KtaError("Onay geçerli değil: özet gösterildikten sonra bir şey değişti. Yeniden inceleyip onaylayın.")


def authorize(ctx, operation, facts, question, code):
    """Use the code up, then ask the person at this computer."""
    check(ctx, operation, facts, code)
    mark = ctx.state_dir / f"approval-{hashlib.sha256(code.encode()).hexdigest()[:32]}.used"
    try:
        os.close(os.open(mark, os.O_CREAT | os.O_EXCL | os.O_WRONLY))  # only one of two simultaneous attempts can create it
    except FileExistsError:
        raise KtaError("Onay kodu daha önce kullanıldı.") from None
    _file(ctx, operation).unlink(missing_ok=True)
    confirm(question)
    return Approved(operation, facts)


def confirm(question):
    """Return only after a real Yes."""
    text = question + f"\n\nYanıt verilmezse {ANSWER // 60} dakika sonra hiçbir şey yapılmadan kapanır."
    if os.name == "nt":
        yes = _windows(text)
    elif sys.platform == "darwin":
        yes = _program(["osascript", "-e", "on run a", "-e", "display dialog (item 1 of a) with title (item 2 of a) buttons "
                        '{"Hayır", "Evet"} default button "Hayır" cancel button "Hayır"', "-e", "end run", text, TITLE])
    elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        yes = _program(["zenity", "--question", "--default-cancel", "--no-markup", "--title", TITLE, "--text", text])
    else:
        yes = None
    if yes is None and os.name != "nt" and terminal and sys.stdin.isatty() and sys.stderr.isatty():
        print(question, file=sys.stderr)
        yes = input("Onaylıyorsanız EVET yazın: ").strip() == "EVET"
    if yes is None:
        raise Declined("Bu bilgisayarın ekranında onay sorulamadı. Uzak bağlantıdan veya arka plan hizmetinden kurulum ve geri "
                       "dönüş yapılamaz. Hiçbir şey değiştirilmedi.")
    if not yes:
        raise Declined("Onay penceresinde onay verilmedi. Hiçbir şey değiştirilmedi.")


def _program(cmd):
    if not shutil.which(cmd[0]):
        return None
    try:
        return subprocess.run(cmd, env=safe_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=ANSWER, creationflags=NO_WINDOW).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def _windows(text):
    """Windows' own message box. None when this process has no visible desktop (service, SSH)."""
    import ctypes
    from ctypes import wintypes as w
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetProcessWindowStation.restype = w.HANDLE
    user.GetUserObjectInformationW.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    flags, size = (w.DWORD * 3)(), w.DWORD()
    if not user.GetUserObjectInformationW(user.GetProcessWindowStation(), 1, flags, ctypes.sizeof(flags), ctypes.byref(size)) \
            or not flags[2] & 1:  # WSF_VISIBLE
        return None
    user.MessageBoxTimeoutW.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT, w.WORD, w.DWORD]
    # Yes/No, warning sign, "No" preselected, in front of other windows.
    answer = user.MessageBoxTimeoutW(None, text, TITLE, 0x4 | 0x30 | 0x100 | 0x10000 | 0x40000, 0, ANSWER * 1000)
    return None if answer == 0 else answer == 6
