"""API keys on disk, encrypted with Windows DPAPI so only this Windows user can read them."""
import ctypes
import json
import os
from ctypes import wintypes


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _crypt(function, data):
    buffer = ctypes.create_string_buffer(data, len(data))
    source = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = _Blob()
    if not function(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


def load(folder):
    """Saved keys by provider name. Unreadable (for example copied from another PC) means none."""
    try:
        with open(os.path.join(folder, "keys.dat"), "rb") as f:
            return json.loads(_crypt(ctypes.windll.crypt32.CryptUnprotectData, f.read()))
    except (OSError, ValueError):
        return {}


def save(folder, keys):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "keys.dat"), "wb") as f:
        f.write(_crypt(ctypes.windll.crypt32.CryptProtectData, json.dumps(keys).encode("utf-8")))
