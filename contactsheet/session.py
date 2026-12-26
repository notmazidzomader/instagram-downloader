"""Keeps the Instagram sign-in cookie, encrypted for this Windows user."""

import http.cookiejar
import json
import os

from . import paths

# Cookies that make up a signed-in browser session. Nothing else is kept.
WANTED = ("sessionid", "ds_user_id", "csrftoken", "mid", "ig_did", "datr", "rur")


def _file():
    return paths.data_dir() / "session.dat"


def _dpapi(function, data):
    """Encrypt or decrypt with the Windows account's own key."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    call = getattr(crypt32, function)
    call.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                     ctypes.POINTER(Blob)]
    call.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    source = ctypes.create_string_buffer(data, len(data))
    result = Blob()
    ok = call(ctypes.byref(Blob(len(data), ctypes.addressof(source))),
              None, None, None, None, 0x1, ctypes.byref(result))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


def pick(cookies):
    """Reduce browser cookies to the ones we need; {} if not signed in."""
    kept = {k: cookies[k] for k in WANTED if cookies.get(k)}
    return kept if kept.get("sessionid") else {}


def save(cookies):
    """Store the sign-in. Returns False if it can only last until we close."""
    data = json.dumps(cookies).encode()
    try:
        if paths.WINDOWS:
            data = _dpapi("CryptProtectData", data)
        paths.write_atomic(_file(), data)
        if not paths.WINDOWS:
            os.chmod(_file(), 0o600)
        return True
    except (OSError, AttributeError):
        return False


def load():
    try:
        data = _file().read_bytes()
        if paths.WINDOWS:
            data = _dpapi("CryptUnprotectData", data)
        return pick(json.loads(data))
    except (OSError, ValueError, AttributeError):
        return {}


def clear():
    try:
        _file().unlink()
    except FileNotFoundError:
        pass


def from_cookies_txt(path):
    """Read a cookies.txt file exported by a browser add-on."""
    jar = http.cookiejar.MozillaCookieJar()
    jar.load(path, ignore_discard=True, ignore_expires=True)
    return pick({c.name: c.value for c in jar
                 if c.domain.lstrip(".").endswith("instagram.com")})
