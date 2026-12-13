# -*- coding: utf-8 -*-
"""配置的读取与校验。"""
import os
from dataclasses import dataclass

import yaml


def _parse_anchor(text):
    """'right-top' → ('right', 'top')；没写就居中。"""
    parts = str(text or "").lower().split("-")
    horiz = next((p for p in parts if p in ("left", "center", "right")), "center")
    vert = next((p for p in parts if p in ("top", "center", "bottom")), "center")
    return horiz, vert


@dataclass(frozen=True)
class Rule:
    imgs: tuple         # 一个或多个模板，任一命中就算命中
    roi: tuple          # (left, top, width, height)，都是 0~1 的比例
    act: str
    thresh: float = 0.85    # 匹配阈值
    optional: bool = False  # 模板文件不存在时跳过，不报错
    prep: str = "gray"      # 预处理：gray 灰度 / red 红色通道（红字抗背景）
    anchor: tuple = ("center", "center")   # 贴在屏幕哪个边：left/center/right + top/center/bottom
    multi: bool = False    # 是否多尺度匹配（菜单类节点用，抗缩放/串流模糊）


@dataclass(frozen=True)
class Config:
    mode: int
    tick_ms: int
    debug: bool
    rules: tuple

    @staticmethod
    def load(path):
        if not os.path.exists(path):
            raise SystemExit("找不到 config.yaml")
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

        rules = raw.get("rules") or []
        if not rules:
            raise SystemExit("config.yaml 里没有 rules")

        try:
            mode = int(raw.get("mode", 1))
        except Exception:
            raise SystemExit(f"mode 要填数字，现在是 {raw.get('mode')!r}")

        parsed = []
        for i, r in enumerate(rules, 1):
            roi = r.get("roi") or []
            if len(roi) != 4:
                raise SystemExit(f"第 {i} 条规则：roi 要 4 个数（左 上 宽 高）")
            imgs = r.get("imgs") or ([r["img"]] if r.get("img") else [])
            if not imgs:
                raise SystemExit(f"第 {i} 条规则：要写 img 或 imgs")

            parsed.append(Rule(imgs=tuple(str(x) for x in imgs),
                               roi=tuple(float(v) for v in roi),
                               act=str(r.get("act", "")).strip(),
                               thresh=float(r.get("thresh", 0.85)),
                               optional=bool(r.get("optional", False)),
                               prep=str(r.get("prep", "gray")),
                               anchor=_parse_anchor(r.get("anchor")),
                               multi=bool(r.get("multi", False))))

        return Config(mode=mode,
                      tick_ms=int(raw.get("tick_ms", 200)),
                      debug=bool(raw.get("debug", False)),
                      rules=tuple(parsed))
