"""NTFS permissions of private folders (Windows only). On Windows `chmod` does not keep other accounts out.

A private folder grants access to exactly three: the current user, SYSTEM and the Administrators group, and takes nothing
from the drive above it (drives other than C: usually let every signed-in user read and change files).
"""
import ctypes
import os
import re
from ctypes import wintypes as w

DACL, PROTECTED, UNPROTECTED, FILE_OBJECT = 0x4, 0x80000000, 0x20000000, 1
_a = ctypes.WinDLL("advapi32", use_last_error=True)
_k = ctypes.WinDLL("kernel32", use_last_error=True)
_p = ctypes.c_void_p
_k.GetCurrentProcess.restype = w.HANDLE
_k.CloseHandle.argtypes = [w.HANDLE]
_k.LocalFree.argtypes = [_p]
_a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
_a.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, _p, w.DWORD, ctypes.POINTER(w.DWORD)]
_a.ConvertSidToStringSidW.argtypes = [_p, ctypes.POINTER(_p)]
_a.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.POINTER(_p), _p]
_a.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [_p, w.DWORD, w.DWORD, ctypes.POINTER(_p), _p]
_a.GetSecurityDescriptorDacl.argtypes = [_p, ctypes.POINTER(w.BOOL), ctypes.POINTER(_p), ctypes.POINTER(w.BOOL)]
_a.GetNamedSecurityInfoW.argtypes = [w.LPCWSTR, ctypes.c_int, w.DWORD, _p, _p, _p, _p, ctypes.POINTER(_p)]
_a.SetNamedSecurityInfoW.argtypes = [w.LPWSTR, ctypes.c_int, w.DWORD, _p, _p, _p, _p]
_sid = None


def _need(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def _done(code):
    if code:
        raise ctypes.WinError(code)


def user_sid():
    global _sid
    if _sid is None:
        token, size, text = w.HANDLE(), w.DWORD(), _p()
        _need(_a.OpenProcessToken(_k.GetCurrentProcess(), 0x8, ctypes.byref(token)))
        try:
            _a.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
            data = ctypes.create_string_buffer(size.value)
            _need(_a.GetTokenInformation(token, 1, data, size, ctypes.byref(size)))
        finally:
            _k.CloseHandle(token)
        _need(_a.ConvertSidToStringSidW(ctypes.cast(data, ctypes.POINTER(_p))[0], ctypes.byref(text)))
        _sid = ctypes.wstring_at(text)
        _k.LocalFree(text)
    return _sid


def read(path):
    """The access list as Windows' own text form (SDDL)."""
    descriptor, text = _p(), _p()
    _done(_a.GetNamedSecurityInfoW(str(path), FILE_OBJECT, DACL, None, None, None, None, ctypes.byref(descriptor)))
    try:
        _need(_a.ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, 1, DACL, ctypes.byref(text), None))
        out = ctypes.wstring_at(text)
        _k.LocalFree(text)
        return out
    finally:
        _k.LocalFree(descriptor)


def _write(path, sddl, flags):
    descriptor, present, dacl, default = _p(), w.BOOL(), _p(), w.BOOL()
    _need(_a.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ctypes.byref(descriptor), None))
    try:
        _need(_a.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(default)))
        _done(_a.SetNamedSecurityInfoW(str(path), FILE_OBJECT, DACL | flags, None, None, dacl, None))
    finally:
        _k.LocalFree(descriptor)


def protect(path):
    """Close `path` to every other account; what is or will be inside follows."""
    inside = "OICI" if os.path.isdir(path) else ""
    _write(path, "D:P" + "".join(f"(A;{inside};FA;;;{who})" for who in (user_sid(), "SY", "BA")), PROTECTED)


def inherit(path):
    """Give a moved file or folder the permissions of the folder it is in now (a move keeps the old ones)."""
    _write(path, "D:", UNPROTECTED)


def strangers(path):
    """Accounts besides the user, SYSTEM and Administrators that have any access. `*`: no access list at all."""
    text = read(path)
    entries = re.findall(r"\(([^;()]*);[^;()]*;[^;()]*;[^;()]*;[^;()]*;([^;()]+)[^()]*\)", text)
    if "NO_ACCESS_CONTROL" in text or not text.startswith("D:"):
        return ["*"]
    mine = {user_sid(), "SY", "BA", "OW", *(["LA"] if user_sid().endswith("-500") else [])}
    return sorted({who for kind, who in entries if kind != "D" and who not in mine})
