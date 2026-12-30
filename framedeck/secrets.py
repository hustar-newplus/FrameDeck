"""API Key 的本机加密保存（Windows DPAPI）。

思路：
* 用 Windows 自带的 DPAPI（CryptProtectData）加密，作用域是「当前 Windows 用户」。
  密文只有同一台机器上的同一个 Windows 用户能解开；把 FrameDeck_Data / settings.json
  拷给别人、传到网盘或换一台电脑 → 解不开，只是一串乱码。
* 磁盘上的格式：``dpapi:v1:<base64>``。
* 老版本留下的明文 Key 仍能读入（unprotect 对不带前缀的原样返回），下一次保存设置时
  会自动加密写回（见 config.load_settings / save_settings）。
* 不是 Windows（例如源码在别的系统上跑）或系统加密失败时，退回明文，不至于把 Key 弄丢。

这里只做「静态保存」的加密与解密；Key 只会被 ai.py 放进 Authorization 请求头发给
用户自己填的接口地址（远程强制 https、不跟随重定向），不会写到日志、草稿、清单里。
"""
from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes

PREFIX = "dpapi:v1:"
# 附加熵：让别的程序（哪怕同一用户）不能只靠 DPAPI 就随手解开这段密文
_ENTROPY = b"FrameDeck.APIKey.v1"
_UI_FORBIDDEN = 0x01


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


if sys.platform == "win32":
    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _kernel32.LocalFree.restype = ctypes.c_void_p
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]


def _blob(data: bytes):
    """把 bytes 装进 DATA_BLOB，同时返回底层缓冲区防止被 GC 回收。"""
    buf = ctypes.create_string_buffer(data, len(data))
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def available() -> bool:
    return sys.platform == "win32"


def is_protected(stored: str) -> bool:
    return str(stored or "").startswith(PREFIX)


def protect(secret: str) -> str:
    """把明文 Key 加密成 ``dpapi:v1:<b64>``；空串原样返回；非 Windows / 失败时退回明文。"""
    s = str(secret or "")
    if not s or s.startswith(PREFIX) or sys.platform != "win32":
        return s
    try:
        data_in, _keep1 = _blob(s.encode("utf-8"))
        entropy, _keep2 = _blob(_ENTROPY)
        out = _DATA_BLOB()
        ok = _crypt32.CryptProtectData(ctypes.byref(data_in), "FrameDeck API Key",
                                       ctypes.byref(entropy), None, None, _UI_FORBIDDEN, ctypes.byref(out))
        if not ok:
            return s
        try:
            enc = ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)
        return PREFIX + base64.b64encode(enc).decode("ascii")
    except Exception:  # noqa: BLE001
        return s


def unprotect(stored: str) -> str:
    """解密 ``dpapi:v1:<b64>``；不带前缀的原样返回（老明文）；解不开返回空串（绝不当成明文）。"""
    s = str(stored or "")
    if not s.startswith(PREFIX):
        return s
    if sys.platform != "win32":
        return ""
    try:
        enc = base64.b64decode(s[len(PREFIX):])
        data_in, _keep1 = _blob(enc)
        entropy, _keep2 = _blob(_ENTROPY)
        out = _DATA_BLOB()
        ok = _crypt32.CryptUnprotectData(ctypes.byref(data_in), None, ctypes.byref(entropy),
                                         None, None, _UI_FORBIDDEN, ctypes.byref(out))
        if not ok:
            return ""
        try:
            raw = ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)
        return raw.decode("utf-8")
    except Exception:  # noqa: BLE001
        return ""


def redact(text: str, *secrets_: str) -> str:
    """把文本里出现的 Key 换成 ***（用于错误信息，避免 Key 被显示 / 复制出去）。"""
    out = str(text or "")
    for sec in secrets_:
        s = str(sec or "").strip()
        if len(s) >= 4 and s in out:
            out = out.replace(s, "***")
    return out
