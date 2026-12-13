# -*- coding: utf-8 -*-
"""截屏、模板和按规则找图。"""
import os
from dataclasses import dataclass

import cv2
import mss
import numpy as np


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    width: int
    height: int


@dataclass(frozen=True)
class Hit:
    rule: object        # config.Rule
    img: str            # 命中的是哪张模板
    pos: tuple          # 命中中心 (x, y)
    score: float


def _redness(bgr):
    """红色通道：R 减去 G/B 里较大的那个，红字会亮起来，蓝绿背景归零。"""
    c = bgr.astype(np.int16)
    return np.clip(c[:, :, 2] - np.maximum(c[:, :, 0], c[:, :, 1]),
                   0, 255).astype(np.uint8)


class Screen:
    """一块屏幕，负责按矩形抓图。"""

    def __init__(self, sct, monitor):
        self.sct = sct
        self.monitor = monitor
        self.width = monitor["width"]
        self.height = monitor["height"]

    @staticmethod
    def open():
        sct = mss.MSS() if hasattr(mss, "MSS") else mss.mss()
        return Screen(sct, sct.monitors[1])

    def grab(self, rect):
        shot = self.sct.grab({"left": rect.left, "top": rect.top,
                              "width": rect.width, "height": rect.height})
        return np.asarray(shot)[:, :, :3].copy()      # BGR


class Template:
    """模板图：按屏幕高度缩放，并准备几个尺度 + 轻微模糊。

    云游戏/串流的画面偏糊，模板太锐反而对不上；模糊一点 + 多试几个
    尺度，普通本地屏幕和串流屏幕都能兼顾。
    """

    SCALES = (0.95, 1.0, 1.05)
    BLUR = 0.8

    def __init__(self, path, screen_h, prep="gray", multi=False):
        raw = cv2.imread(path, cv2.IMREAD_COLOR)
        if raw is None:
            raise FileNotFoundError(f"找不到模板图片：{path}")
        base = _redness(raw) if prep == "red" else cv2.cvtColor(raw, cv2.COLOR_BGR2GRAY)
        scale = screen_h / 1080.0

        self.images = []
        for m in (self.SCALES if multi else (1.0,)):
            s = scale * m
            img = base
            if abs(s - 1.0) > 0.01:
                interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
                img = cv2.resize(base, None, fx=s, fy=s, interpolation=interp)
            if self.BLUR > 0:
                img = cv2.GaussianBlur(img, (0, 0), self.BLUR * max(s, 0.5))
            self.images.append(img)

        self.width = max(i.shape[1] for i in self.images)
        self.height = max(i.shape[0] for i in self.images)


REF_W, REF_H = 2560, 1080          # 模板和 ROI 都是以 2560×1080 为基准标的


class Matcher:
    """把规则、矩形、模板绑在一起，负责找图。"""

    def __init__(self, screen, rules, tpl_dir):
        self.screen = screen
        self.tpl_dir = tpl_dir
        self._extra = {}                # 动作内部临时找图用
        self.items = []                 # (rule, rect, 模板名, 模板)
        for rule in rules:
            rect = self._place(rule, screen)

            loaded = []
            for name in rule.imgs:
                path = os.path.join(tpl_dir, name)
                if not os.path.exists(path):
                    if rule.optional:
                        continue
                    raise SystemExit(f"找不到模板图片：{path}")
                tpl = Template(path, screen.height, rule.prep, rule.multi)
                if tpl.width > rect.width or tpl.height > rect.height:
                    # 屏幕比例和模板的基准不一样时，把 ROI 以中心为基准放大到能放下
                    w = max(rect.width, tpl.width + 20)
                    h = max(rect.height, tpl.height + 20)
                    if w > screen.width or h > screen.height:
                        raise SystemExit(f"{name} 比屏幕还大，检查模板")
                    left = max(0, min(rect.left + (rect.width - w) // 2,
                                      screen.width - w))
                    top = max(0, min(rect.top + (rect.height - h) // 2,
                                     screen.height - h))
                    rect = Rect(left, top, w, h)
                loaded.append((name, tpl))
            for name, tpl in loaded:
                self.items.append((rule, rect, name, tpl))

    @staticmethod
    def _place(rule, screen):
        """按锚点把基准坐标（2560×1080）换算到当前屏幕。"""
        W, H = screen.width, screen.height
        rx, ry = rule.roi[0] * REF_W, rule.roi[1] * REF_H
        rw, rh = rule.roi[2] * REF_W, rule.roi[3] * REF_H
        s = H / REF_H

        w, h = rw * s, rh * s
        ah, av = rule.anchor
        if ah == "left":
            x = rx * s
        elif ah == "right":
            x = W - (REF_W - rx - rw) * s - w
        else:                                    # center
            x = W / 2 + (rx + rw / 2 - REF_W / 2) * s - w / 2

        if av == "top":
            y = ry * s
        elif av == "bottom":
            y = H - (REF_H - ry - rh) * s - h
        else:
            y = H / 2 + (ry + rh / 2 - REF_H / 2) * s - h / 2

        # 四周留一点余量：分辨率/缩放变化时 UI 会有小幅漂移（有锚点后不用留太多）
        pad_x, pad_y = 0.02 * W, 0.02 * H
        left = max(0, int(x - pad_x))
        top = max(0, int(y - pad_y))
        width = min(W - left, int(w + 2 * pad_x))
        height = min(H - top, int(h + 2 * pad_y))
        if width < 2 or height < 2:
            raise SystemExit(f"{rule.imgs[0]} 的 roi 超出屏幕范围")
        return Rect(left, top, width, height)

    def snapshot(self, left, top, width, height):
        """抓一块灰度图，给动作做前后对比用。"""
        left = max(0, int(left))
        top = max(0, int(top))
        width = min(int(width), self.screen.width - left)
        height = min(int(height), self.screen.height - top)
        if width < 2 or height < 2:
            return None
        frame = self.screen.grab(Rect(left, top, width, height))
        return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    def find_image(self, name, roi, thresh=0.75, prep="gray"):
        """动作内部临时找一张图，不进规则表。"""
        key = (name, tuple(roi))
        item = self._extra.get(key)
        if item is None:
            W, H = self.screen.width, self.screen.height
            left = max(0, int(roi[0] * W))
            top = max(0, int(roi[1] * H))
            width = max(1, min(int(roi[2] * W), W - left))
            height = max(1, min(int(roi[3] * H), H - top))
            rect = Rect(left, top, width, height)
            tpl = Template(os.path.join(self.tpl_dir, name), H, prep, True)
            item = (rect, tpl)
            self._extra[key] = item
        rect, tpl = item
        fake = type("R", (), {"prep": prep, "thresh": thresh,
                              "imgs": (name,)})()
        return self._match(fake, rect, name, tpl)

    def find(self, rule):
        """只找一条规则（它所有模板），命中返回 Hit。"""
        for r, rect, name, tpl in self.items:
            if r is not rule:
                continue
            hit = self._match(r, rect, name, tpl)
            if hit:
                return hit
        return None

    def scan(self):
        """按顺序找，返回第一个命中的 Hit。"""
        for r, rect, name, tpl in self.items:
            hit = self._match(r, rect, name, tpl)
            if hit:
                return hit
        return None

    def _match(self, rule, rect, name, tpl):
        frame = self.screen.grab(rect)
        if rule.prep == "red":
            frame = _redness(frame)
        else:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        best = (0.0, None, None)
        for img in tpl.images:
            if img.shape[0] > frame.shape[0] or img.shape[1] > frame.shape[1]:
                continue
            result = cv2.matchTemplate(frame, img, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(result)
            if score > best[0]:
                best = (score, loc, img)
            if score >= 0.92:            # 已经很确定，不用再试别的尺度
                break

        score, loc, img = best
        if img is None or score < rule.thresh:
            return None
        x = rect.left + loc[0] + img.shape[1] // 2
        y = rect.top + loc[1] + img.shape[0] // 2
        return Hit(rule, name, (int(x), int(y)), float(score))
