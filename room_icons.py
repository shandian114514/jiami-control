# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""房间图标：自己画的线条图标，不再用文件夹"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

KINDS = ("home", "bed", "sofa", "kitchen", "bath", "study", "door", "plant")


def pixmap(kind="home", color="#3F4A5A", size=56):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color), max(2.0, size / 18.0))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.scale(size / 48.0, size / 48.0)
    if kind == "bed":
        p.drawLine(10, 34, 10, 16); p.drawLine(10, 22, 38, 22)
        p.drawLine(10, 34, 40, 34); p.drawLine(16, 22, 16, 18)
        p.drawRoundedRect(QRectF(20, 18, 18, 9), 3, 3)
    elif kind == "sofa":
        p.drawRoundedRect(QRectF(8, 22, 32, 14), 5, 5)
        p.drawLine(12, 22, 12, 16); p.drawLine(36, 22, 36, 16)
        p.drawLine(13, 36, 13, 40); p.drawLine(35, 36, 35, 40)
    elif kind == "kitchen":
        p.drawRoundedRect(QRectF(10, 20, 24, 15), 4, 4)
        p.drawLine(34, 24, 40, 24); p.drawLine(40, 24, 40, 31)
        p.drawLine(14, 20, 14, 14); p.drawLine(20, 20, 20, 14)
    elif kind == "bath":
        p.drawLine(14, 12, 14, 20); p.drawLine(14, 20, 26, 20)
        p.drawRoundedRect(QRectF(20, 20, 6, 8), 2, 2)
        p.drawArc(QRectF(12, 28, 24, 12), 0, 180 * 16)
    elif kind == "study":
        p.drawRoundedRect(QRectF(12, 16, 10, 20), 2, 2)
        p.drawRoundedRect(QRectF(26, 16, 10, 20), 2, 2)
        p.drawLine(22, 18, 26, 18)
    elif kind == "door":
        p.drawRoundedRect(QRectF(16, 10, 18, 28), 2, 2)
        p.drawLine(20, 24, 24, 24)
    elif kind == "plant":
        p.drawLine(24, 38, 24, 24)
        p.drawArc(QRectF(10, 14, 20, 14), 0, 180 * 16)
        p.drawArc(QRectF(20, 10, 18, 14), 0, 150 * 16)
        p.drawLine(14, 38, 34, 38)
    else:
        p.drawLine(10, 24, 24, 12); p.drawLine(24, 12, 38, 24)
        p.drawLine(14, 22, 14, 38); p.drawLine(34, 22, 34, 38)
        p.drawLine(14, 38, 34, 38)
    p.end()
    return pm


def icon(kind="home", dark=False):
    return QIcon(pixmap(kind, "#C7CEDB" if dark else "#3F4A5A"))
