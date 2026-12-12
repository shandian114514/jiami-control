# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""手动绑定控制目标

米家 API 不会告诉你「哪个开关控制哪盏灯」，所以：
- 绝不按名字相似 / 同房间自动猜
- 只由用户在右键菜单里手动指定
- 配置存在 config.json 的 bindings: {"开关did": "目标灯did"}
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QRadioButton,
                               QScrollArea, QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, isDarkTheme

log = logging.getLogger("binding")


class BindTargetDialog(QDialog):
    """选择这组开关要控制的目标设备（灯/空调）"""

    def __init__(self, parent, source_name, candidates, current=None, on_pick=None):
        super().__init__(parent)
        self.on_pick = on_pick
        self._buttons = {}
        self.setWindowTitle("绑定控制目标")
        self.setMinimumSize(420, 460)
        dark = isDarkTheme()
        bg = "#2A2D33" if dark else "#FFFFFF"
        fg = "#E5E7EB" if dark else "#1F2937"
        sub = "#9CA3AF" if dark else "#6B7280"
        self.setStyleSheet(f"QDialog{{background:{bg};}}")

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        tip = QLabel(
            "「%s」要控制哪台设备？\n\n"
            "· 绑定后：两个（或多个）开关会和这盏灯合并成【一张大卡片】\n"
            "· 大卡上只有【一个总开关】，点它整组一起开 / 一起关\n"
            "· 卡片上会列出所有联动的开关名字\n"
            "· 点大卡片会打开二级窗口，可以单独控制其中任何一个\n"
            "· 不绑定就永远不会自动合并\n" % source_name, self)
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
        hb.setSpacing(6)

        for dev in candidates:
            did = str(dev.get("did"))
            name = str(dev.get("name") or "")
            rb = QRadioButton(name, holder)
            rb.setStyleSheet(f"background:transparent;color:{fg};font-size:13px;")
            rb.setChecked(did == str(current or ""))
            self._buttons[did] = rb
            hb.addWidget(rb)
        hb.addStretch(1)
        area.setWidget(holder)
        root.addWidget(area, 1)

        row = QHBoxLayout()
        if current:
            btn_unbind = PushButton("解除绑定", self)
            btn_unbind.clicked.connect(self._unbind)
            row.addWidget(btn_unbind)
        row.addStretch(1)
        cancel = PushButton("取消", self)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        ok = PushButton("确定", self)
        ok.clicked.connect(self._save)
        row.addWidget(ok)
        root.addLayout(row)

    def _picked(self):
        for did, rb in self._buttons.items():
            if rb.isChecked():
                return did
        return None

    def _save(self):
        did = self._picked()
        if self.on_pick:
            try:
                self.on_pick(did)          # None = 解除
            except Exception:
                log.exception("保存绑定失败")
        self.accept()

    def _unbind(self):
        if self.on_pick:
            try:
                self.on_pick(None)
            except Exception:
                log.exception("解除绑定失败")
        self.accept()
