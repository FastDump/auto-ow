# -*- coding: utf-8 -*-
"""动作表：config.yaml 里的 act 就是这里的方法名。"""
import time

from . import clipboard

DEFAULT_HEIGHT = 1080
ROOM_NAME = "跳过最佳|纯赢|炸房重建|作者dy23055568"


class Actions:
    # 可用的动作名（顺序无所谓，配置里填名字）
    NAMES = ("click", "open_lobby", "press_shift", "back",
             "import_code", "prepare_import", "restart")

    # 只有动过鼠标的动作才需要把光标挪走；按键盘的动作别乱动鼠标
    USES_MOUSE = ("click", "import_code", "prepare_import", "restart")

    def __init__(self, channel, keys, screen_size, matcher=None):
        self.inp = channel
        self.keys = keys
        self.width, self.height = screen_size
        self.matcher = matcher

    def check(self, name):
        if name not in self.NAMES:
            raise SystemExit(f"act 写的是 '{name}'，actions 里没有这个方法。"
                             f"可用：{', '.join(self.NAMES)}")

    def run(self, name, pos):
        getattr(self, name)(pos)
        if name in self.USES_MOUSE:
            self._reset_mouse()      # 动过鼠标才回左上角

    # ------------------------------------------------------------ 动作
    def click(self, pos):
        """点匹配到的位置"""
        self.inp.move(*pos)
        time.sleep(0.05)
        self.inp.click()

    def open_lobby(self, pos):
        """按一下 L"""
        self.inp.key(self.keys["l"])

    def press_shift(self, pos):
        """原地按一下 shift"""
        self.inp.key(self.keys["shift"])

    def back(self, pos):
        """按一下 esc"""
        self.inp.key(self.keys["esc"])

    def _find_retry(self, name, roi, thresh, tries=8, gap=0.5):
        """找不到就隔一会儿再找，等页面加载/淡入完成。"""
        for i in range(tries):
            hit = self.matcher.find_image(name, roi, thresh)
            if hit:
                return hit
            if i < tries - 1:
                time.sleep(gap)
        return None

    def prepare_import(self, pos):
        """事件 1（房间名触发）：先改权限，再点「设置」去导入"""
        time.sleep(0.5)                            # 刚进创建页，等大厅加载完
        scale = self.height / 1080.0

        # 权限：下拉框 → 第三个选项「对所有人公开」（相对房间名的位置）
        for dx, dy in ((62, 98), (62, 215)):
            self.inp.move(int(pos[0] + dx * scale), int(pos[1] + dy * scale))
            time.sleep(0.3)
            self.inp.click()
            time.sleep(0.3)

        st = self._find_retry("menu_settings.png", [0.55, 0.15, 0.35, 0.25], 0.80, gap=0.3)
        if st:
            self.click(st.pos)

    def import_code(self, pos):
        """事件 2（导入弹窗触发）：1212b → 确定 → esc → 改房间名 → 开始"""
        w, h = self.width, self.height
        scale = h / 1080.0

        # 输入代码
        self._paste("1212b", 0.499 * w, 0.489 * h, settle=0.3)

        # 点确定；弹窗没关就再点
        confirm = (pos[0] + 69 * scale, pos[1] + 173 * scale)
        for _ in range(3):
            self.inp.move(int(confirm[0]), int(confirm[1]))
            time.sleep(0.3)
            self.inp.click()
            time.sleep(0.3)
            if self.matcher.find_image("menu_title.png",
                                       [0.38, 0.33, 0.24, 0.18], 0.80) is None:
                break
        else:
            return

        time.sleep(0.5)                            # 确定后等代码导入完成，再去改名

        # 退回创建页
        self.inp.key(self.keys["esc"])
        time.sleep(0.3)

        # 改房间名（用「开始」按钮定位）
        begin = self._find_retry("menu_begin.png", [0.40, 0.85, 0.20, 0.13], 0.70, gap=0.3)
        if begin:
            name = (begin.pos[0] - 853 * scale, begin.pos[1] - 361 * scale)
            self.inp.move(int(name[0]), int(name[1]))
            time.sleep(0.5)
            self.inp.click()
            time.sleep(0.3)
            self.inp.combo(65, 17)                 # 全选
            time.sleep(0.3)
            self._paste(ROOM_NAME)                 # 粘贴（内部等 0.6）

        # 开始：第一下可能只是让输入框失焦，页面没走就再点一次
        for _ in range(2):
            begin = self.matcher.find_image(
                "menu_begin.png", [0.40, 0.85, 0.20, 0.13], 0.72)
            if not begin:
                break
            self.inp.move(*begin.pos)
            time.sleep(0.3)
            self.inp.click()
            time.sleep(0.3)

    def restart(self, pos):
        """点“重新开始”，等 500ms 再补一下 esc"""
        self.click(pos)
        time.sleep(0.5)
        self.inp.key(self.keys["esc"])

    # ------------------------------------------------------------ 内部
    def _reset_mouse(self):
        self.inp.move(0, 0)

    def _paste(self, text, x=None, y=None, settle=0.3):
        """粘贴 text；给了坐标就先点一下。粘完还原用户剪贴板"""
        old = clipboard.get_text()
        clipboard.set_text(text)
        try:
            if x is not None:
                self.inp.move(int(x), int(y))
                time.sleep(settle)
                self.inp.click()
                time.sleep(settle)
            self.inp.paste()
            time.sleep(settle)
        finally:
            if old is not None:
                clipboard.set_text(old)
