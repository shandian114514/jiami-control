# -*- coding: utf-8 -*-
"""本地操作记录：设备控制、场景、同步与异常，只存在本机。"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

_BASE = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
_PATH = _BASE / "JiaMiControl" / "events.json"
_LOCK = threading.Lock()


class EventLog:
    KINDS = {"device": "设备", "scene": "场景", "sync": "同步", "error": "异常"}

    def __init__(self):
        self._items = []
        self._load()

    def _load(self):
        try:
            if _PATH.exists():
                data = json.loads(_PATH.read_text("utf-8"))
                if isinstance(data, list):
                    self._items = [x for x in data if isinstance(x, dict)][-240:]
        except Exception:
            self._items = []

    def add(self, kind, title, detail="", ok=True):
        item = {"ts": int(time.time()), "kind": str(kind), "title": str(title),
                "detail": str(detail or ""), "ok": bool(ok)}
        with _LOCK:
            self._items.append(item)
            self._items = self._items[-240:]
            self._save()
        return item

    def _save(self):
        try:
            _PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = _PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._items, ensure_ascii=False, indent=2),
                           encoding="utf-8")
            tmp.replace(_PATH)
        except Exception:
            pass

    def all(self):
        with _LOCK:
            return list(self._items)

    def clear(self):
        with _LOCK:
            self._items = []
            self._save()
