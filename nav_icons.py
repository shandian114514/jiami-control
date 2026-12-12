# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""导航栏线条图标：房间 / 类型 / 工具（避免一堆文件夹）"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap


def _pm(kind, color="#3F4A5A", size=96):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color), 6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.scale(size / 96.0, size / 96.0)
    if kind == "rooms":
        p.drawRoundedRect(QRectF(16, 16, 64, 64), 6, 6)
        p.drawLine(48, 16, 48, 56)
        p.drawLine(16, 56, 48, 56)
        p.drawArc(QRectF(34, 42, 28, 28), 0, 90 * 16)
        p.setBrush(QColor(color)); p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(39, 47, 8, 8))
    elif kind == "types":
        for x, y in ((16, 16), (52, 16), (16, 52), (52, 52)):
            p.drawRoundedRect(QRectF(x, y, 28, 28), 7, 7)
    else:
        for y, x in ((24, 30), (48, 58), (72, 36)):
            p.drawLine(16, y, 80, y)
            p.setBrush(QColor("#FFFFFF")); p.drawEllipse(QRectF(x - 7, y - 7, 14, 14))
            p.setBrush(Qt.BrushStyle.NoBrush); p.drawEllipse(QRectF(x - 7, y - 7, 14, 14))
    p.end()
    return pm


def nav_icon(kind, dark=False):
    color = "#E5E7EB" if dark else "#3F4A5A"
    return QIcon(_pm(kind, color))
