# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""布局持久化（阶段一/三共用）：拖拽顺序 / 中文别名 / 隐藏设备

- 读取必须 try-except，坏文件自动回退默认
- 写入用 QTimer.singleShot(1000) 防抖，避免拖动时频繁落盘
"""
import json
import logging
import os
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

log = logging.getLogger("layout")

APP_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "JiaMiControl"
LAYOUT_PATH = APP_DIR / "layout.json"

def load_layout() -> dict:
    """带 try-except 的读取；任何异常都回退默认"""
    data = {"order": [], "alias": {}, "hidden": [], "pinned": []}
    try:
        if LAYOUT_PATH.exists():
            raw = json.loads(LAYOUT_PATH.read_text("utf-8"))
            if isinstance(raw, dict):
                data["order"] = [str(x) for x in (raw.get("order") or [])]
                data["alias"] = {str(k): str(v) for k, v in (raw.get("alias") or {}).items()}
                data["hidden"] = [str(x) for x in (raw.get("hidden") or [])]
                data["pinned"] = [str(x) for x in (raw.get("pinned") or [])]
    except Exception:
        log.exception("layout.json 损坏，已回退默认")
        data = {"order": [], "alias": {}, "hidden": [], "pinned": []}
    return data


class LayoutStore(QObject):
    """防抖写入器：改完 1 秒后落盘"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = load_layout()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._flush)
        self._pending = False

    # ---------- 修改接口 ----------
    def set_order(self, dids):
        self.data["order"] = [str(x) for x in dids]
        self._touch()

    def set_alias(self, did, name):
        did, name = str(did), str(name).strip()
        if name:
            self.data["alias"][did] = name
        else:
            self.data["alias"].pop(did, None)
        self._touch()

    def set_hidden(self, did, hidden=True):
        did = str(did)
        lst = self.data["hidden"]
        if hidden and did not in lst:
            lst.append(did)
        elif not hidden and did in lst:
            lst.remove(did)
        self._touch()

    def toggle_pin(self, did):
        did = str(did)
        lst = self.data["pinned"]
        if did in lst:
            lst.remove(did)
        else:
            lst.append(did)
        self._touch()
        return did in lst

    def _touch(self):
        self._pending = True
        self._timer.start()          # 1000ms 防抖

    def _flush(self):
        if not self._pending:
            return
        self._pending = False
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            LAYOUT_PATH.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2), "utf-8")
            log.debug("layout.json 已保存")
        except Exception:
            log.exception("layout.json 写入失败")

    # ---------- 查询 ----------
    def alias_of(self, did, default=""):
        return self.data["alias"].get(str(did)) or default

    def is_hidden(self, did):
        return str(did) in self.data["hidden"]

    def is_pinned(self, did):
        return str(did) in self.data["pinned"]

    def apply(self, devs):
        """按 order/pinned/hidden/alias 加工设备列表"""
        hidden = set(self.data["hidden"])
        alias = self.data["alias"]
        order = {d: i for i, d in enumerate(self.data["order"])}
        pinned = set(self.data["pinned"])
        out = []
        for d in devs:
            did = str(d.get("did"))
            if did in hidden:
                continue
            item = dict(d)
            if alias.get(did):
                item["_alias"] = alias[did]
            out.append(item)
        out.sort(key=lambda d: (0 if str(d.get("did")) in pinned else 1,
                                order.get(str(d.get("did")), 9999)))
        return out
