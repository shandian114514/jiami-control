# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""功率明细弹层：哪台设备用了多少电，一眼看清"""
from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QScrollArea,
                               QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, isDarkTheme

log = logging.getLogger("jiami.power")


def _c():
    dark = isDarkTheme()
    return {
        "surface": "#171A20" if dark else "#FFFFFF",
        "line": "#262B33" if dark else "#ECEDF1",
        "text": "#F2F4F7" if dark else "#0B0D12",
        "sub": "#9BA3AF" if dark else "#6B7280",
        "muted": "#7B8494" if dark else "#9AA1AC",
        "chip": "#1E232B" if dark else "#F4F6FA",
        "accent": "#5B8CFF" if dark else "#2F6BFF",
        "accent2": "#9B7CFF" if dark else "#7C5CFF",
    }


def _font(size, weight=QFont.Weight.Normal):
    f = QFont("Microsoft YaHei UI")
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


class _Row(QWidget):
    def __init__(self, name, watt, energy, maxw, parent=None):
        super().__init__(parent)
        self._name = name
        self._watt = watt
        self._energy = energy
        self._max = maxw or 1.0
        self.setFixedHeight(48)

    def paintEvent(self, e):
        c = _c()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect()
        p.setPen(QColor(c["text"]))
        p.setFont(_font(12.5, QFont.Weight.Medium))
        fm = QFontMetrics(p.font())
        nm = fm.elidedText(self._name, Qt.TextElideMode.ElideRight, int(r.width() * 0.5))
        p.drawText(QRectF(0, 4, r.width() * 0.52, 18),
                   int(Qt.AlignmentFlag.AlignLeft), nm)
        p.setPen(QColor(c["sub"]))
        p.setFont(_font(11))
        right = ("%.0f W" % self._watt)
        if self._energy:
            right += "   %.2f kWh" % self._energy
        p.drawText(QRectF(r.width() * 0.45, 4, r.width() * 0.55 - 2, 18),
                   int(Qt.AlignmentFlag.AlignRight), right)
        # 进度条
        track = QRectF(0, 30, r.width(), 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 36) if isDarkTheme() else QColor(0, 0, 0, 14))
        p.drawRoundedRect(track, 2.5, 2.5)
        w = max(6.0, track.width() * min(1.0, self._watt / self._max))
        bar = QRectF(0, 30, w, 5)
        g = QLinearGradient(bar.topLeft(), bar.topRight())
        g.setColorAt(0, QColor(c["accent"]))
        g.setColorAt(1, QColor(c["accent2"]))
        p.setBrush(g)
        p.drawRoundedRect(bar, 2.5, 2.5)


class PowerDetail(QDialog):
    def __init__(self, items, total_watt=None, total_energy=None, parent=None):
        super().__init__(parent)
        c = _c()
        self.setWindowTitle("实时功率明细")
        self.resize(520, 520)
        self.setStyleSheet(f"QDialog{{background:{c['surface']};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 16)
        lay.setSpacing(12)

        head = QLabel("实时功率明细", self)
        head.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:20px;font-weight:700;")
        lay.addWidget(head)

        sub = QLabel("", self)
        parts = []
        if total_watt is not None:
            parts.append("合计 %d W" % round(total_watt))
        if total_energy is not None:
            parts.append("今日 %.2f kWh" % total_energy)
        sub.setText(" · ".join(parts) or "按当前功率排序")
        sub.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11.5px;")
        lay.addWidget(sub)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        scroll.viewport().setStyleSheet("background:transparent;")
        inner = QWidget()
        inner.setStyleSheet("background:transparent;")
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 4, 8, 4)
        box.setSpacing(6)
        items = list(items or [])
        maxw = max([float(i.get("watt") or 0) for i in items] or [1.0]) or 1.0
        if not items:
            tip = QLabel("目前没有正在耗电的设备", inner)
            tip.setStyleSheet(
                f"background:transparent;color:{c['sub']};font-size:12px;")
            box.addWidget(tip)
        for it in items:
            box.addWidget(_Row(str(it.get("name") or "设备"),
                               float(it.get("watt") or 0),
                               it.get("energy"), maxw, inner))
        box.addStretch(1)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        close = PushButton("关闭", self)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
