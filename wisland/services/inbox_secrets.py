"""Persist mailbox credentials with the current Windows user's DPAPI key."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import json
import os

from ..core.config import DATA_DIR

ACCOUNTS_FILE = DATA_DIR / "inbox-accounts.dpapi"


class DataBlob(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("data", ct.c_void_p)]


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    crypt = ct.WinDLL("crypt32", use_last_error=True)
    release = ct.WinDLL("kernel32").LocalFree
    release.argtypes = (ct.c_void_p,)
    release.restype = ct.c_void_p
    transform = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    transform.argtypes = (ct.POINTER(DataBlob), ct.c_void_p, ct.c_void_p, ct.c_void_p, ct.c_void_p,
                          wt.DWORD, ct.POINTER(DataBlob))
    transform.restype = wt.BOOL
    buffer = ct.create_string_buffer(data)
    source = DataBlob(len(data), ct.addressof(buffer))
    target = DataBlob()
    if not transform(ct.byref(source), None, None, None, None, 1, ct.byref(target)):
        raise ct.WinError(ct.get_last_error())
    try:
        return ct.string_at(target.data, target.size)
    finally:
        release(target.data)


def protect(data: bytes) -> bytes:
    return _dpapi(data, True)


def unprotect(data: bytes) -> bytes:
    return _dpapi(data, False)


def load_accounts() -> dict:
    try:
        return json.loads(unprotect(ACCOUNTS_FILE.read_bytes()))
    except FileNotFoundError:
        return {}


def save_accounts(accounts: dict):
    payload = protect(json.dumps(accounts, ensure_ascii=False).encode("utf-8"))
    temp = ACCOUNTS_FILE.with_suffix(".tmp")
    try:
        temp.write_bytes(payload)
        os.replace(temp, ACCOUNTS_FILE)
    finally:
        temp.unlink(missing_ok=True)
