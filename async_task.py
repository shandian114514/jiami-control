# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""统一异步任务执行器（阶段一：杜绝线程爆炸）

- 所有网络请求走 QThreadPool.globalInstance()，绝不 new QThread
- 每个任务带超时（默认 8s），超时按失败处理
- 结果通过 Signal 回主线程
"""
import logging
import threading
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

log = logging.getLogger("async")


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, fn, sig, timeout=8.0):
        super().__init__()
        self.fn = fn
        self.sig = sig
        self.timeout = timeout
        self.deadline = time.monotonic() + max(0.1, float(timeout))
        self.setAutoDelete(False)

    def run(self):
        # QThreadPool 排队期间就超时的任务，绝不能再执行网络写入。
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            try:
                self.sig.failed.emit("任务排队超时，已取消执行")
            except RuntimeError:
                pass
            return
        result = {"ok": False, "error": "timeout"}
        done = threading.Event()

        def target():
            try:
                result["value"] = self.fn()
                result["ok"] = True
            except Exception as e:
                result["ok"] = False
                result["error"] = str(e)
            finally:
                done.set()

        t = threading.Thread(target=target, daemon=True)
        t.start()
        if not done.wait(max(0.1, remaining)):
            log.warning("任务超时 %.1fs", self.timeout)
            try:
                self.sig.failed.emit(f"请求超时（{self.timeout:.0f}s）")
            except RuntimeError:
                pass
            return
        try:
            if result["ok"]:
                self.sig.done.emit(result.get("value"))
            else:
                self.sig.failed.emit(result.get("error", "未知错误"))
        except RuntimeError:
            pass


class AsyncRunner(QObject):
    """单例线程池执行器：submit(fn, on_ok, on_err, timeout)"""

    _instance = None

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = AsyncRunner()
        return cls._instance

    def __init__(self):
        super().__init__()
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(max(4, self.pool.maxThreadCount()))
        self._keep = []

    def submit(self, fn, on_ok=None, on_err=None, timeout=8.0):
        sig = _Signals(self)
        if on_ok:
            sig.done.connect(on_ok)
        if on_err:
            sig.failed.connect(on_err)
        task = _Task(fn, sig, timeout)
        self._keep.append((task, sig))
        if len(self._keep) > 64:              # 清理已完成的引用
            self._keep = self._keep[-32:]
        self.pool.start(task)
        return task


def run(fn, on_ok=None, on_err=None, timeout=8.0):
    """模块级快捷入口"""
    return AsyncRunner.instance().submit(fn, on_ok, on_err, timeout)
