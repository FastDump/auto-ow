# -*- coding: utf-8 -*-
"""读写剪贴板（只用 ctypes，不装 pywin32）。"""
import ctypes

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040


def _api():
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    u.OpenClipboard.argtypes = [ctypes.c_void_p]
    u.GetClipboardData.restype = ctypes.c_void_p
    u.GetClipboardData.argtypes = [ctypes.c_uint32]
    u.SetClipboardData.restype = ctypes.c_void_p
    u.SetClipboardData.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    u.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint32]
    k.GlobalAlloc.restype = ctypes.c_void_p
    k.GlobalAlloc.argtypes = [ctypes.c_uint32, ctypes.c_size_t]
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = [ctypes.c_void_p]
    k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    return u, k


def get_text():
    """读剪贴板文本；不是文本就返回 None。"""
    try:
        u, k = _api()
        if not u.OpenClipboard(None):
            return None
        try:
            if not u.IsClipboardFormatAvailable(CF_UNICODETEXT):
                return None
            h = u.GetClipboardData(CF_UNICODETEXT)
            if not h:
                return None
            p = k.GlobalLock(h)
            if not p:
                return None
            try:
                return ctypes.wstring_at(p)
            finally:
                k.GlobalUnlock(h)
        finally:
            u.CloseClipboard()
    except Exception:
        return None


def set_text(text):
    """写剪贴板文本。"""
    try:
        u, k = _api()
        buf = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(buf)
        h = k.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, size)
        if not h:
            return False
        p = k.GlobalLock(h)
        ctypes.memmove(p, buf, size)
        k.GlobalUnlock(h)
        if not u.OpenClipboard(None):
            return False
        try:
            u.EmptyClipboard()
            u.SetClipboardData(CF_UNICODETEXT, h)      # 交给系统接管，不要 free
        finally:
            u.CloseClipboard()
        return True
    except Exception:
        return False
