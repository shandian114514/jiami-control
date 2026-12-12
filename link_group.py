# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""联动组（手动绑定）：两个开关控制同一盏灯时，UI 状态保持一致

严格约束（防呆）：
- 绝不做「同房间自动联动」——那会关灯顺手把同房间插座也关了
- 只认本地 config.json 里的 link_groups，由用户手动选
- 同步只改 UI + 缓存，绝不向设备下发指令（避免二次写入把真实状态改坏）

配置格式：
    "link_groups": [["did_A", "did_B"], ["did_C", "did_D", "did_E"]]
也兼容按「键」绑定（多键开关的某一键）：
    "link_groups": [["did_A|on-2", "did_B|on-5"]]
"""
import logging
import api as A

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel,
                               QScrollArea, QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, isDarkTheme

log = logging.getLogger("link")


# ---------------- 解析 / 查询 ----------------
def normalize_groups(raw):
    """把配置里的组规范化：去空、去重、去掉不足 2 个成员的组"""
    out = []
    seen = set()
    for g in raw or []:
        try:
            items = [str(x).strip() for x in g if str(x).strip()]
        except Exception:
            continue
        # 组内去重（保序）
        uniq = []
        for it in items:
            if it not in uniq:
                uniq.append(it)
        items = uniq
        if len(items) < 2:
            continue
        key = tuple(sorted(items))
        if key in seen:
            continue
        seen.add(key)
        out.append(items)
    return out


def base_did(entry):
    """'did|on-2' -> 'did'；'did' -> 'did'"""
    return str(entry).split("|", 1)[0]


def peers_of(groups, did):
    """返回与该 did 同组的所有 entry（不含自己）"""
    did = str(did)
    out = []
    for g in groups:
        if any(base_did(x) == did for x in g):
            for x in g:
                if base_did(x) != did and x not in out:
                    out.append(x)
    return out


def group_of(groups, did):
    """返回该 did 所在的组（第一个匹配），没有返回 []"""
    did = str(did)
    for g in groups:
        if any(base_did(x) == did for x in g):
            return list(g)
    return []


class LinkBus(QObject):
    """广播总线：一处状态变化 → 通知全组 UI

    sync   ：来自后台刷新（对齐一次，不做长期覆盖）
    intent ：来自用户操作（8 秒内以用户意图为准，避免慢设备把状态刷回去）
    """
    sync = Signal(str, bool)      # (did, on) 刷新驱动
    intent = Signal(str, bool)    # (did, on) 用户驱动


# ---------------- 选择联动设备的对话框 ----------------
class LinkGroupDialog(QDialog):
    """勾选要联动的设备（只列可控设备），保存成一组"""

    def __init__(self, parent, card, devices, groups, on_save):
        super().__init__(parent)
        self.card = card
        self.devices = devices
        self.groups = groups
        self.on_save = on_save
        self.setWindowTitle("设置联动组")
        self.setMinimumSize(420, 460)
        bg = "#2A2D33" if isDarkTheme() else "#FFFFFF"
        fg = "#E5E7EB" if isDarkTheme() else "#1F2937"
        self.setStyleSheet(f"QDialog{{background:{bg};}}")

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        tip = QLabel("勾选和「%s」控制同一盏灯的设备。\n"
                     "只有勾选的设备会同步开关状态，不会影响其他设备。" % card.name,
                     self)
        tip.setWordWrap(True)
        tip.setStyleSheet(f"background:transparent;color:{fg};font-size:12px;")
        root.addWidget(tip)

        area = QScrollArea(self)
        area.setWidgetResizable(True)
        area.setStyleSheet("QScrollArea{border:none;background:transparent;}")
        holder = QWidget()
        holder.setStyleSheet("background:transparent;")
        hb = QVBoxLayout(holder)
        hb.setContentsMargins(2, 2, 2, 2)
        hb.setSpacing(4)

        current = set(group_of(groups, card.did))
        self._boxes = {}
        for d in devices:
            did = str(d.get("did"))
            if did == str(card.did):
                continue
            name = str(d.get("name") or d.get("model") or did)
            cb = QCheckBox(name, holder)
            cb.setStyleSheet(f"background:transparent;color:{fg};font-size:13px;")
            cb.setChecked(did in current)
            if not A.is_online(d):
                cb.setText(name + "（离线）")
            self._boxes[did] = cb
            hb.addWidget(cb)
        hb.addStretch(1)
        area.setWidget(holder)
        root.addWidget(area, 1)

        row = QHBoxLayout()
        btn_clear = PushButton("解除联动", self)
        btn_clear.clicked.connect(self._clear)
        row.addWidget(btn_clear)
        row.addStretch(1)
        btn_cancel = PushButton("取消", self)
        btn_cancel.clicked.connect(self.reject)
        row.addWidget(btn_cancel)
        btn_ok = PushButton("保存", self)
        btn_ok.clicked.connect(self._save)
        row.addWidget(btn_ok)
        root.addLayout(row)

    def _selected(self):
        return [did for did, cb in self._boxes.items() if cb.isChecked()]

    def _save(self):
        picked = self._selected()
        try:
            if picked:
                self.on_save(str(self.card.did), picked)
            else:
                self.on_save(str(self.card.did), [])
        except Exception:
            log.exception("保存联动组失败")
        self.accept()

    def _clear(self):
        try:
            self.on_save(str(self.card.did), [])
        except Exception:
            log.exception("解除联动失败")
        self.accept()
