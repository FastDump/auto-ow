# -*- coding: utf-8 -*-
"""可打断的等待，退出时不用等动作里的 sleep 走完。"""
import threading
import time


class Stopper:
    def __init__(self):
        self._event = threading.Event()
        self.hook = None          # 等待期间每隔 20ms 调一次（用来轮询热键）

    def cancel(self):
        self._event.set()

    def reset(self):
        self._event.clear()

    @property
    def cancelled(self):
        return self._event.is_set()

    def sleep(self, seconds):
        """等 seconds 秒；被取消时立刻返回 True。期间会调 hook 轮询热键。"""
        deadline = time.time() + seconds
        while True:
            if self._event.is_set():
                return True
            left = deadline - time.time()
            if left <= 0:
                return False
            if self._event.wait(min(0.02, left)):
                return True
            if self.hook is not None:
                try:
                    self.hook()
                except Exception:
                    pass
