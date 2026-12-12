# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""页面极光背景：统一的低透明蓝/青/紫光斑"""
import math

from PySide6.QtCore import QPointF, QTimer, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget
from qfluentwidgets import isDarkTheme


class AuroraBody(QWidget):
    def __init__(self, parent, bg, accent, fast=False, strong=True, dots=False):
        super().__init__(parent)
        self._bg = QColor(bg)
        self._accent = QColor(accent)
        self._fast = bool(fast)
        self._strong = bool(strong)
        self._dots_on = bool(dots)
        self._cache = None
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(120 if fast else 2200)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self):
        if not self.isVisible():
            return
        self._phase += 0.18 if self._fast else 0.35
        self._cache = None
        self.update()

    def set_dots(self, dots):
        self._dots_on = bool(dots)
        self._cache = None
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._cache = None

    def paintEvent(self, e):
        if self._cache is None:
            pm = QPixmap(self.size())
            pm.fill(self._bg)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            dark = isDarkTheme()
            w, h = max(1, self.width()), max(1, self.height())
            k = 1.0 if self._strong else 0.65
            blobs = (
                (0.18 + 0.05 * math.sin(self._phase), 0.10,
                 max(w, h) * 0.66, QColor(self._accent),
                 int((42 if dark else 30) * k)),
                (0.88 + 0.04 * math.cos(self._phase * 0.8), 0.22,
                 max(w, h) * 0.54, QColor("#38BDF8"),
                 int((32 if dark else 24) * k)),
                (0.55 + 0.04 * math.cos(self._phase * 0.55),
                 0.92 + 0.03 * math.sin(self._phase * 0.6),
                 max(w, h) * 0.58, QColor("#A78BFA"),
                 int((26 if dark else 18) * k)),
            )
            for fx, fy, rad, col, alpha in blobs:
                c = QColor(col); c.setAlpha(alpha)
                g = QRadialGradient(QPointF(w * fx, h * fy), rad)
                g.setColorAt(0, c)
                c2 = QColor(col); c2.setAlpha(0)
                g.setColorAt(1, c2)
                p.fillRect(self.rect(), g)
            if self._dots_on:
                # 点阵是可选装饰，默认关闭；开启后所有场景统一显示
                dot = QColor("#1D4ED8" if not dark else "#93C5FD")
                dot.setAlpha(34 if not dark else 42)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(dot)
                for yy in range(20, h, 36):
                    for xx in range(20, w, 36):
                        p.drawEllipse(QPointF(xx, yy), 2.5, 2.5)
            if self._fast:
                # 柔光带缓慢横向移动，取代每帧跳 20px 的细斜线
                span = w + 360
                sx = -180 + (self._phase * 22) % span
                sweep = QLinearGradient(QPointF(sx, 0), QPointF(sx + 210, h))
                c0 = QColor("#FFFFFF" if not dark else "#93C5FD"); c0.setAlpha(0)
                c1 = QColor("#FFFFFF" if not dark else "#93C5FD"); c1.setAlpha(26 if not dark else 20)
                sweep.setColorAt(0.0, c0); sweep.setColorAt(0.45, c1); sweep.setColorAt(1.0, c0)
                p.fillRect(self.rect(), sweep)
            p.end()
            self._cache = pm
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.end()
