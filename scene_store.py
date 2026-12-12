# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""本地场景存储：不依赖米家云端，动作由本程序执行

存到 config.json 的 local_scenes：
[{"id": "loc_xxx", "name": "回家", "actions": [{"did": "...", "name": "灯", "key": "on", "value": true}]}]
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger("jiami.local")


def _cfg():
    import api as A
    return A.load_cfg()


def _save(cfg):
    import api as A
    try:
        A.save_cfg(cfg)
    except Exception:
        log.exception("保存本地场景失败")


def all_scenes():
    try:
        return list((_cfg().get("local_scenes") or []))
    except Exception:
        return []


def add_scene(name, actions):
    cfg = _cfg()
    items = list(cfg.get("local_scenes") or [])
    sid = "loc_%d" % int(time.time() * 1000)
    item = {"id": sid, "name": str(name or "新场景"),
            "actions": list(actions or []), "created": int(time.time())}
    items.append(item)
    cfg["local_scenes"] = items
    _save(cfg)
    return item


def update_scene(sid, name=None, actions=None):
    cfg = _cfg()
    items = list(cfg.get("local_scenes") or [])
    for it in items:
        if str(it.get("id")) == str(sid):
            if name is not None:
                it["name"] = str(name)
            if actions is not None:
                it["actions"] = list(actions)
            break
    cfg["local_scenes"] = items
    _save(cfg)


def delete_scene(sid):
    cfg = _cfg()
    cfg["local_scenes"] = [x for x in (_cfg().get("local_scenes") or [])
                          if str(x.get("id")) != str(sid)]
    _save(cfg)
