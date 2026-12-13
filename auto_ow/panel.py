# -*- coding: utf-8 -*-
"""状态面板、全局热键、前台窗口这些 Win32/UI 相关的东西。"""
import ctypes
import ctypes.wintypes as wt
import os
import threading
import time
import tkinter as tk

HUD = "#0b1119"          # 面板底色（暗蓝黑，配 alpha 半透明）
HUD_DIM = "#7c8794"      # 次要文字
TEXT, DIM = "#eaeaef", "#7e848f"
GREEN, AMBER, RED = "#3ddc84", "#e8b33c", "#e05555"
ACCENT = "#59c2ff"       # 计数用的高亮色
FONT = "Microsoft YaHei UI"
DWORD = ctypes.c_uint32


# ---------------------------------------------------------------- 基础
def set_dpi_aware():
    """截图和坐标都用真实像素，125% 缩放下也不会点偏。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def foreground_window():
    """(前台窗口句柄, 标题)"""
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    n = u.GetWindowTextLengthW(h)
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, buf, n + 1)
    return int(h or 0), buf.value


def restore_focus(hwnd):
    try:
        u = ctypes.windll.user32
        u.SetForegroundWindow.argtypes = [wt.HWND]
        u.SetForegroundWindow(wt.HWND(hwnd))
    except Exception:
        pass


_win_cache = {"pid": None, "hwnd": 0, "at": 0.0}
_focus_at = 0.0


def _pid_of(hwnd):
    u = ctypes.windll.user32
    u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.c_void_p]
    u.GetWindowThreadProcessId.restype = wt.DWORD
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def find_game_window(pid=0):
    """游戏窗口：给了 pid 就按进程匹配，否则按标题匹配。结果缓存 2 秒。"""
    c = _win_cache
    if c["hwnd"] and c["pid"] == pid and time.time() - c["at"] < 2.0:
        hwnd = c["hwnd"]
        # 句柄可能被系统回收复用，必须再确认是不是同一个进程
        if (ctypes.windll.user32.IsWindow(wt.HWND(hwnd))
                and (not pid or _pid_of(hwnd) == pid)):
            return hwnd
    u = ctypes.windll.user32
    u.IsWindowVisible.argtypes = [wt.HWND]
    u.IsWindowVisible.restype = wt.BOOL
    u.GetWindowTextLengthW.argtypes = [wt.HWND]
    u.GetWindowTextLengthW.restype = ctypes.c_int
    u.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    u.GetWindowTextW.restype = ctypes.c_int
    hit = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not u.IsWindowVisible(hwnd):
            return True
        n = u.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(hwnd, buf, n + 1)
            t = buf.value
            if "守望先锋" in t or "overwatch" in t.lower():
                hit.append(hwnd)
                return False
        return True

    u.EnumWindows(cb, 0)
    found = 0
    if pid:
        for h in hit:
            if _pid_of(h) == pid:
                found = h
                break
    if not found and hit:
        found = hit[0]

    _win_cache.update(pid=pid, hwnd=found, at=time.time())
    return found


def focus_window(hwnd):
    """把窗口强行拉到前台。Windows 的前台锁很难缠，这里用组合拳。"""
    u = ctypes.windll.user32
    k = ctypes.windll.kernel32
    u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    u.GetForegroundWindow.restype = wt.HWND
    u.SetForegroundWindow.argtypes = [wt.HWND]
    u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.c_void_p]
    u.GetWindowThreadProcessId.restype = wt.DWORD
    u.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    u.BringWindowToTop.argtypes = [wt.HWND]
    u.SetFocus.argtypes = [wt.HWND]
    u.SwitchToThisWindow.argtypes = [wt.HWND, wt.BOOL]

    def switch():
        fg = u.GetForegroundWindow()
        tid_fg = u.GetWindowThreadProcessId(fg, None)
        tid_me = k.GetCurrentThreadId()
        u.AttachThreadInput(tid_fg, tid_me, True)
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        u.SetFocus(hwnd)
        u.AttachThreadInput(tid_fg, tid_me, False)
        return u.GetForegroundWindow() == hwnd

    try:
        u.ShowWindow(hwnd, 9)                 # SW_RESTORE（只对最小化的窗口有效）
        if switch():
            return True
        u.SwitchToThisWindow(hwnd, True)
        return u.GetForegroundWindow() == hwnd
    except Exception:
        return False


def focus_game(pid=0):
    """游戏不在前台就切过去。返回 (状态, 说明)，状态是 ok/same/fail/none。

    前台只要是游戏进程的窗口就算在前台，不会反复抢；
    抢失败也最多每秒试一次，避免一直最小化/还原把游戏卡住。
    """
    global _focus_at
    hwnd = find_game_window(pid)
    if not hwnd:
        return "none", "没找到窗口"

    u = ctypes.windll.user32
    fg = u.GetForegroundWindow()
    if fg == hwnd or (pid and _pid_of(fg) == pid):
        return "same", f"hwnd={hwnd:#x}"

    if time.time() - _focus_at < 1.0:
        return "same", "刚试过，等 1 秒"

    _focus_at = time.time()
    ok = focus_window(hwnd)
    return ("ok" if ok else "fail"), f"目标={hwnd:#x} 切完前台={u.GetForegroundWindow():#x}"


_fg_timeout = None


def _fg_api():
    u = ctypes.windll.user32
    u.SystemParametersInfoW.argtypes = [wt.UINT, wt.UINT,
                                        ctypes.c_void_p, wt.UINT]
    return u


def unlock_foreground(marker):
    """把前台锁超时临时设为 0，原值写进 marker，异常退出后下次启动能恢复。"""
    global _fg_timeout
    try:
        u = _fg_api()
        v = ctypes.c_uint32(0)
        if u.SystemParametersInfoW(0x2000, 0, ctypes.byref(v), 0):
            _fg_timeout = v.value
            try:
                with open(marker, "w", encoding="utf-8") as f:
                    f.write(str(v.value))
            except OSError:
                pass
        u.SystemParametersInfoW(0x2001, 0, ctypes.c_void_p(0), 0)
        return _fg_timeout
    except Exception:
        return None


def restore_foreground_lock(marker):
    """把前台锁超时改回 marker 里记的值（正常退出和上次异常退出都会走这里）。"""
    global _fg_timeout
    old = _fg_timeout
    try:
        with open(marker, "r", encoding="utf-8") as f:
            old = int(f.read().strip())
    except (OSError, ValueError):
        pass
    if old is None:
        return
    try:
        _fg_api().SystemParametersInfoW(0x2001, 0, ctypes.c_void_p(old), 0)
    except Exception:
        return
    try:
        os.remove(marker)
    except OSError:
        pass


def show_error(text, title="启动失败"):
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
    except Exception:
        pass


# ---------------------------------------------------------------- 热键
class Hotkeys:
    """注册到消息窗口，游戏在前台也能收到。"""
    WM_HOTKEY = 0x0312

    def __init__(self):
        u = ctypes.windll.user32
        u.CreateWindowExW.restype = wt.HWND
        u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, wt.HWND, wt.HMENU,
                                      wt.HINSTANCE, wt.LPVOID]
        u.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
        u.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
        u.PeekMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND,
                                   wt.UINT, wt.UINT, wt.UINT]
        u.DestroyWindow.argtypes = [wt.HWND]
        self.u = u
        self.hwnd = u.CreateWindowExW(0, "STATIC", "hotkey", 0, 0, 0, 0, 0,
                                      wt.HWND(-3), None, None, None)   # HWND_MESSAGE
        self.ok_toggle = bool(u.RegisterHotKey(self.hwnd, 1, 0, 0x70))       # F1 暂停/继续
        self.ok_quit = bool(u.RegisterHotKey(self.hwnd, 2, 0, 0x73))         # F4 退出

    def rearm(self):
        """注册失败后可以再试一次。"""
        if not self.ok_toggle:
            self.ok_toggle = bool(self.u.RegisterHotKey(self.hwnd, 1, 0, 0x70))
        return self.ok_toggle

    def poll(self):
        out = []
        msg = wt.MSG()
        while self.u.PeekMessageW(ctypes.byref(msg), self.hwnd, 0, 0, 1):
            if msg.message == self.WM_HOTKEY:
                out.append(msg.wParam)
        return out

    def close(self):
        self.u.UnregisterHotKey(self.hwnd, 1)
        self.u.UnregisterHotKey(self.hwnd, 2)
        self.u.DestroyWindow(self.hwnd)


# ---------------------------------------------------------------- 面板
class Panel(threading.Thread):
    """左上角状态条：暗蓝底 + 半透明 + 左侧状态色条。"""

    W, H = 400, 130

    def __init__(self, screen_w, screen_h):
        super().__init__(daemon=True)
        self.screen_w, self.screen_h = screen_w, screen_h
        self._lock = threading.Lock()
        self._stop = False
        self._state = {"state": "运行中", "hint": "F1 暂停 · F4 退出",
                       "cur": "当前  —", "act": "动作  —",
                       "rounds": "0", "runtime": "00:00:00", "dot": GREEN}
        self.start()

    def set(self, state, hint, cur, act, rounds, runtime, dot):
        with self._lock:
            self._state.update(state=state, hint=hint, cur=cur, act=act,
                               rounds=str(rounds), runtime=runtime, dot=dot)

    def close(self):
        self._stop = True
        self.join(0.3)

    # ---------------------------------------------------------- 线程内
    def run(self):
        import tkinter.font as tkfont

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.78)          # 半透明，透出游戏画面
        self.root.configure(bg=HUD)

        self.f10 = tkfont.Font(family=FONT, size=10)
        self.f11 = tkfont.Font(family=FONT, size=11)
        self.b11 = tkfont.Font(family=FONT, size=11, weight="bold")
        self.num = tkfont.Font(family="Bahnschrift", size=28, weight="bold")

        self.cv = tk.Canvas(self.root, width=self.W, height=self.H,
                            bg=HUD, highlightthickness=0, bd=0)
        self.cv.pack()

        # 左侧状态色条 + 上下细边
        self.bar = self.cv.create_rectangle(0, 0, 3, self.H, fill=GREEN, width=0)
        self.cv.create_line(3, 0, self.W, 0, fill="#2a3a4b")
        self.cv.create_line(3, self.H - 1, self.W, self.H - 1, fill="#2a3a4b")

        # 第一行：已刷 N 把                 ● 运行中
        self._txt(self.cv, 18, 32, "已刷", HUD_DIM, self.f11)
        self.rounds = self._txt(self.cv, 62, 26, "0", ACCENT, self.num)
        self.unit = self._txt(self.cv, 120, 32, "把", HUD_DIM, self.f11)
        self.dot = self._txt(self.cv, self.W - 108, 28, "●", GREEN, self.f11)
        self.state = self._txt(self.cv, self.W - 16, 28, "运行中", TEXT,
                               self.b11, anchor="e")

        # 第二、三行
        self.cur = self._txt(self.cv, 18, 66, "当前  —", TEXT, self.f11)
        self.act = self._txt(self.cv, 18, 91, "动作  —", "#9aa4b2", self.f11)

        # 底部
        self.runtime = self._txt(self.cv, 18, 114, "00:00:00", HUD_DIM, self.f10)
        self.hint = self._txt(self.cv, self.W - 16, 114, "F1 暂停 · F4 退出",
                              HUD_DIM, self.f10, anchor="e")

        for w in (self.root, self.cv):
            w.bind("<Button-1>", self._down)
            w.bind("<B1-Motion>", self._drag)

        self.root.geometry(f"{self.W}x{self.H}+16+16")   # 左上角

        try:
            u = ctypes.windll.user32
            u.GetAncestor.argtypes = [wt.HWND, wt.UINT]
            u.GetAncestor.restype = wt.HWND
            u.SetWindowDisplayAffinity.argtypes = [wt.HWND, DWORD]
            u.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
            u.GetWindowLongW.restype = ctypes.c_long
            u.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
            u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wt.UINT]
            hwnd = u.GetAncestor(wt.HWND(self.root.winfo_id()), 2)
            u.SetWindowDisplayAffinity(hwnd, 0x11)                   # 截图里隐藏
            ex = u.GetWindowLongW(hwnd, -20)                         # GWL_EXSTYLE
            u.SetWindowLongW(hwnd, -20, ex | 0x08000000 | 0x00000080)  # 不激活
            u.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0,
                           0x0001 | 0x0002 | 0x0010 | 0x0040)
        except Exception:
            pass

        self.root.after(50, self._tick)
        self.root.mainloop()

    # ---------------------------------------------------------- 工具
    @staticmethod
    def _txt(cv, x, y, text, color, font, anchor="w"):
        return cv.create_text(x, y, text=text, fill=color, font=font,
                              anchor=anchor)

    @staticmethod
    def _clip(text, font, width):
        if font.measure(text) <= width:
            return text
        while len(text) > 1 and font.measure(text + "…") > width:
            text = text[:-1]
        return text + "…"

    def _down(self, e):
        self._ox = e.x_root - self.root.winfo_x()
        self._oy = e.y_root - self.root.winfo_y()

    def _drag(self, e):
        self.root.geometry(f"+{e.x_root - self._ox}+{e.y_root - self._oy}")

    def _set(self, item, text, color=None):
        if self.cv.itemcget(item, "text") != text:
            self.cv.itemconfig(item, text=text)
        if color and self.cv.itemcget(item, "fill") != color:
            self.cv.itemconfig(item, fill=color)

    def _tick(self):
        if self._stop:
            try:
                self.root.destroy()
            except Exception:
                pass
            return
        with self._lock:
            st = dict(self._state)
        try:
            self.cv.itemconfig(self.bar, fill=st["dot"])
            self.cv.itemconfig(self.dot, fill=st["dot"])
            self._set(self.state, st["state"])
            self._set(self.rounds, st["rounds"])
            x = 62 + self.num.measure(st["rounds"]) + 10       # “把”跟着数字走
            self.cv.coords(self.unit, x, 32)
            self._set(self.cur, self._clip(st["cur"], self.f11, self.W - 36))
            self._set(self.act, self._clip(st["act"], self.f11, self.W - 36))
            self._set(self.runtime, st["runtime"])
            self._set(self.hint, st["hint"])
        except Exception:
            pass
        self.root.after(50, self._tick)


