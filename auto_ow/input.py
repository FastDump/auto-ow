# -*- coding: utf-8 -*-
"""
输入通道。

新增一种实现只要三步：
  1. 继承 InputBase
  2. 写 mode = 数字
  3. 在类上加 @register
config.yaml 的 mode 填对应的数字即可，其它代码不用动。
"""
import ctypes
import ctypes.wintypes as wt
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if getattr(sys, "frozen", False):                     # 打包成 exe
    VENDOR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    VENDOR = os.path.join(os.path.dirname(HERE), "vendor")

DWORD = ctypes.c_uint32          # 不用 wintypes 的 DWORD/LONG，宽度更确定
LONG = ctypes.c_int32
ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


def load_keys():
    """键名 → 虚拟键码，优先用 vendor/main.py 里的表。"""
    try:
        from main import code_dict
        return dict(code_dict)
    except Exception:
        return {"shift": 16, "ctrl": 17, "alt": 18, "k": 75, "l": 76,
                "esc": 27, "enter": 13, "space": 32}


# ---------------------------------------------------------------- 工厂
_FACTORY = {}


def register(cls):
    """把实现注册进工厂，mode 就是配置里填的数字。"""
    _FACTORY[cls.mode] = cls
    return cls


def modes():
    return sorted(_FACTORY)


def create(mode, w, h):
    mode = int(mode)
    if mode not in _FACTORY:
        raise ValueError(f"没有 mode={mode} 的输入实现，可选：{modes()}")
    return _FACTORY[mode](w, h)


# ---------------------------------------------------------------- 接口
class InputBase:
    """所有输入实现必须提供的操作。"""
    mode = 0
    handle = None          # 设备句柄（win32 模式没有，日志里显示 -）

    def move(self, x, y):
        raise NotImplementedError

    def click(self):
        raise NotImplementedError

    def key(self, vk):
        raise NotImplementedError

    def text(self, s):
        raise NotImplementedError

    def paste(self):
        raise NotImplementedError

    def combo(self, vk, *mods):
        raise NotImplementedError

    def release_all(self):
        raise NotImplementedError


def handle_value(h):
    """设备句柄是指针，直接和 -1 比较永远不相等，这里统一转成整数判断。"""
    if h is None or not bool(h):
        return None
    try:
        v = ctypes.cast(h, ctypes.c_void_p).value
    except (TypeError, ValueError):
        return None
    if v in (0, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
        return None
    return v


# ---------------------------------------------------------------- yjs 硬件
@register
class YjsInput(InputBase):
    """mode 2：msdk.dll 硬件键鼠。"""
    mode = 2

    def __init__(self, w, h):
        if not os.path.exists(os.path.join(VENDOR, "msdk.dll")):
            raise RuntimeError("vendor 目录下找不到 msdk.dll")
        from main import YJS
        try:
            self.d = YJS(w, h, 1)          # 先按绝对模式初始化（会写好分辨率）
            self.d.move_flag = 0           # 之后改用瞬间移动，点得快
        except Exception as e:
            raise RuntimeError(f"打不开 USB 盒子（{e}）")
        self.handle = handle_value(getattr(self.d, "hdl", None))
        if self.handle is None:
            raise RuntimeError("msdk.dll 已加载，但没找到 USB 盒子"
                               f"（句柄 {getattr(self.d, 'hdl', None)!r}）")

    def move(self, x, y):
        self.d.MoveTo(int(x), int(y))

    def click(self):
        self.d.LeftClick()

    def key(self, vk):
        self.d.KeyDown(vk)
        time.sleep(0.04)
        self.d.KeyUp(vk)

    def text(self, s):
        keys = load_keys()
        for ch in s:                   # 全小写，不碰 shift，避免切到中文输入法
            vk = keys.get(ch.lower() if ch.isalpha() else ch)
            if vk is None:
                continue
            self.d.KeyDown(vk)
            time.sleep(0.015)
            self.d.KeyUp(vk)
            time.sleep(0.010)

    def paste(self):
        self.combo(86, 17)             # Ctrl+V

    def combo(self, vk, *mods):
        for m in mods:
            self.d.KeyDown(m)
        self.d.KeyDown(vk)
        time.sleep(0.02)
        self.d.KeyUp(vk)
        for m in reversed(mods):
            self.d.KeyUp(m)

    def release_all(self):
        try:
            self.d.objdll.M_ReleaseAllKey(self.d.hdl)
            self.d.objdll.M_ReleaseAllMouse(self.d.hdl)
        except Exception:
            pass


# ---------------------------------------------------------------- win32
class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", LONG), ("dy", LONG), ("mouseData", DWORD),
                ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16),
                ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", ctypes.c_uint16),
                ("wParamH", ctypes.c_uint16)]


class _UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", DWORD), ("u", _UNION)]


@register
class Win32Input(InputBase):
    """mode 1：SendInput。"""
    mode = 1

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.u = ctypes.windll.user32
        self.u.SendInput.argtypes = [wt.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
        self.u.SendInput.restype = wt.UINT

    def _send(self, inp):
        if self.u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)) != 1:
            raise OSError("SendInput 失败")

    def _vk(self, vk, up=False):
        inp = _INPUT(type=1)
        inp.ki = _KEYBDINPUT(vk, 0, 0x0002 if up else 0, 0, 0)
        self._send(inp)

    def move(self, x, y):
        ax = int(round(x * 65535 / max(self.w - 1, 1)))
        ay = int(round(y * 65535 / max(self.h - 1, 1)))
        inp = _INPUT(type=0)
        inp.mi = _MOUSEINPUT(ax, ay, 0, 0x0001 | 0x8000, 0, 0)   # MOVE | ABSOLUTE
        self._send(inp)

    def click(self):
        for flag in (0x0002, 0x0004):                             # LEFTDOWN / LEFTUP
            inp = _INPUT(type=0)
            inp.mi = _MOUSEINPUT(0, 0, 0, flag, 0, 0)
            self._send(inp)

    def key(self, vk):
        self._vk(vk, False)
        time.sleep(0.04)
        self._vk(vk, True)

    def text(self, s):
        for ch in s:
            for up in (False, True):                              # Unicode，不经输入法
                inp = _INPUT(type=1)
                inp.ki = _KEYBDINPUT(0, ord(ch), 0x0004 | (0x0002 if up else 0), 0, 0)
                self._send(inp)

    def paste(self):
        self.combo(86, 17)                                        # Ctrl+V

    def combo(self, vk, *mods):
        for m in mods:
            self._vk(m, False)
        self._vk(vk, False)
        time.sleep(0.02)
        self._vk(vk, True)
        for m in reversed(mods):
            self._vk(m, True)

    def release_all(self):
        for vk in (16, 17, 18, 32, 87, 65, 83, 68):               # shift ctrl alt space wasd
            self._vk(vk, True)
        for flag in (0x0004, 0x0010):                             # 左键 / 右键抬起
            inp = _INPUT(type=0)
            inp.mi = _MOUSEINPUT(0, 0, 0, flag, 0, 0)
            self._send(inp)
