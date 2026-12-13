# -*- coding: utf-8 -*-
"""主循环：热键、进程、焦点、找图、动作。"""
import time
import traceback

from . import panel

LAUNCH_EVERY = 5.0          # 游戏没起来时，至少隔这么久再拉一次
PROBE_FAILS = 3             # 连续几次探测失败就提示


class Engine:
    def __init__(self, cfg, matcher, actions, game, panel_ui, hotkeys, log, stopper, marker):
        self.cfg = cfg
        self.matcher = matcher
        self.actions = actions
        self.game = game
        self.panel = panel_ui
        self.hotkeys = hotkeys
        self.log = log
        self.stop = stopper
        self.stop.hook = self._poll_hotkeys
        self.marker = marker

        self.paused = False
        self.running = True
        self.rounds = 0
        self.restart_seen = False
        self.started = time.time()

        self.cur = "—"
        self.act = "—"
        self.err = ""

        self.tick = max(1, cfg.tick_ms) / 1000.0
        self.last_proc = 0.0
        self.last_fg = (0, "")
        self.focus_state = ("", "")
        self.probe_fails = 0
        self.last_hotkey_try = 0.0

    # ------------------------------------------------------------ 主循环
    def run(self):
        print("已开始（F1 暂停 / F4 退出）")
        if self.cfg.debug:
            print("日志：run.log")
        try:
            while self.running:
                try:
                    self._tick()
                except Exception:
                    traceback.print_exc()
                    self.stop.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            self._shutdown()

    def _tick(self):
        self._poll_hotkeys()
        if not self.running:
            return

        self._log_foreground()
        self._watch_game()

        if not self.game.running:
            self._launch_loop()
            return

        if not self.paused:
            self._keep_focus()

        if self.paused:
            self._show("已暂停", panel.AMBER)
            self.stop.sleep(self.tick)
            return

        self._scan_and_act()

    # ------------------------------------------------------------ 热键
    def _poll_hotkeys(self):
        if not self.hotkeys.ok_toggle and time.time() - self.last_hotkey_try > 10:
            self.last_hotkey_try = time.time()
            if self.hotkeys.rearm():
                print("F1 注册成功")

        for key in self.hotkeys.poll():
            if key == 1:
                self.paused = not self.paused
                self.log("热键 F1 -> " + ("暂停" if self.paused else "开始"))
                if self.paused:
                    self.actions.inp.release_all()
                    self.act = "已暂停，键鼠已松开"
                else:
                    try:
                        if panel.focus_game(self.game.pid):
                            self.act = "已切到游戏窗口"
                            self.log("F1 开始：游戏窗口已切到前台")
                    except Exception:
                        pass
            elif key == 2:
                self.running = False
                self.stop.cancel()

    # ------------------------------------------------------------ 游戏进程
    def _watch_game(self):
        if time.time() - self.last_proc < 2:
            return
        self.last_proc = time.time()
        try:
            changed = self.game.refresh()
        except Exception as e:
            self.game.running = True
            print(f"进程检测出错：{e!r}")
            return
        if not self.game.known:
            self.probe_fails += 1
            if self.probe_fails == PROBE_FAILS:
                self.log("进程检测连续失败，暂时无法判断游戏状态")
                print("进程检测连续失败：先按“在运行”处理，不会反复拉起游戏")
            return
        self.probe_fails = 0

        if not changed:
            return
        state = "在运行" if self.game.running else "已退出"
        print(f"进程变化：{self.game.exe} {state} {self.game.info}")
        self.log(f"进程变化:{self.game.exe}={'在' if self.game.running else '不在'} {self.game.info}")
        if not self.game.running and time.time() - self.game.launched_at < 5:
            self.log("启动后立刻退出：战网没在运行")

    def _launch_loop(self):
        if not self.game.path:
            self.act = "动作：没找到 Overwatch.exe"
        elif time.time() - self.game.launched_at < LAUNCH_EVERY:
            self.act = "动作：等待游戏启动"
        else:
            try:
                how = self.game.launch()
                self.act = "动作：启动中（战网）"
                print(f"游戏没在运行，第 {self.game.tries} 次拉起")
                self.log(f"进程不在，第 {self.game.tries} 次拉起")
                self.log("启动方式: " + how)
            except Exception as e:
                self.act = "动作：启动失败 " + str(e)
                print(self.act)
                self.log(self.act)
        self.cur = f"当前：{self.game.exe} 没在运行"
        self._show("游戏未运行", panel.RED)
        self.stop.sleep(1.0)

    # ------------------------------------------------------------ 焦点
    def _keep_focus(self):
        if not self.game.running:
            return
        try:
            res, detail = panel.focus_game(self.game.pid)
        except Exception as e:
            self.log("切前台出错: " + repr(e))
            return
        if res in ("ok", "fail") and (res, detail) != self.focus_state:
            self.log(f"切前台 {res} {detail}")
            self.focus_state = (res, detail)
        else:
            self.focus_state = ("same", "")

    def _log_foreground(self):
        fg = panel.foreground_window()
        if fg != self.last_fg:
            self.log(f"前台窗口 -> {fg[1]!r} ({fg[0]:#x})")
            self.last_fg = fg

    # ------------------------------------------------------------ 找图 / 执行
    def _scan_and_act(self):
        """看一眼画面：是什么状态就做对应的事，然后等一个 tick 再看。"""
        self.err = ""
        try:
            hit = self.matcher.scan()
        except Exception as e:
            self._fail(e)
            self.stop.sleep(self.tick)
            return

        if hit is None:
            self.restart_seen = False
            self.cur = "当前  没找到"
            self._show("运行中", panel.GREEN)
            self.stop.sleep(self.tick)
            return

        try:
            self.actions.run(hit.rule.act, hit.pos)
        except Exception as e:
            self._fail(e)
            self.stop.sleep(self.tick)
            return

        if hit.rule.act == "restart":
            if not self.restart_seen:     # 按钮出现一次只算一把
                self.rounds += 1
                self.restart_seen = True
        else:
            self.restart_seen = False
        self.act = f"动作  {hit.rule.act} ({hit.pos[0]}, {hit.pos[1]})"
        self.cur = f"当前  命中 {hit.img} {hit.score:.2f}"
        self.log(f"{hit.img}={hit.score:.3f} | {self.act}")
        self._show("运行中", panel.GREEN)
        self.stop.sleep(self.tick)

    # ------------------------------------------------------------ 收尾
    def _fail(self, e):
        self.err = str(e)
        self.log("错误: " + repr(e))
        traceback.print_exc()
        self._show("出错", panel.RED)

    def _show(self, state, dot):
        up = int(time.time() - self.started)
        self.panel.set(
            state,
            "F1 暂停 · F4 退出" if not self.paused else "F1 开始 · F4 退出",
            self.cur,
            self.act if not self.err else "错误  " + self.err[:36],
            self.rounds,
            f"运行  {up // 3600:02d}:{up % 3600 // 60:02d}:{up % 60:02d}",
            dot,
        )

    def _shutdown(self):
        self.stop.cancel()
        try:
            self.actions.inp.release_all()
        except Exception:
            pass
        self.hotkeys.close()
        self.panel.close()
        panel.restore_foreground_lock(self.marker)
        self.log("退出")
        self.log.close()
        print("已退出")
