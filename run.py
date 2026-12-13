# -*- coding: utf-8 -*-
"""自动重开：入口。"""
import os
import sys
import tempfile
import time
import traceback

FROZEN = bool(getattr(sys, "frozen", False))          # 打包成 exe 时为 True
HERE = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
BASE = getattr(sys, "_MEIPASS", HERE)                 # 打包后资源解压目录
sys.path.insert(0, os.path.join(HERE, "vendor"))      # main.py / msdk.dll
sys.path.insert(0, HERE)
sys.path.insert(0, BASE)

if sys.stdout is None:                                # --windowed 下没有控制台
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from auto_ow import panel
from auto_ow.actions import Actions
from auto_ow.config import Config
from auto_ow.engine import Engine
from auto_ow.game import Game
from auto_ow.input import create, load_keys
from auto_ow.log import Logger
from auto_ow.stop import Stopper
from auto_ow.vision import Matcher, Screen


def main():
    marker = os.path.join(tempfile.gettempdir(), "auto_ow_fg_lock")
    panel.set_dpi_aware()
    panel.restore_foreground_lock(marker)     # 上次异常退出留下的，先恢复
    old_lock = panel.unlock_foreground(marker)

    cfg_path = os.path.join(HERE, "config.yaml")      # exe 旁边有就用外面的
    if not os.path.exists(cfg_path):
        cfg_path = os.path.join(BASE, "config.yaml")
    cfg = Config.load(cfg_path)
    screen = Screen.open()

    try:
        channel = create(cfg.mode, screen.width, screen.height)
    except ValueError as e:
        print(e)
        sys.exit(1)
    except Exception as e:
        msg = f"模式 {cfg.mode} 启动失败：\n{e}\n\n检查 USB 盒子或改用 mode: 1"
        print(msg)
        panel.show_error(msg)
        sys.exit(1)

    stopper = Stopper()
    keys = load_keys()
    matcher = Matcher(screen, cfg.rules, os.path.join(BASE, "assets", "tpl"))
    actions = Actions(channel, keys, (screen.width, screen.height), matcher)
    for rule in cfg.rules:
        actions.check(rule.act)

    log = Logger(os.path.join(HERE, "run.log") if cfg.debug else None)
    log("=" * 46 + " " + time.strftime("%Y-%m-%d %H:%M:%S"))
    log(f"启动 | 屏幕 {screen.width}x{screen.height} | 模式 {cfg.mode} | "
        f"句柄 {getattr(channel, 'handle', '-')} | {len(cfg.rules)} 条规则")
    log(f"前台锁超时: 原值 {old_lock}，已设为 0")

    game = Game()
    log("游戏路径: " + (game.path or "没找到"))
    if game.path:
        print("游戏路径：" + game.path)

    try:
        game.refresh()
        print(f"进程检测：{game.exe} " + ("在运行" if game.running else "没在运行"))
        log(f"进程检测: {game.exe} " + ("在运行" if game.running else "没在运行")
            + (f" {game.info}" if game.info else ""))
    except Exception as e:
        game.running = True
        print(f"进程检测失败：{e!r}")

    hotkeys = panel.Hotkeys()
    previous = panel.foreground_window()[0]
    panel_ui = panel.Panel(screen.width, screen.height)
    if previous:
        panel.restore_focus(previous)
    if not hotkeys.ok_toggle:
        print("警告：F1 注册失败（可能被别的软件占用），无法暂停")

    print(f"屏幕 {screen.width}x{screen.height} · 模式 {cfg.mode} · "
          f"{len(cfg.rules)} 条规则 · 启动即运行")

    Engine(cfg, matcher, actions, game, panel_ui, hotkeys, log, stopper, marker).run()


def _fatal(text):
    """没有控制台的时候，把错误弹出来。"""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text[-1500:], "启动失败", 0x10)
    except Exception:
        pass


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code not in (None, 0):
            _fatal(str(e.code))
        raise
    except Exception:
        _fatal(traceback.format_exc())
        raise
