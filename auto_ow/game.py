# -*- coding: utf-8 -*-
"""游戏进程：自动找安装路径、查进程、通过战网拉起。"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import time

_U32 = ctypes.c_uint32
_UPTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", _U32),
                ("cntUsage", _U32),
                ("th32ProcessID", _U32),
                ("th32DefaultHeapID", _UPTR),
                ("th32ModuleID", _U32),
                ("cntThreads", _U32),
                ("th32ParentProcessID", _U32),
                ("pcPriClassBase", ctypes.c_int32),
                ("dwFlags", _U32),
                ("szExeFile", ctypes.c_wchar * 260)]


# ---------------------------------------------------------------- 进程
def _proc_path(pid):
    """进程完整路径。"""
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wt.HANDLE
    k.OpenProcess.argtypes = [_U32, wt.BOOL, _U32]
    k.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, _U32, wt.LPWSTR,
                                             ctypes.POINTER(_U32)]
    h = k.OpenProcess(0x1000, False, pid)       # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = _U32(1024)
        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return buf.value
    finally:
        k.CloseHandle(h)
    return ""


def _snap_match(exe_name):
    """遍历进程，返回 [(pid, 完整路径)]；快照失败直接抛异常。"""
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [_U32, _U32]
    k.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]
    k.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
    k.Process32FirstW.restype = ctypes.c_int
    k.Process32NextW.restype = ctypes.c_int
    k.CloseHandle.argtypes = [wt.HANDLE]

    snap = k.CreateToolhelp32Snapshot(0x00000002, 0)     # TH32CS_SNAPPROCESS
    h = ctypes.cast(snap, ctypes.c_void_p).value if snap else 0
    if not h or h == 0xFFFFFFFFFFFFFFFF:
        raise OSError("CreateToolhelp32Snapshot 失败")

    hits = []
    try:
        pe = _PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        target = exe_name.lower()
        ok = k.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            if pe.szExeFile.lower() == target:
                pid = int(pe.th32ProcessID)
                hits.append((pid, _proc_path(pid)))
            ok = k.Process32NextW(snap, ctypes.byref(pe))
    finally:
        k.CloseHandle(snap)
    return hits


def _tasklist_has(exe_name):
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe_name}"],
                         capture_output=True, text=True, errors="ignore", timeout=5,
                         creationflags=0x08000000)       # 不弹黑框
    return exe_name.lower() in (out.stdout or "").lower()


_err = ""


def game_running(exe_name, exe_path=""):
    """返回 (是否在运行, 说明, pid, 结果是否可信)。"""
    global _err
    try:
        hits = _snap_match(exe_name)
    except Exception as e:
        if _err != repr(e):
            _err = repr(e)
            print("Toolhelp 查进程失败，改用 tasklist：" + repr(e))
        hits = None

    if hits is not None:
        if not hits:
            return False, "", 0, True
        info = " / ".join(f"pid={pid} {path or '路径未知'}" for pid, path in hits)
        if exe_path:
            want = os.path.normcase(os.path.abspath(exe_path))
            for pid, p in hits:
                if p and os.path.normcase(p) == want:
                    return True, info, pid, True
            if all(p for _, p in hits):
                return False, info, 0, True    # 名字一样但路径不对
        return True, info, hits[0][0], True

    try:
        return _tasklist_has(exe_name), "tasklist", 0, True
    except Exception:
        return True, "", 0, False              # 查不了，别当成“没在运行”


# ---------------------------------------------------------------- 路径
def find_game():
    """从注册表、卸载信息、常见目录里找 Overwatch.exe；找不到返回 ""。"""
    import winreg

    dirs = []
    keys = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Blizzard Entertainment\Overwatch"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Blizzard Entertainment\Overwatch"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Blizzard Entertainment\Overwatch 2"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Blizzard Entertainment\Overwatch 2"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Blizzard Entertainment\Overwatch"),
    ]
    for hive, path in keys:
        try:
            with winreg.OpenKey(hive, path) as k:
                dirs.append(str(winreg.QueryValueEx(k, "InstallPath")[0]))
        except OSError:
            pass

    for hive, path in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")):
        try:
            with winreg.OpenKey(hive, path) as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        sub = path + "\\" + winreg.EnumKey(k, i)
                        with winreg.OpenKey(hive, sub) as sk:
                            name = str(winreg.QueryValueEx(sk, "DisplayName")[0])
                            if "overwatch" in name.lower() or "守望" in name:
                                dirs.append(str(winreg.QueryValueEx(sk, "InstallLocation")[0]))
                    except OSError:
                        pass
        except OSError:
            pass

    for drive in ("C:", "D:", "E:", "F:", "G:"):
        for sub in (r"Program Files\Overwatch", r"Program Files (x86)\Overwatch",
                    r"Games\Overwatch", r"Overwatch"):
            dirs.append(drive + "\\" + sub)

    for d in dirs:
        if not d:
            continue
        for rel in ("Overwatch.exe", r"_retail_\Overwatch.exe",
                    r"Overwatch\_retail_\Overwatch.exe"):
            exe = os.path.join(d, rel)
            if os.path.isfile(exe):
                return exe
    return ""


def _battle_net_dirs(game_exe):
    """战网可能装在哪几个地方。"""
    import winreg

    out = []
    if game_exe:
        p = os.path.abspath(game_exe)
        out.append(os.path.dirname(os.path.dirname(os.path.dirname(p))))
        out.append(os.path.join(os.path.dirname(os.path.dirname(p)), "..", "Battle.net"))
    for hive, key in (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Blizzard Entertainment\Battle.net"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Blizzard Entertainment\Battle.net"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Blizzard Entertainment\Battle.net")):
        try:
            with winreg.OpenKey(hive, key) as k:
                out.append(str(winreg.QueryValueEx(k, "InstallPath")[0]))
        except OSError:
            pass
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(env)
        if base:
            out.append(os.path.join(base, "Battle.net"))
    return out


def launch_game(game_exe):
    """Overwatch.exe 双击也起不来，必须让战网拉起。"""
    si = subprocess.STARTUPINFO()
    si.dwFlags = subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 7                                   # SW_SHOWMINNOACTIVE
    for d in _battle_net_dirs(game_exe):
        for name in ("Battle.net Launcher.exe", "Battle.net.exe"):
            p = os.path.join(d, name)
            if os.path.isfile(p):
                subprocess.Popen([p, "--exec=launch Pro"], startupinfo=si)
                return "战网 " + p
    os.startfile("battlenet://Pro")
    return "battlenet://Pro"


class Game:
    """把“找路径 / 查进程 / 拉起”收在一起。"""

    def __init__(self):
        self.path = find_game() or ""
        self.exe = os.path.basename(self.path) if self.path else "Overwatch.exe"
        self.pid = 0
        self.info = ""
        self.running = True
        self.known = True
        self.tries = 0
        self.launched_at = 0.0

    def refresh(self):
        """查一次进程，返回运行状态有没有变化。"""
        was = self.running
        self.running, self.info, self.pid, self.known = game_running(self.exe, self.path)
        if self.running:
            self.tries = 0
        return was != self.running

    def launch(self):
        """拉起游戏，返回用的方式。"""
        self.tries += 1
        self.launched_at = time.time()
        return launch_game(self.path)
