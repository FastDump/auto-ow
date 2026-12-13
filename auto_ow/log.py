# -*- coding: utf-8 -*-
"""运行日志。"""
import os
import time

MAX_BYTES = 5 * 1024 * 1024      # 超过 5MB 就转存成 run.log.1


class Logger:
    """path 传 None 就是个空对象，什么也不写。"""

    def __init__(self, path=None):
        self.f = None
        if not path:
            return
        try:
            if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
                os.replace(path, path + ".1")
        except OSError:
            pass
        self.f = open(path, "a", encoding="utf-8")

    def __call__(self, msg):
        if self.f is None:
            return
        self.f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        self.f.flush()

    def close(self):
        try:
            self.f.close()
        except Exception:
            pass
