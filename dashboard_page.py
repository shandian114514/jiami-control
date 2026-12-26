# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""全屋全息数据仪表盘（整份重写版）

结构：玻璃卡 + 极光背景 + 分设备数据 + 设备墙 + 入场光扫。
所有绘制基于 QPainter，静态玻璃层缓存为 pixmap，动画 20fps 且页面不可见时暂停。
"""
from __future__ import annotations

import device_spec as _S
import logging
import math
import time

from PySide6.QtCore import (Property, QEasingCurve, QEvent, QPointF, QPropertyAnimation,
                            QRectF, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import (QCursor, QColor, QFont, QFontMetrics, QImage, QLinearGradient,
                          QPainter, QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QGraphicsDropShadowEffect, QLabel, QMenu, QPushButton,
                               QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, isDarkTheme
from floating_game import FloatingGame
from observation import ObservationOverlay

log = logging.getLogger("jiami.dash")

RADIUS = 24


def palette():
    dark = isDarkTheme()
    if dark:
        return {
            "bg1": QColor("#070A12"), "bg2": QColor("#0B1322"), "bg3": QColor("#111A2B"),
            "aurora1": QColor(76, 141, 255), "aurora2": QColor(155, 124, 255),
            "aurora3": QColor(64, 220, 200),
            "text": QColor("#F3F6FB"), "sub": QColor(218, 226, 239, 190),
            "muted": QColor(200, 210, 226, 145),
            "glass": QColor(11, 18, 31, 234), "sheen": QColor(255, 255, 255, 12),
            "stroke": QColor(255, 255, 255, 32),
            "shadow": QColor(0, 0, 0, 150),
            "accent": QColor("#7BA7FF"), "accent2": QColor("#B59CFF"),
            "good": QColor("#5FE0B7"), "card": QColor("#171A20"),
        }
    return {
        "bg1": QColor("#FDFDFF"), "bg2": QColor("#F2F5FB"), "bg3": QColor("#E9EEF8"),
        "aurora1": QColor(120, 165, 255), "aurora2": QColor(190, 160, 255),
        "aurora3": QColor(120, 220, 210),
        "text": QColor("#0B0F17"), "sub": QColor("#3D4757"), "muted": QColor("#7A8496"),
        "glass": QColor(255, 255, 255, 238), "sheen": QColor(255, 255, 255, 120),
        "stroke": QColor("#D5DEEA"),
        "shadow": QColor(42, 58, 92, 36),
        "accent": QColor("#2F6BFF"), "accent2": QColor("#7C5CFF"),
        "good": QColor("#12B886"), "card": QColor("#FFFFFF"),
    }


def _font(size, weight=QFont.Weight.Thin):
    for fam in ("Segoe UI Variable Display Light", "Segoe UI Light",
                "Helvetica Neue", "Segoe UI"):
        f = QFont(fam)
        if f.exactMatch():
            break
    f.setPixelSize(size)
    f.setWeight(weight)
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return f


def draw_text(p, rect, text, font, color,
              align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter):
    p.setFont(font)
    p.setPen(color)
    p.drawText(QRectF(rect), int(align), text)


class GlassCard(QWidget):
    """毛玻璃卡片：缓存静态层，动态层只画光斑/内容"""

    def __init__(self, parent=None, radius=RADIUS, shadow=False):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setMouseTracking(True)
        self._radius = radius
        self._backdrop = None
        try:
            import api as _A
            self._dots_on = bool((_A.load_cfg().get("personalization") or {}).get("dots", False))
        except Exception:
            self._dots_on = False
        self._bpos = (0, 0)
        self._bg_cache = None
        self._bg_key = None
        self._hover = 0.0
        self._card_hover_enabled = True
        self._spot = None
        self._spot_r = 0.0
        self._spot_rt = 0.0
        self._reveal = 1.0
        self._anim = None
        # 悬停只复用这一条动画，避免快速 enter/leave 时两条动画互相抢 hoverValue。
        self._hover_anim = QPropertyAnimation(self, b"hoverValue", self)
        self._hover_anim.setDuration(180)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._shadow = None
        if shadow:
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(56)
            eff.setOffset(0, 18)
            eff.setColor(palette()["shadow"])
            self.setGraphicsEffect(eff)
            self._shadow = eff

    def get_hover(self):
        return self._hover

    def set_hover(self, v):
        self._hover = float(v)
        self.update()

    hoverValue = Property(float, get_hover, set_hover)

    def get_reveal(self):
        return self._reveal

    def set_reveal(self, v):
        self._reveal = max(0.0, min(1.0, float(v)))
        self.update()

    revealValue = Property(float, get_reveal, set_reveal)

    def set_backdrop(self, pixmap, pos):
        self._backdrop = pixmap
        self._bpos = pos
        self._bg_cache = None
        self.update()

    def _animate_hover(self, target):
        try:
            self._hover_anim.stop()
            self._hover_anim.setStartValue(float(self._hover))
            self._hover_anim.setEndValue(float(target))
            self._hover_anim.start()
        except Exception:
            self._hover = float(target)
            self.update()

    def enterEvent(self, e):
        self._animate_hover(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._spot = None
        self._animate_hover(0.0)
        super().leaveEvent(e)

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)

    def _paint_static(self):
        c = palette()
        w, h = self.width(), self.height()
        pm = QPixmap(max(1, w), max(1, h))
        pm.fill(Qt.GlobalColor.transparent)
        bp = QPainter(pm)
        bp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, w, h)
        path = QPainterPath()
        path.addRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), self._radius, self._radius)
        bp.setClipPath(path)
        if self._backdrop is not None:
            bd = self._backdrop
            src = QRectF(self._bpos[0], self._bpos[1], w, h)
            valid = src.intersected(QRectF(0, 0, bd.width(), bd.height()))
            if valid.width() >= 2 and valid.height() >= 2:
                # 拉伸有效区域铺满卡片，避免右侧越界后变透明/发灰
                bp.drawPixmap(rect, bd, valid)
            else:
                bp.fillRect(rect, c["bg3"])
        else:
            bp.fillRect(rect, c["bg3"])
        bp.fillPath(path, QColor(c["glass"]))
        sheen = QLinearGradient(rect.topLeft(), QPointF(rect.right(), rect.bottom()))
        sc = QColor(c["sheen"])
        sheen.setColorAt(0.0, sc)
        sc2 = QColor(sc); sc2.setAlpha(0)
        sheen.setColorAt(0.55, sc2)
        bp.fillPath(path, sheen)
        pen = QPen(QColor(c["stroke"]))
        pen.setWidthF(1.0)
        bp.setPen(pen)
        bp.setBrush(Qt.BrushStyle.NoBrush)
        bp.drawPath(path)
        bp.end()
        return pm

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setOpacity(0.86 + 0.14 * self._reveal)
        p.translate(0, (1.0 - self._reveal) * 12)
        rect = QRectF(0, 0, self.width(), self.height())
        path = QPainterPath()
        path.addRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), self._radius, self._radius)
        key = (self.width(), self.height(), id(self._backdrop), self._bpos,
               isDarkTheme(), self._radius)
        if self._bg_cache is None or self._bg_key != key:
            self._bg_cache = self._paint_static()
            self._bg_key = key
        p.setClipPath(path)
        p.drawPixmap(0, 0, self._bg_cache)
        p.setOpacity(1.0)            # 文字/图标不跟着入场淡入，始终保持锐利
        if self._card_hover_enabled and self._hover > 0:
            if isDarkTheme():
                _hc = QColor(123, 167, 255); _hc.setAlpha(int(12 * self._hover))
            else:
                _hc = QColor(255, 255, 255); _hc.setAlpha(int(26 * self._hover))
            p.fillPath(path, _hc)
        try:
            self.paint_content(p)
        except Exception:
            pass
        p.end()

    def paint_content(self, p):
        pass


# --------------------------------------------------------------------------- 温度
class TempCard(GlassCard):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, radius=30)
        self._has = False
        self._shown = 0
        self._target = 0.0
        self._sensors = []
        self._phase = 0.0
        self._anim_t0 = 0.0
        self._anim_from = 0.0
        self._anim_to = 0.0
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_anim)
        self._no_anim = False

    def set_animated(self, on):
        self._no_anim = not bool(on)
        if self._no_anim:
            try:
                self._anim_timer.stop()
                self._shown = float(self._target)
                self.update()
            except Exception:
                pass

    def set_value(self, v, sensors=None):
        _sensors = list(sensors) if sensors is not None else self._sensors
        _sensors_changed = _sensors != self._sensors
        self._sensors = _sensors
        if v is None:
            if not self._has:
                self.update()
            return
        try:
            v = float(v)
        except Exception:
            return
        if self._has and abs(v - self._target) < 0.001:
            if _sensors_changed:
                self.update()
            return
        self._target = v
        if getattr(self, "_no_anim", False):
            self._has = True
            self._shown = v
            try: self._anim_timer.stop()
            except Exception: pass
            self.update()
            return
        if not self._has:
            self._has = True
            self._shown = max(0.6, v * 0.78)
        self._start_anim(self._shown, v)

    def _start_anim(self, start, end):
        if getattr(self, "_no_anim", False):
            self._shown = float(end)
            try: self._anim_timer.stop()
            except Exception: pass
            self.update()
            return
        self._anim_from = float(start)
        self._anim_to = float(end)
        self._shown = float(start)
        self._anim_t0 = time.time()
        self._anim_timer.start()
        self.update()

    def _tick_anim(self):
        try:
            p = min(1.0, (time.time() - self._anim_t0) / 0.7)
            e = 1.0 - (1.0 - p) ** 3
            self._shown = self._anim_from + (self._anim_to - self._anim_from) * e
            if p >= 1.0:
                self._shown = self._anim_to
                self._anim_timer.stop()
            self.update()
        except Exception:
            self._anim_timer.stop()

    def _on_value(self, v):
        self._shown = float(v)
        self.update()

    def _settle(self):
        pass

    def tick(self, phase):
        self._phase = phase
        self.update()

    def replay(self):
        t = float(getattr(self, "_target", 0) or 0)
        if t <= 0.01:
            return
        self._has = True
        self._start_anim(max(0.6, t * 0.78), t)


    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            try:
                self.clicked.emit()
            except Exception:
                pass
        super().mousePressEvent(e)

    def paint_content(self, p):
        c = palette()
        r = self.rect()
        glow = 0.5 if isDarkTheme() else 0.5 + 0.5 * math.sin(self._phase * 1.1)
        g = QRadialGradient(QPointF(r.width() * 0.28, r.height() * 0.40),
                            min(r.width(), r.height()) * (0.28 if isDarkTheme() else 0.34 + 0.03 * glow))
        g.setColorAt(0.0, QColor(c["accent"].red(), c["accent"].green(),
                                 c["accent"].blue(), int(12 + 8 * glow)))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(r, g)

        draw_text(p, QRectF(36, 24, r.width() - 72, 18),
                  "全屋平均温度",
                  _font(12, QFont.Weight.Medium), QColor(c["sub"]))
        txt = "%.1f°" % self._shown if self._has else "—"
        _num_y = 38
        draw_text(p, QRectF(34, _num_y, r.width() - 60,
                            int(min(r.height() * 0.42, 58))),
                  txt, _font(int(min(r.height() * 0.34, 52)), QFont.Weight.Thin),
                  QColor(c["text"]))

        rows = [] if r.height() < 190 else self._sensors[:4]
        y = (int(r.height() - 28) if r.height() < 190
             else int(r.height() * 0.52))
        avail = int(r.height() - y - 14)
        n = min(len(rows), 4)
        row_h = int(avail / n) if n else 0
        for s in rows[:n]:
            val = s.get("temp")
            if val is None:
                continue
            fm = QFontMetrics(_font(11.5))
            nm = fm.elidedText(str(s.get("name") or "传感器"),
                               Qt.TextElideMode.ElideRight, int(r.width() * 0.48))
            draw_text(p, QRectF(38, y, r.width() * 0.50, row_h), nm,
                      _font(11.5), QColor(c["sub"]))
            draw_text(p, QRectF(r.width() * 0.58, y, r.width() * 0.34, row_h),
                      "%.1f°" % float(val), _font(13.5, QFont.Weight.Light),
                      QColor(c["text"]),
                      Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            y += row_h


# --------------------------------------------------------------------------- 湿度
class HumidityCard(GlassCard):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = None
        self._sensors = []
        self._phase = 0.0

    def set_value(self, v, sensors=None):
        _sensors = list(sensors) if sensors is not None else self._sensors
        try:
            _value = None if v is None else float(v)
        except Exception:
            _value = None
        if _value == self._value and _sensors == self._sensors:
            return
        self._sensors = _sensors
        self._value = _value
        self.update()

    def tick(self, phase):
        self._phase = phase
        self.update()

    def replay(self):
        """重新进总览时，从 0 再数一遍当前温度（用 _target，别被上一次的 0 带偏）"""
        try:
            t = float(getattr(self, "_target", 0) or 0)
        except Exception:
            return
        if t <= 0.01:
            return
        self._anim.stop()
        self._has = True
        self._shown = max(0.6, t * 0.78)
        self.update()
        self._anim.setStartValue(self._shown)
        self._anim.setEndValue(t)
        self._anim.start()
        QTimer.singleShot(1000, self._settle)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            try:
                self.clicked.emit()
            except Exception:
                pass
        super().mousePressEvent(e)

    def paint_content(self, p):
        c = palette()
        r = self.rect()
        draw_text(p, QRectF(26, 18, r.width() - 52, 18),
                  "平均湿度",
                  _font(11.5, QFont.Weight.Medium), QColor(c["sub"]))
        txt = "—" if self._value is None else "%d%%" % round(self._value)
        draw_text(p, QRectF(24, 38, r.width() * 0.55, 40), txt,
                  _font(30, QFont.Weight.Thin), QColor(c["text"]))

        cx = r.width() * 0.76
        cy = r.height() * 0.46
        size = min(r.width(), r.height()) * 0.20
        size *= 1.0 if isDarkTheme() else 1.0 + 0.03 * math.sin(self._phase * 1.6)
        path = QPainterPath()
        top = QPointF(cx, cy - size)
        path.moveTo(top)
        path.cubicTo(cx + size * 0.85, cy - size * 0.25,
                     cx + size * 0.62, cy + size * 0.62, cx, cy + size * 0.62)
        path.cubicTo(cx - size * 0.62, cy + size * 0.62,
                     cx - size * 0.85, cy - size * 0.25, top.x(), top.y())
        grad = QLinearGradient(QPointF(cx, cy - size), QPointF(cx, cy + size))
        grad.setColorAt(0, QColor(c["accent2"].red(), c["accent2"].green(),
                                  c["accent2"].blue(), 205))
        grad.setColorAt(1, QColor(c["accent"].red(), c["accent"].green(),
                                  c["accent"].blue(), 90))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawPath(path)

        rows = [s for s in self._sensors if s.get("hum") is not None]
        # 窗口模式下右侧卡片可能只有 90–110px，硬塞传感器行会露出半行
        if r.height() >= 150:
            rows = rows[:2]
        elif r.height() >= 118:
            rows = rows[:1]
        else:
            rows = []
        y = int(r.height() - 16 - len(rows) * 20)
        for s in rows:
            fm = QFontMetrics(_font(10.5))
            nm = fm.elidedText(str(s.get("name") or "传感器"),
                               Qt.TextElideMode.ElideRight, int(r.width() * 0.48))
            draw_text(p, QRectF(26, y, r.width() * 0.52, 20), nm,
                      _font(10.5), QColor(c["sub"]))
            draw_text(p, QRectF(r.width() * 0.56, y, r.width() * 0.24, 20),
                      "%d%%" % round(float(s.get("hum"))), _font(11.5, QFont.Weight.Light),
                      QColor(c["text"]),
                      Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            y += 20


# --------------------------------------------------------------------------- 功率
class EnergyCard(GlassCard):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._watt = None
        self._energy = None
        self._top = []
        self._phase = 0.0

    def mousePressEvent(self, e):
        self.clicked.emit()
        super().mousePressEvent(e)

    def set_value(self, watt=None, energy=None, top=None):
        try:
            _watt = None if watt is None else float(watt)
        except Exception:
            _watt = None
        try:
            _energy = None if energy is None else float(energy)
        except Exception:
            _energy = None
        _top = list(top) if top is not None else self._top
        if (_watt == self._watt and _energy == self._energy
                and _top == self._top):
            return
        self._watt = _watt
        self._energy = _energy
        self._top = _top
        self.update()

    def tick(self, phase):
        self._phase = phase
        self.update()

    def paint_content(self, p):
        c = palette()
        r = self.rect()
        draw_text(p, QRectF(26, 18, r.width() - 52, 18),
                  "实时功率",
                  _font(11.5, QFont.Weight.Medium), QColor(c["sub"]))
        txt = "—" if self._watt is None else "%d W" % round(self._watt)
        draw_text(p, QRectF(24, 38, r.width() * 0.55, 40), txt,
                  _font(28, QFont.Weight.Thin), QColor(c["text"]))
        if self._energy is not None:
            draw_text(p, QRectF(r.width() * 0.5, 18, r.width() * 0.46 - 26, 18),
                      "今日 %.2f kWh" % self._energy, _font(10.5),
                      QColor(c["muted"]),
                      Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        tops = [t for t in self._top if t.get("watt")]
        if not tops:
            return
        maxw = max(float(t["watt"]) for t in tops) or 1.0
        y = 86
        row_h = 28
        n = max(1, int((r.height() - y - 10) // row_h))
        for t in tops[:n]:
            wv = float(t.get("watt") or 0)
            fm = QFontMetrics(_font(10))
            nm = fm.elidedText(str(t.get("name") or "设备"),
                               Qt.TextElideMode.ElideRight, int(r.width() * 0.48))
            draw_text(p, QRectF(26, y, r.width() * 0.52, 14), nm, _font(10),
                      QColor(c["sub"]))
            draw_text(p, QRectF(r.width() * 0.60, y, r.width() * 0.32, 14),
                      "%d W" % round(wv), _font(10, QFont.Weight.Medium),
                      QColor(c["text"]),
                      Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 36) if isDarkTheme() else QColor(0, 0, 0, 14))
            p.drawRoundedRect(QRectF(26, y + 17, r.width() - 52, 3.5), 2, 2)
            bar = QRectF(26, y + 17, max(18.0, (r.width() - 52) * (wv / maxw)), 3.5)
            g = QLinearGradient(bar.topLeft(), bar.topRight())
            g.setColorAt(0, c["accent"]); g.setColorAt(1, c["accent2"])
            p.setBrush(g)
            p.drawRoundedRect(bar, 2, 2)
            y += row_h


# --------------------------------------------------------------------------- 小块
class StatCard(GlassCard):
    clicked = Signal()

    def __init__(self, label, parent=None, accent=None, shadow=False):
        super().__init__(parent, shadow=shadow)
        self._label = label
        self._value = "0"
        self._accent = accent
        self._no_anim = False

    def set_value(self, v):
        try:
            target = int(round(float(v)))
        except Exception:
            self._value = str(v)
            self._shown = None
            self.update()
            return
        if getattr(self, "_shown", None) == target:
            self._value = str(target)
            return
        if getattr(self, "_no_anim", False):
            try:
                old = getattr(self, "_anim", None)
                if old is not None:
                    old.stop()
            except Exception:
                pass
            self._shown = target
            self._value = str(target)
            self.update()
            return
        start = getattr(self, "_shown", None)
        if start is None:
            start = 0
        try:
            old = getattr(self, "_anim", None)
            if old is not None:
                old.stop()
        except Exception:
            pass
        self._value = str(int(start))
        self.update()
        anim = QVariantAnimation(self)
        anim.setStartValue(float(start))
        anim.setEndValue(float(target))
        anim.setDuration(480)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        def _step(val, card=self):
            try:
                card._value = str(int(round(float(val))))
                card._shown = float(val)
                card.update()
            except Exception:
                pass
        anim.valueChanged.connect(_step)
        def _end(card=self, t=target):
            card._shown = t
            card._value = str(t)
            card.update()
        anim.finished.connect(_end)
        self._anim = anim
        anim.start()

    def set_animated(self, on):
        self._no_anim = not bool(on)
        if self._no_anim:
            try:
                old = getattr(self, "_anim", None)
                if old is not None:
                    old.stop()
                t = int(round(float(getattr(self, "_shown", 0) or 0)))
                self._value = str(t)
                self._shown = float(t)
                self.update()
            except Exception:
                pass

    def replay(self):
        """重新进总览时，从 0 再数一遍当前值"""
        if getattr(self, "_no_anim", False):
            return
        try:
            t = int(round(float(getattr(self, "_shown", 0) or 0)))
        except Exception:
            return
        self._shown = 0
        self._value = "0"
        self.update()
        self.set_value(t)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            try:
                self.clicked.emit()
            except Exception:
                pass
        super().mousePressEvent(e)

    def paint_content(self, p):
        c = palette()
        r = self.rect()
        acc = self._accent or c["accent"]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(acc.red(), acc.green(), acc.blue(), 40))
        p.drawEllipse(QPointF(r.width() - 26, 24), 4.5, 4.5)
        draw_text(p, QRectF(22, 18, r.width() - 40, 40),
                  self._value, _font(30, QFont.Weight.Thin), QColor(c["text"]))
        draw_text(p, QRectF(22, r.height() - 28, r.width() - 40, 18),
                  self._label, _font(10.5), QColor(c["sub"]))
        p.setPen(Qt.PenStyle.NoPen)
        _ln = QColor(acc); _ln.setAlpha(190)
        p.setBrush(_ln)
        p.drawRoundedRect(QRectF(22, r.height() - 8, 32, 3), 1.5, 1.5)


class ActivityCard(GlassCard):
    clicked = Signal()

    def __init__(self, parent=None, shadow=False):
        super().__init__(parent, shadow=shadow)
        self._total = 0
        self._online = 0
        self._phase = 0.0

    def set_value(self, total, online):
        _total = int(total or 0)
        _online = int(online or 0)
        if self._total == _total and self._online == _online:
            return
        self._total = _total
        self._online = _online
        self.update()

    def tick(self, phase):
        self._phase = phase
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            try:
                self.clicked.emit()
            except Exception:
                pass
        super().mousePressEvent(e)

    def paint_content(self, p):
        c = palette()
        r = self.rect()
        total = max(0, self._total)
        online = max(0, min(self._online, total))
        offline = max(0, total - online)
        ratio = (online / total * 100.0) if total else 0.0
        draw_text(p, QRectF(22, 10, r.width() - 44, 16), "设备活跃",
                  _font(11, QFont.Weight.Medium), QColor(c["sub"]))
        draw_text(p, QRectF(20, 27, r.width() - 36, 30),
                  "%d / %d" % (online, total),
                  _font(22, QFont.Weight.Normal), QColor(c["text"]))
        draw_text(p, QRectF(24, 54, r.width() - 44, 16),
                  "在线 %.0f%% · 离线 %d" % (ratio, offline),
                  _font(10.5, QFont.Weight.Medium), QColor(c["sub"]))
        cols = 10
        gap = 8.0
        size = 3.5
        # 小窗 KPI 只有 88px：两排圆点会压住“在线/离线”文字，收成一排。
        rows = 1 if r.height() < 100 else 2
        slots = min(max(total, 1), cols * rows)
        on_slots = int(round(online / total * slots)) if total else 0
        x0 = 24
        y0 = r.height() - 9 - (rows - 1) * gap
        idx = 0
        for row in range(rows):
            for col in range(cols):
                if idx >= slots:
                    break
                # 在线点固定在前，离线点固定在最后
                live = idx < on_slots
                col_ = QColor(c["good"] if live else c["muted"])
                alpha = 235 if live else 150
                if live:
                    wave = 0.5 if isDarkTheme() else 0.5 + 0.5 * math.sin(self._phase * 1.8 - (col + row) * 0.5)
                    alpha = int(170 + 70 * wave)
                col_.setAlpha(max(30, min(255, alpha)))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col_)
                p.drawEllipse(QPointF(x0 + col * gap, y0 + row * gap), size, size)
                idx += 1


# --------------------------------------------------------------------------- 设备墙
def _wall_online(d):
    v = d.get("isOnline")
    if v is None:
        v = d.get("online")
    return _S.as_bool(v)


class DeviceWallCard(GlassCard):
    deviceToggled = Signal(str, str, bool)
    deviceOpen = Signal(str, str)
    openRequested = Signal(str, str)
    moreClicked = Signal()

    def __init__(self, parent=None, shadow=False):
        super().__init__(parent, shadow=shadow)
        self._devs = []
        self._tiles = []
        self._max_tiles = 12
        self._promo_cols = True
        self._promo_footer = False
        self._events = []
        self._scene_count = 0
        self._footer_h = 0
        self._hover = -1
        # 这里的 _hover 是 tile 下标，不能让基类把它当成整卡悬停。
        self._card_hover_enabled = False
        self._shown = 0
        self._more_rect = None

    def set_events(self, events):
        _ev = [e for e in (events or []) if isinstance(e, dict)]
        _sig = tuple(repr(e) for e in _ev)
        if _sig == getattr(self, "_events_sig", None):
            return
        self._events_sig = _sig
        self._events = _ev
        self.update()

    def set_scene_count(self, n):
        self._scene_count = int(n or 0)

    def set_devices(self, devices):
        items = list(devices or [])
        sig = tuple((str(d.get("did")), str(d.get("name")),
                     _S.as_bool(d.get("on")), _wall_online(d),
                     str(d.get("control") or "none")) for d in items)
        if sig == getattr(self, "_sig", None):
            return
        self._sig = sig
        self._devs = items
        self._layout_tiles()
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._hover = -1
        self._layout_tiles()

    def enterEvent(self, e):
        self.update()

    def _layout_tiles(self):
        r = self.rect()
        left, top = 24, 44
        avail_w = r.width() - left * 2
        _footer = 0
        if getattr(self, "_promo_footer", False) and r.height() > 320:
            if r.height() < 430:
                _footer = min(142, max(96, int(r.height() * 0.30)))
            else:
                _footer = min(230, max(180, int(r.height() * 0.34)))
        self._footer_h = _footer
        avail_h = r.height() - top - _footer - 12
        cols = (4 if getattr(self, "_promo_cols", True) and avail_w >= 620
                else max(1, int(avail_w // 176)))
        tile_w = (avail_w - (cols - 1) * 8) / cols
        items = list(self._devs)[:int(getattr(self, "_max_tiles", 8) or 8)]
        rows = max(1, int(avail_h // 44))
        tile_h = min(88, (avail_h - (rows - 1) * 8) / rows)
        rows = max(1, min(rows, (len(items) + cols - 1) // cols or 1))
        # 少设备时贴标题排，不要整块垂直居中留出一大片空白
        top = top + 4
        tiles, idx = [], 0
        for row in range(rows):
            for col in range(cols):
                if idx >= len(items):
                    break
                x = left + col * (tile_w + 8)
                y = top + row * (tile_h + 8)
                tiles.append((QRectF(x, y, tile_w, tile_h), idx))
                idx += 1
        self._tiles = tiles
        self._shown = idx

    def _idx_at(self, pos):
        for rect, i in self._tiles:
            if rect.contains(pos):
                return i
        return -1

    def _tile_update(self, idx):
        """只重绘受影响的瓦片，不整面墙重画"""
        try:
            if 0 <= idx < len(getattr(self, "_tiles", [])):
                self.update(self._tiles[idx][0].toAlignedRect().adjusted(-3, -3, 3, 3))
            else:
                self.update()
        except Exception:
            self.update()

    def mouseMoveEvent(self, e):
        if self._more_rect is not None and self._more_rect.contains(e.position()):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            super().mouseMoveEvent(e)
            return
        i = self._idx_at(e.position())
        if i != self._hover:
            old = self._hover
            self._hover = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0
                           else Qt.CursorShape.ArrowCursor)
            self._tile_update(old)
            self._tile_update(i)
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        old = self._hover
        self._hover = -1
        self._spot = None
        self._tile_update(old)
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if (self._more_rect is not None
                and self._more_rect.contains(e.position())):
            self.moreClicked.emit()
            return
        i = self._idx_at(e.position())
        if 0 <= i < len(self._devs):
            d = self._devs[i]
            # 离线/只读/未知设备一律不进控制路径；只打开详情/设备页
            if (not _wall_online(d)
                    or str(d.get("control") or "none") != "power"):
                self.openRequested.emit(str(d.get("did")),
                                        str(d.get("name") or ""))
                return
            nxt = not _S.as_bool(d.get("on"))
            d["on"] = nxt          # 先翻转本地，UI 立刻响应
            self._tile_update(i)
            self.deviceToggled.emit(str(d.get("did")), str(d.get("name") or ""), nxt)
        super().mousePressEvent(e)

    def paint_content(self, p):
        c = palette()
        r = self.rect()
        self._layout_tiles()
        self._more_rect = None
        draw_text(p, QRectF(24, 18, r.width() - 48, 18), "全屋可控设备",
                  _font(11.5, QFont.Weight.Medium), QColor(c["sub"]))
        _hidden = max(0, len(self._devs) - self._shown)
        try:
            _on_n = sum(1 for d in self._devs if _wall_online(d))
            _cnt = "%d / %d 在线" % (_on_n, len(self._devs))
            draw_text(p, QRectF(r.width() - (242 if _hidden else 138), 18,
                                106, 16), _cnt,
                      _font(9.5, QFont.Weight.Medium), QColor(c["muted"]),
                      Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        except Exception:
            pass
        if _hidden > 0:
            self._more_rect = QRectF(r.width() - 132, 14, 108, 22)
            p.setBrush(QColor(c["accent"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(self._more_rect, 11, 11)
            draw_text(p, self._more_rect, "+%d 台未显示" % _hidden,
                      _font(9.5, QFont.Weight.Medium), QColor("#FFFFFF"),
                      Qt.AlignmentFlag.AlignCenter)
        fm = QFontMetrics(_font(10.5, QFont.Weight.Medium))
        for rect, idx in self._tiles:
            d = self._devs[idx]
            on = _S.as_bool(d.get("on"))
            hot = idx == self._hover and self.rect().contains(
                self.mapFromGlobal(QCursor.pos()))
            base = QColor(255, 255, 255, 255)
            if isDarkTheme():
                base = QColor(8, 14, 24, 224)
            elif hot:
                base = QColor(240, 246, 255, 255)
            if hot:
                base.setAlpha(min(255, base.alpha() + (18 if isDarkTheme() else 22)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(base)
            p.drawRoundedRect(rect, 11, 11)
            if isDarkTheme():
                _bc = QColor(255, 255, 255, 20); _bc.setAlpha(24 if hot else 18)
            else:
                _bc = QColor(15, 23, 42, 28 if hot else 18)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_bc, 1.0))
            p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)
            p.setPen(Qt.PenStyle.NoPen)
            if hot:
                p.setBrush(Qt.BrushStyle.NoBrush)
                gcol = QColor(c["accent"])
                halo = QColor(gcol); halo.setAlpha(44)
                p.setPen(QPen(halo, 4.0))
                p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 12, 12)
                gcol.setAlpha(190)
                p.setPen(QPen(gcol, 1.4))
                p.drawRoundedRect(rect, 11, 11)
            if not _wall_online(d):
                p.setBrush(QColor(0, 0, 0, 46) if isDarkTheme()
                           else QColor(255, 255, 255, 70))
                p.drawRoundedRect(rect, 11, 11)
            dot = QColor(c["good"] if on else c["muted"])
            dot.setAlpha(235 if on else 110)
            p.setBrush(dot)
            p.drawEllipse(QPointF(rect.left() + 14, rect.top() + 16), 3.2, 3.2)
            name = str(d.get("name") or "设备")
            # 左边距 22 + 右侧开关 34 + 间距 8，给文字留出真实可用宽度
            avail = max(42.0, rect.width() - 64)
            f9 = _font(11.0 if not isDarkTheme() else 10.5,
                       QFont.Weight.DemiBold)
            fm9 = QFontMetrics(f9)
            max_lines = 2 if rect.height() >= 62 else 1
            lines, cur = [], ""
            for ch in name:
                if fm9.horizontalAdvance(cur + ch) <= avail:
                    cur += ch
                else:
                    lines.append(cur)
                    cur = ch
                if len(lines) >= max_lines:
                    break
            if cur and len(lines) < max_lines:
                lines.append(cur)
            if len(lines) >= max_lines and "".join(lines) != name:
                lines[-1] = fm9.elidedText(lines[-1], Qt.TextElideMode.ElideRight,
                                           int(avail))
            ty = rect.top() + 5
            for line in lines:
                draw_text(p, QRectF(rect.left() + 22, ty, avail, 16), line,
                          f9, QColor("#0B0F17") if not isDarkTheme() else QColor(c["text"]))
                ty += 15
            _is_power = str(d.get("control") or "none") == "power"
            _online = _wall_online(d)
            if not _online:
                _label = "离线"
            elif _is_power:
                _label = "开" if on else "关"
            else:
                _label = "查看"
            _pw = 26 if _is_power and _online else 30
            pill = QRectF(rect.right() - _pw - 8, rect.bottom() - 21, _pw, 15)
            p.setBrush(QColor(c["good"] if on else c["muted"]) if _is_power
                       else QColor(c["accent"]))
            p.drawRoundedRect(pill, 8, 8)
            draw_text(p, pill, _label, _font(9, QFont.Weight.Medium),
                      QColor("#FFFFFF"), Qt.AlignmentFlag.AlignCenter)
        if getattr(self, "_promo_footer", False) and self._footer_h > 0:
            # 宣传图同款：24H 与最近事件放在设备墙内部，而不是三张分离卡片。
            fy = r.height() - self._footer_h
            p.setPen(QPen(QColor(c["stroke"]), 1))
            p.drawLine(QPointF(24, fy), QPointF(r.width() - 24, fy))
            left_w = int(r.width() * 0.58)
            # 24H 柱状图
            draw_text(p, QRectF(24, fy + 10, 220, 18), "24H 设备活跃",
                      _font(11, QFont.Weight.DemiBold), QColor(c["text"]))
            draw_text(p, QRectF(24, fy + 27, 260, 13),
                      "本机操作记录 · 最近 24 小时",
                      _font(8), QColor(c["muted"]))
            now = time.time(); buckets = [0] * 24
            for e in self._events:
                try:
                    age = now - float(e.get("ts") or 0)
                    if 0 <= age < 86400:
                        buckets[23 - int(age // 3600)] += 1
                except Exception:
                    pass
            maxv = max(buckets) or 1
            bx0, bx1 = 24, left_w - 24
            base = r.height() - 38
            top = fy + 48
            bw = max(3, (bx1 - bx0 - 23 * 3) / 24)
            for i, v in enumerate(buckets):
                h = max(3, (base - top) * (v / maxv))
                x = bx0 + i * (bw + 3)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(c["accent"].red(), c["accent"].green(),
                                  c["accent"].blue(), 90 + (120 if v else 18)))
                p.drawRoundedRect(QRectF(x, base - h, bw, h), 2, 2)
            p.setPen(QPen(QColor(c["stroke"]), 1))
            p.drawLine(QPointF(bx0, base + 1), QPointF(bx1, base + 1))
            # 最近事件
            ex = left_w + 10
            draw_text(p, QRectF(ex, fy + 10, r.width() - ex - 24, 18), "最近事件",
                      _font(11, QFont.Weight.DemiBold), QColor(c["text"]))
            ey = fy + 34
            if not self._events:
                draw_text(p, QRectF(ex, ey, r.width() - ex - 24, 20),
                          "暂无本机记录", _font(9), QColor(c["muted"]))
            for e in self._events[:4]:
                try:
                    ts = time.strftime("%H:%M", time.localtime(float(e.get("ts") or 0)))
                except Exception:
                    ts = "--:--"
                title = str(e.get("title") or e.get("kind") or "事件")
                draw_text(p, QRectF(ex, ey, 42, 15), ts,
                          _font(8), QColor(c["muted"]))
                draw_text(p, QRectF(ex + 46, ey, r.width() - ex - 70, 15), title,
                          _font(8.5), QColor(c["text"]))
                ey += 25
            # 墙底真实计数
            _on_all = sum(1 for d in self._devs if _wall_online(d))
            _y = r.height() - 21
            _chips = [("● %d 在线" % _on_all, c["good"], 24),
                      ("全屋场景 %d" % self._scene_count, c["muted"],
                       r.width() - 112)]
            for _txt, _col, _x in _chips:
                _rr = QRectF(_x, _y, 104, 18)
                p.setBrush(QColor(_col.red(), _col.green(), _col.blue(), 16))
                p.setPen(QPen(QColor(_col.red(), _col.green(), _col.blue(), 55), 1))
                p.drawRoundedRect(_rr, 9, 9)
                draw_text(p, _rr, _txt, _font(8), QColor(_col),
                          Qt.AlignmentFlag.AlignCenter)
        elif r.height() > 230:
            _on_all = sum(1 for d in self._devs if _wall_online(d))
            _y = r.height() - 27
            _chips = [("● %d 在线" % _on_all, c["good"]),
                      ("+%d 未显示" % _hidden, c["accent"]),
                      ("%d 台可控" % len(self._devs), c["muted"])]
            _x = 24
            for _txt, _col in _chips:
                _w = 92 if "未显示" not in _txt else 104
                _rr = QRectF(_x, _y, _w, 20)
                p.setBrush(QColor(_col.red(), _col.green(), _col.blue(), 16))
                p.setPen(QPen(QColor(_col.red(), _col.green(), _col.blue(), 60), 1))
                p.drawRoundedRect(_rr, 10, 10)
                draw_text(p, _rr, _txt, _font(8.5, QFont.Weight.Medium),
                          QColor(_col), Qt.AlignmentFlag.AlignCenter)
                _x += _w + 7


# --------------------------------------------------------------------------- 页面

class TrendCard(GlassCard):
    """24 小时本机事件柱状图，数据来自 events.json，不是装饰曲线。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._events = []

    def set_events(self, events):
        _ev = [e for e in (events or []) if isinstance(e, dict)]
        _sig = tuple(repr(e) for e in _ev)
        if _sig == getattr(self, "_events_sig", None):
            return
        self._events_sig = _sig
        self._events = _ev
        self.update()

    def paint_content(self, p):
        c = palette()
        r = self.rect()
        draw_text(p, QRectF(22, 14, r.width() - 44, 20), "24H 设备活跃",
                  _font(12, QFont.Weight.DemiBold), QColor(c["text"]))
        draw_text(p, QRectF(22, 33, r.width() - 44, 14),
                  "本机操作记录 · 最近 24 小时",
                  _font(9), QColor(c["muted"]))
        now = time.time()
        buckets = [0] * 24
        for e in self._events:
            try:
                age = now - float(e.get("ts") or 0)
                if 0 <= age < 86400:
                    buckets[23 - int(age // 3600)] += 1
            except Exception:
                pass
        maxv = max(buckets) or 1
        left, right = 22, r.width() - 22
        base = r.height() - 28
        top = 58
        bw = max(3, (right - left - 23 * 3) / 24)
        for i, v in enumerate(buckets):
            h = (base - top) * (v / maxv) if maxv else 0
            x = left + i * (bw + 3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["accent"].red(), c["accent"].green(),
                              c["accent"].blue(), 80 + (120 if v else 18)))
            p.drawRoundedRect(QRectF(x, base - max(3, h), bw, max(3, h)), 2, 2)
        p.setPen(QPen(QColor(c["stroke"]), 1))
        p.drawLine(QPointF(left, base + 1), QPointF(right, base + 1))
        draw_text(p, QRectF(left, r.height() - 20, 160, 14),
                  "过去 24 小时", _font(8.5), QColor(c["muted"]))
        draw_text(p, QRectF(r.width() - 120, r.height() - 20, 98, 14),
                  "%d 条记录" % len(self._events),
                  _font(8.5), QColor(c["muted"]),
                  Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


class EventsCard(GlassCard):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._events = []

    def set_events(self, events):
        _ev = [e for e in (events or []) if isinstance(e, dict)]
        _sig = tuple(repr(e) for e in _ev)
        if _sig == getattr(self, "_events_sig", None):
            return
        self._events_sig = _sig
        self._events = _ev
        self.update()

    def paint_content(self, p):
        c = palette()
        r = self.rect()
        draw_text(p, QRectF(22, 14, r.width() - 44, 20), "最近事件",
                  _font(12, QFont.Weight.DemiBold), QColor(c["text"]))
        if not self._events:
            draw_text(p, QRectF(22, 54, r.width() - 44, 28),
                      "暂无本机记录", _font(10), QColor(c["muted"]))
            return
        y = 44
        for e in self._events[:4]:
            try:
                ts = time.strftime("%H:%M", time.localtime(float(e.get("ts") or 0)))
            except Exception:
                ts = "--:--"
            title = str(e.get("title") or e.get("kind") or "事件")
            detail = str(e.get("detail") or "")
            draw_text(p, QRectF(22, y, 46, 16), ts,
                      _font(9, QFont.Weight.Medium), QColor(c["muted"]))
            draw_text(p, QRectF(72, y, r.width() - 96, 16), title,
                      _font(9.5), QColor(c["text"]))
            if detail:
                draw_text(p, QRectF(72, y + 15, r.width() - 96, 14), detail,
                          _font(8.5), QColor(c["muted"]))
            y += 34


class DashboardEmpty(QWidget):
    """没有任何设备时的总览空状态：不显示假 0，只给下一步动作。"""
    syncRequested = Signal()
    deviceWidgetRequested = Signal()
    deviceCardRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._logo = QLabel(self)
        self._logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._logo.setFixedSize(96, 96)
        self._title = QLabel("还没有设备", self)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setStyleSheet("background:transparent;font-size:24px;font-weight:600;")
        self._sub = QLabel("在米家 App 添加设备后，点这里重新同步。", self)
        self._sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sub.setStyleSheet("background:transparent;font-size:12px;")
        self._btn = PushButton("重新同步", self)
        self._btn.setFixedHeight(36)
        self._btn.clicked.connect(self.syncRequested.emit)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 28, 28, 28)
        lay.setSpacing(10)
        lay.addStretch(1)
        lay.addWidget(self._logo, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(8)
        lay.addWidget(self._title)
        lay.addWidget(self._sub)
        lay.addSpacing(10)
        lay.addWidget(self._btn, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        self._apply_theme()

    def set_state(self, loading=False, error=""):
        if loading:
            self._title.setText("正在同步设备…")
            self._sub.setText("首次加载会比之后慢一点，请稍候")
            self._btn.hide()
        elif error:
            self._title.setText("加载失败")
            self._sub.setText(str(error)[:80])
            self._btn.setText("重试")
            self._btn.show()
        else:
            self._title.setText("还没有设备")
            self._sub.setText("在米家 App 添加设备后，点这里重新同步。")
            self._btn.setText("重新同步")
            self._btn.show()
        self._apply_theme()

    def _apply_theme(self):
        c = palette()
        try:
            import os
            _name = "logo_icon_white.png" if isDarkTheme() else "logo_icon.png"
            path = os.path.join(os.path.dirname(__file__), "assets", _name)
            pm = QPixmap(path)
            if not pm.isNull():
                self._logo.setPixmap(pm.scaled(88, 88, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
        except Exception:
            pass
        self._title.setStyleSheet(
            "background:transparent;font-size:24px;font-weight:600;color:%s;"
            % c["text"].name())
        self._sub.setStyleSheet(
            "background:transparent;font-size:12px;color:%s;"
            % c["sub"].name())
        self._btn.setStyleSheet(
            "QPushButton{background:%s;color:#FFFFFF;border:none;border-radius:18px;"
            "padding:0 22px;font-size:12px;}"
            "QPushButton:hover{background:%s;}"
            % (c["accent"].name(), c["accent2"].name()))

    def showEvent(self, e):
        super().showEvent(e)
        self._apply_theme()

    def paintEvent(self, e):
        c = palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(36, 36, -36, -36)
        p.setPen(QPen(c["stroke"], 1))
        p.setBrush(QColor(255, 255, 255, 36 if not isDarkTheme() else 16))
        p.drawRoundedRect(r, 28, 28)
        p.end()


class DashboardHint(QWidget):
    """有设备、但没有温湿度/功率可展示时的兜底说明，避免总览大片空白。"""
    openRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._title = QLabel("暂无可展示的全屋指标", self)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sub = QLabel("这些设备没有温湿度或功率传感器，去设备页看看。", self)
        self._sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._btn = PushButton("打开设备", self)
        self._btn.setFixedHeight(36)
        self._btn.clicked.connect(self.openRequested.emit)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 28, 28, 28)
        lay.setSpacing(10)
        lay.addStretch(1)
        lay.addWidget(self._title)
        lay.addWidget(self._sub)
        lay.addSpacing(10)
        lay.addWidget(self._btn, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        self._apply_theme()

    def set_text(self, title, sub="", button="打开设备"):
        self._title.setText(str(title))
        self._sub.setText(str(sub))
        self._btn.setText(str(button))

    def _apply_theme(self):
        c = palette()
        self._title.setStyleSheet(
            "background:transparent;font-size:20px;font-weight:600;color:%s;"
            % c["text"].name())
        self._sub.setStyleSheet(
            "background:transparent;font-size:12px;color:%s;"
            % c["sub"].name())
        self._btn.setStyleSheet(
            "QPushButton{background:%s;color:#FFFFFF;border:none;border-radius:18px;"
            "padding:0 22px;font-size:12px;}"
            "QPushButton:hover{background:%s;}"
            % (c["accent"].name(), c["accent2"].name()))

    def paintEvent(self, e):
        c = palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(0, 0, -1, -1)
        p.setPen(QPen(c["stroke"], 1))
        p.setBrush(QColor(255, 255, 255, 36 if not isDarkTheme() else 16))
        p.drawRoundedRect(r, 24, 24)
        p.end()


class DashboardPage(QWidget):
    _intro = 1.0

    deviceToggled = Signal(str, str, bool)
    deviceOpen = Signal(str, str)
    powerClicked = Signal()
    openPage = Signal(str)
    syncRequested = Signal()
    deviceWidgetRequested = Signal()
    deviceCardRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pageDashboard")
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._phase = 0.0
        self._t0 = time.time()
        try:
            import api as _A
            self._style = str(_A.load_cfg().get("dashboard_style") or "classic")
        except Exception:
            self._style = "classic"
        self._backdrop = None
        self._bd_key = None
        self._backdrop_dirty = True
        self._bd_timer = QTimer(self)
        self._bd_timer.setSingleShot(True)
        self._bd_timer.setInterval(120)
        self._bd_timer.timeout.connect(self._refresh_backdrop)
        self._entered = False
        self._intro = 1.0
        self._cards = []
        self._has_temp = False
        self._has_hum = False
        self._has_energy = False
        self._has_devices = False
        self._has_wall = False
        self._loading = True
        self._load_error_text = ""
        self._empty = DashboardEmpty(self)
        self._empty.syncRequested.connect(self.syncRequested.emit)
        self._empty.set_state(loading=True)
        self._empty.hide()
        self._hint = DashboardHint(self)
        self._hint.openRequested.connect(lambda: self.openPage.emit("devices"))
        self._hint.hide()
        self._obs_overlay = None
        self._obs_snapshot = {}

        self.temp = TempCard(self)
        self.hum = HumidityCard(self)
        self.energy = EnergyCard(self)
        self.energy.clicked.connect(self.powerClicked.emit)
        self.stat_dev = StatCard("设备总数", self)
        self.stat_on = StatCard("在线设备", self, accent=palette()["good"])
        self.stat_scene = StatCard("场景", self, accent=palette()["accent2"])
        self.stat_room = StatCard("房间", self)
        self.activity = ActivityCard(self)
        self.trend = TrendCard(self)
        self.events_card = EventsCard(self)
        self.wall = DeviceWallCard(self)
        self.wall.moreClicked.connect(lambda: self.openPage.emit("devices"))
        self.wall.deviceToggled.connect(self.deviceToggled.emit)
        self.wall.openRequested.connect(self.deviceOpen.emit)
        for _card, _target in ((self.temp, "sensors"), (self.hum, "sensors"),
                               (self.stat_dev, "devices"), (self.stat_on, "online"),
                               (self.stat_scene, "scenes"),
                               (self.stat_room, "rooms"), (self.activity, "online")):
            try:
                _card.clicked.connect(lambda t=_target: self.openPage.emit(t))
            except Exception:
                pass
        self._cards = [self.temp, self.hum, self.energy, self.stat_dev,
                       self.stat_on, self.stat_scene, self.stat_room,
                       self.activity, self.trend, self.events_card, self.wall]
        # 观测模式入口：总览右上角
        self._obs_overlay = None
        self._obs_snapshot = {}
        self._obs_btn = QPushButton("◉  观测模式", self)
        self._obs_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._obs_btn.setFixedHeight(32)
        self._style_obs_btn()
        self._obs_btn.setToolTip("全屏观测模式（Ctrl+Shift+O）")
        self._obs_btn.clicked.connect(self._toggle_obs)
        self._obs_btn.show()

        # 数据启动时是分批到的（设备数先到、属性表后到、联动组最后到）。
        # 每次 set_data 都立刻重排会让总览“先一小块、再突然变大”地抽搐；
        # 用一次 420ms 的合并布局，等这一轮数据到齐再落位。
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.setInterval(220)
        self._layout_timer.timeout.connect(self._layout_cards)
        self._timer = QTimer(self)
        self._timer.setInterval(3200)  # 氛围低频更新；1.6s 时主线程 idle 采样仍偏高
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_data(self, devices=0, online=0, temp=None, hum=None, watt=None,
                 energy=None, scenes=0, rooms=0, sensors=None, top=None,
                 controllable=None, scene_names=None, group_count=0,
                 all_devices=None, obs_extra=None):
        try:
            self._loading = False
            self._load_error_text = ""
            if temp is not None and abs(float(temp)) < 0.05:
                temp = None
            if hum is not None and abs(float(hum)) < 0.05:
                hum = None
            self._has_devices = int(devices or 0) > 0
            self._has_temp = any(x.get("temp") is not None for x in (sensors or []))
            self._has_hum = any(x.get("hum") is not None for x in (sensors or []))
            self._has_energy = (watt is not None) or bool(
                [x for x in (top or []) if x.get("watt") is not None])
            self.temp.set_value(temp, sensors)
            self.hum.set_value(hum, sensors)
            self.energy.set_value(watt, energy, top)
            self.stat_dev.set_value(devices)
            self.stat_on.set_value(online)
            self._scene_count = int(scenes or 0)
            self._room_count = int(rooms or 0)
            self.stat_scene.set_value(scenes)
            self.stat_room.set_value(rooms)
            self.activity.set_value(devices, online)
            if controllable is not None:
                self.wall.set_devices(controllable)
                self._has_wall = bool(controllable) and self._has_devices
            _nodes = []
            _node_src = list(all_devices if all_devices is not None
                             else (controllable or []))[:200]
            for _d in _node_src:
                if not isinstance(_d, dict):
                    continue
                _online_raw = _d.get("isOnline")
                if _online_raw is None:
                    _online_raw = _d.get("online")
                _nodes.append({
                    "did": str(_d.get("did") or ""),
                    "name": str(_d.get("name") or _d.get("model") or "设备")[:28],
                    "online": _S.as_bool(_online_raw),
                    "on": _S.as_bool(_d.get("on")),
                    "kind": str(_d.get("kind") or _d.get("type") or "device"),
                    "temp": _d.get("temp"), "hum": _d.get("hum"),
                    "watt": _d.get("watt"),
                    "battery": _d.get("battery"),
                    "brightness": _d.get("brightness"),
                    "position": _d.get("position"),
                })
            self._obs_snapshot = {
                "devices": int(devices or 0), "online": int(online or 0),
                "temp": temp, "hum": hum, "watt": watt, "energy": energy,
                "scenes": int(scenes or 0), "rooms": int(rooms or 0),
                "sensors": len(sensors or []), "nodes": _nodes,
                "scene_names": list(scene_names or []),
                "groups": int(group_count or 0),
                "has_power": watt is not None,
                "has_temp": temp is not None,
                "has_hum": hum is not None,
                "top": list(top or [])[:12],
            }
            # 观测终端的扩展遥测：类型分布、房间矩阵、告警、场景/联动/定时摘要。
            # 全部由真实设备/配置算出；缺失时保留空列表，由观测端显示“暂无”而不是编数。
            if isinstance(obs_extra, dict):
                for _k in ("type_stats", "room_stats", "alerts", "links"):
                    if isinstance(obs_extra.get(_k), list):
                        self._obs_snapshot[_k] = obs_extra[_k]
                for _k in ("schedule_count", "updated_at"):
                    if obs_extra.get(_k) is not None:
                        try:
                            self._obs_snapshot[_k] = int(obs_extra[_k])
                        except Exception:
                            pass
                if obs_extra.get("schedule_next") is not None:
                    self._obs_snapshot["schedule_next"] = str(
                        obs_extra.get("schedule_next") or "")
            try:
                _prov = getattr(self, "_obs_events_provider", None)
                if _prov is not None:
                    self._obs_snapshot["events"] = list(_prov())[-80:][::-1]
            except Exception:
                pass
            try:
                _ev = self._obs_snapshot.get("events") or []
                self.trend.set_events(_ev)
                self.events_card.set_events(_ev)
                self.wall.set_events(_ev)
            except Exception:
                pass
            if self._obs_overlay is not None:
                self._obs_overlay.set_data(self._obs_snapshot)
            self._layout_timer.start()
        except Exception:
            log.exception("仪表盘数据更新失败")

    def contextMenuEvent(self, e):
        # 空白处右键：添加小部件；点在卡片上（含卡片内子控件）不弹
        _w = self.childAt(e.pos())
        while _w is not None:
            if isinstance(_w, GlassCard):
                return
            _w = _w.parent()
        import app_menu
        menu = app_menu.menu(self)
        _pt = e.pos()
        menu.addAction("添加设备控制挂件", self.deviceWidgetRequested.emit)
        menu.addAction("添加设备悬浮卡", self.deviceCardRequested.emit)
        menu.addSeparator()
        for _label, _kind in (("猜拳 / 骰子（自动轮播）", "game"), ("语录 / 轮播", "quote"),
                              ("电子时钟", "digital"), ("设备概览", "status"), ("番茄钟", "pomodoro"),
                              ("计数器", "counter"), ("便签", "note")):
            menu.addAction("添加" + _label,
                           lambda _=False, k=_kind: self._add_float(k, _pt))
        menu.addSeparator()
        menu.addAction("清空所有小部件", self._clear_float)
        menu.exec(e.globalPos())

    def _add_float(self, variant, pos, _skip_ask=False):
        try:
            if variant == "game" and not _skip_ask:
                import api as _A
                if not str(_A.load_cfg().get("end_game_mode") or ""):
                    from grid_ui import EndGameModeDialog
                    dlg = EndGameModeDialog(self.window())
                    self._mode_dlg = dlg
                    def _done(_=0, d=dlg):
                        try:
                            if d.mode and getattr(d, "remember", False):
                                cfg = _A.load_cfg(); cfg["end_game_mode"] = d.mode
                                _A.save_cfg(cfg)
                        except Exception:
                            pass
                        self._add_float("game", pos, _skip_ask=True)
                    dlg.finished.connect(_done)
                    dlg.show(); dlg.raise_(); dlg.activateWindow()
                    return
            w = FloatingGame(variant, self, pos)
            w.show()
            x = max(10, min(pos.x() - 40, self.width() - 270))
            y = max(10, min(pos.y() - 30, self.height() - 114))
            w.move(x, y)
            self._floats = getattr(self, "_floats", []) + [w]
        except Exception:
            log.debug("添加小部件失败", exc_info=True)

    def _clear_float(self):
        for w in getattr(self, "_floats", []):
            try:
                w.deleteLater()
            except Exception:
                pass
        self._floats = []

    def showEvent(self, e):
        super().showEvent(e)
        self._entered = True
        try:
            if getattr(self, "_timer", None) is not None:
                self._timer.start()
        except Exception:
            pass
        QTimer.singleShot(80, self._play_entry)

    def hideEvent(self, e):
        # 隐藏的页不再每 1.6s 触发氛围动画检查；切回来由 showEvent 重新启动。
        try:
            if getattr(self, "_timer", None) is not None:
                self._timer.stop()
        except Exception:
            pass
        super().hideEvent(e)

    def _schedule_replay(self):
        if getattr(self, "_replay_timer", None) is None:
            self._replay_timer = QTimer(self)
            self._replay_timer.setSingleShot(True)
            self._replay_timer.timeout.connect(self._replay_all)
        self._replay_timer.start(300)

    def set_motion(self, on):
        self._motion = bool(on)
        try:
            if on:
                if self.isVisible():
                    self._timer.start()
            else:
                self._timer.stop()
        except Exception:
            pass
        try:
            for c in getattr(self, "_cards", []):
                if hasattr(c, "set_animated"):
                    c.set_animated(bool(on))
        except Exception:
            pass

    def _replay_all(self):
        try:
            self.temp.replay()
            for _c in (self.stat_dev, self.stat_on, self.stat_scene, self.stat_room):
                _c.replay()
        except Exception:
            log.debug("总览重播失败", exc_info=True)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._backdrop_dirty = True
        self._place_obs_btn()
        if not getattr(self, "_layout_timer", None) or not self._layout_timer.isActive():
            self._layout_cards()

    def _style_obs_btn(self):
        if isDarkTheme():
            bg, fg, bd = "rgba(24,38,58,200)", "#9FC4E6", "rgba(90,150,200,90)"
            hov, hbd, hfg = "rgba(36,62,92,240)", "rgba(120,200,245,190)", "#E6F7FF"
        else:
            bg, fg, bd = "rgba(232,241,251,235)", "#2F4A63", "rgba(70,120,170,130)"
            hov, hbd, hfg = "rgba(214,232,250,250)", "rgba(40,105,175,210)", "#12212F"
        self._obs_btn.setStyleSheet(
            "QPushButton{background:%s;color:%s;border:1px solid %s;"
            "border-radius:16px;padding:0 15px;font-size:12px;font-weight:500;}"
            "QPushButton:hover{background:%s;border-color:%s;color:%s;}"
            % (bg, fg, bd, hov, hbd, hfg))

    def _place_obs_btn(self):
        try:
            if self._obs_btn is None:
                return
            self._obs_btn.adjustSize()
            self._obs_btn.move(max(12, self.width() - self._obs_btn.width() - 28), 8)
            self._obs_btn.raise_()
        except Exception:
            pass

    def _toggle_obs(self):
        try:
            _g = getattr(self, "_obs_lock_guard", None)
            if _g is not None and not _g():
                return
            if self._obs_overlay is not None and self._obs_overlay.isVisible():
                self._obs_overlay._close()
                return
            if self._obs_overlay is None:
                self._obs_overlay = ObservationOverlay()
                self._obs_overlay.closed.connect(self._close_obs)
                self._obs_overlay.closing.connect(self._show_obs_main)
            # 观测是全屏独立窗口；隐藏主窗，避免背后的光球/卡片继续 30fps 重绘抢渲染
            self._obs_main = self.window()
            try:
                self._obs_main_was_visible = bool(self._obs_main.isVisible())
                self._obs_main.hide()
            except Exception:
                self._obs_main = None
            try:
                _prov = getattr(self, "_obs_events_provider", None)
                if _prov is not None:
                    self._obs_snapshot["events"] = list(_prov())[-11:][::-1]
            except Exception:
                pass
            self._obs_overlay.launch(self._obs_snapshot)
            self._obs_btn.hide()
        except Exception:
            log.exception("进入观测模式失败")
            # 进观测失败时主窗已经隐藏，必须恢复，不能留下一个“消失的软件”
            try:
                if getattr(self, "_obs_main", None) is not None:
                    self._obs_main.show()
                    self._obs_main.raise_()
            except Exception:
                pass
            try:
                if self._obs_overlay is not None:
                    self._obs_overlay.hide()
            except Exception:
                pass
            if self._obs_btn is not None:
                self._obs_btn.show()

    def _show_obs_main(self):
        """淡出开始就把主窗放回观测窗口后面，避免淡出时露出桌面。"""
        try:
            main = getattr(self, "_obs_main", None)
            if main is not None and not main.isVisible():
                main.show()
        except Exception:
            pass

    def _close_obs(self):
        try:
            main = getattr(self, "_obs_main", None)
            if main is not None:
                main.show()
                main.raise_()
                # 从托盘打开观测时，关闭观测不要把主窗强行拉到前台
                if getattr(self, "_obs_main_was_visible", True):
                    main.activateWindow()
                self._obs_main = None
            if self._obs_btn is not None:
                self._obs_btn.show()
                self._obs_btn.raise_()
            self._place_obs_btn()
        except Exception:
            pass
        self._backdrop_dirty = True

    def set_loading(self, on=True):
        self._loading = bool(on)
        if self._loading:
            self._load_error_text = ""
        self._layout_cards()

    def set_error(self, text):
        self._loading = False
        self._load_error_text = str(text or "请检查网络后重试")
        self._layout_cards()

    def _layout_cards(self):
        w, h = self.width(), self.height()
        if w < 220 or h < 220:
            return
        cards = [self.temp, self.hum, self.energy, self.stat_dev,
                 self.stat_on, self.stat_scene, self.stat_room,
                 self.activity, self.wall]
        if not self._has_devices:
            for c in cards:
                c.hide()
            self._empty.set_state(loading=self._loading,
                                  error=self._load_error_text)
            self._empty.setGeometry(0, 0, w, h)
            self._empty.show(); self._empty.raise_()
            self._hint.hide()
            self._obs_btn.hide()
            self.trend.hide(); self.events_card.hide()
            return
        self._empty.hide()
        # 非宣传图布局时，底部趋势/事件卡不参与旧布局，避免浮在左上角。
        self.trend.hide(); self.events_card.hide()
        _promo = str(getattr(self, "_style", "classic")) == "promo"
        try:
            self.wall._max_tiles = 999 if _promo else 999
            self.wall._promo_cols = _promo
            self.wall._promo_footer = _promo
        except Exception:
            pass
        if _promo:
            self._layout_promo(w, h)
            return
        if self._obs_overlay is None or not self._obs_overlay.isVisible():
            self._obs_btn.show()
            self._place_obs_btn()
        _compact = (h < 540 or w < 900)
        m, gap = (20, 12) if _compact else (28, 16)
        top_m = 44 if _compact else 52  # 顶部留出按钮/标题条空间，避免按钮压住卡片边缘
        top_cards = []
        if self._has_temp: top_cards.append(self.temp)
        if self._has_hum: top_cards.append(self.hum)
        if self._has_energy: top_cards.append(self.energy)
        hero_h = 0
        if top_cards:
            hero_h = 300 if (self._has_temp and self._has_hum) else 220
            hero_h = min(hero_h, max(140 if _compact else 170,
                                     int(h * (0.32 if _compact else 0.34))))
        # 顶部：温度/湿度双栏，缺谁谁让位；功率卡在右侧或独占
        if self._has_temp and self._has_hum:
            left_w = max(300, int((w - m * 2 - gap) * 0.55))
            self.temp.setGeometry(m, top_m, left_w, hero_h)
            right_x = m + left_w + gap
            right_w = w - right_x - m
            if self._has_energy:
                hum_h = int(hero_h * 0.42)
                self.hum.setGeometry(right_x, top_m, right_w, hum_h)
                self.energy.setGeometry(right_x, top_m + hum_h + gap,
                                        right_w, hero_h - hum_h - gap)
            else:
                self.hum.setGeometry(right_x, m, right_w, hero_h)
                self.energy.hide()
            self.temp.show(); self.hum.show()
            if self._has_energy: self.energy.show()
            else: self.energy.hide()
        elif self._has_temp:
            left_w = max(320, int((w - m * 2 - gap) * 0.58))
            self.temp.setGeometry(m, top_m, left_w, hero_h)
            self.temp.show()
            if self._has_energy:
                self.energy.setGeometry(m + left_w + gap, top_m,
                                        w - m - (m + left_w + gap), hero_h)
                self.energy.show()
            else:
                self.energy.hide()
            self.hum.hide()
        elif self._has_hum:
            left_w = max(320, int((w - m * 2 - gap) * 0.58))
            self.hum.setGeometry(m, top_m, left_w, hero_h)
            self.hum.show()
            if self._has_energy:
                self.energy.setGeometry(m + left_w + gap, top_m,
                                        w - m - (m + left_w + gap), hero_h)
                self.energy.show()
            else:
                self.energy.hide()
            self.temp.hide()
        elif self._has_energy:
            self.energy.setGeometry(m, top_m, w - m * 2, 150)
            self.energy.show(); self.temp.hide(); self.hum.hide()
            hero_h = 150
        else:
            self.temp.hide(); self.hum.hide(); self.energy.hide()
        kpi_y = top_m + (hero_h + gap if hero_h else 0)
        kpi_h = 88 if _compact else 104
        stat_gap = 10 if _compact else 12
        kpis = [self.stat_dev, self.stat_on]
        if int(getattr(self, "_scene_count", 0) or 0) > 0:
            kpis.append(self.stat_scene)
        if int(getattr(self, "_room_count", 0) or 0) > 0:
            kpis.append(self.stat_room)
        for c in (self.stat_dev, self.stat_on, self.stat_scene, self.stat_room):
            if c not in kpis:
                c.hide()
        n = len(kpis)
        if n:
            total_w = w - m * 2 - stat_gap * n
            each = max(110, int(total_w / (n + 1)))
            x = m
            for c in kpis:
                c.setGeometry(x, kpi_y, each, kpi_h)
                c.show()
                x += each + stat_gap
            self.activity.setGeometry(x, kpi_y, max(150, w - m - x), kpi_h)
            self.activity.show()
        else:
            self.activity.hide()
        if self._has_wall:
            wall_y = kpi_y + kpi_h + gap
            _wall_h = max(120 if _compact else 150, h - wall_y - m)
            try:
                _n = len(getattr(self.wall, "_devs", []) or [])
                _avail_w = max(1, w - m * 2 - 48)
                _cols = max(1, int(_avail_w // 176))
                _rows = max(1, (_n + _cols - 1) // _cols)
                _need = 44 + 12 + _rows * 64 + max(0, _rows - 1) * 8 + 12
                _wall_h = min(_wall_h, max(120 if _compact else 150, _need))
            except Exception:
                pass
            self.wall.setGeometry(m, wall_y, w - m * 2, _wall_h)
            self.wall.show()
            self._hint.hide()
        else:
            self.wall.hide()
            if not top_cards:
                hint_y = kpi_y + kpi_h + gap
                self._hint.setGeometry(m, hint_y, w - m * 2,
                                       max(180, h - hint_y - m))
                self._hint.show(); self._hint.raise_()
            else:
                self._hint.hide()
        self._sync_backdrops()

    def set_style(self, style):
        """切换总览布局：promo=三卡+4列墙+24h，classic=旧统计行。"""
        self._style = "promo" if str(style) == "promo" else "classic"
        self._layout_cards()

    def _layout_promo(self, w, h):
        """宣传图同款：扁三卡 + 一整张设备墙（下部内嵌 24H/事件）。"""
        _compact = (w < 1000 or h < 620)
        m, gap = (14, 8) if _compact else (24, 12)
        top_m = 56 if _compact else 48
        top_h = (min(96, max(78, int(h * 0.17))) if _compact
                 else min(140, max(120, int(h * 0.17))))
        top = []
        if self._has_temp: top.append(self.temp)
        if self._has_hum: top.append(self.hum)
        if self._has_energy: top.append(self.energy)
        for c in (self.temp, self.hum, self.energy):
            if c not in top:
                c.hide()
        if top:
            each = int((w - m * 2 - gap * (len(top) - 1)) / len(top))
            x = m
            for c in top:
                c.setGeometry(x, top_m, each, top_h)
                c.show()
                x += each + gap
        for c in (self.stat_dev, self.stat_on, self.stat_scene, self.stat_room,
                  self.activity):
            c.hide()
        self.trend.hide(); self.events_card.hide()
        wall_y = top_m + (top_h + gap if top else 0)
        wall_h = max(180, h - wall_y - m)
        if self._has_wall:
            self.wall.setGeometry(m, wall_y, w - m * 2, wall_h)
            self.wall._promo_footer = True
            self.wall.set_scene_count(getattr(self, "_scene_count", 0))
            self.wall.show()
        else:
            self.wall.hide()
            self._hint.set_text(
                "当前账号没有可控设备",
                "传感器、路由器等只读设备不会出现在设备墙；去设备页查看全部设备。",
                "打开设备")
            self._hint.setGeometry(m, wall_y, w - m * 2, wall_h)
            self._hint.show(); self._hint.raise_()
        if self._has_wall:
            self._hint.hide()
        if self._obs_overlay is None or not self._obs_overlay.isVisible():
            try:
                self._obs_btn.show(); self._place_obs_btn()
            except Exception:
                pass
        self._sync_backdrops()

    def _sync_backdrops(self):
        """布局变化后把卡片背景切片重新对齐，避免数据增减时背景错位。"""
        if getattr(self, "_backdrop", None) is None:
            return
        for card in getattr(self, "_cards", []):
            try:
                pos = card.mapTo(self, card.rect().topLeft())
                if tuple((pos.x(), pos.y())) != tuple(getattr(card, "_bpos", ()) or ()):
                    card.set_backdrop(self._backdrop, (pos.x(), pos.y()))
            except Exception:
                pass

    def _play_entry(self):
        # 总览首屏数据是分批到的；卡片入场缩放会和布局落位叠在一起，
        # 看起来像“先一小块再突然变大”。这里只做稳定显示，不再缩放入场。
        self._entry_played = True
        for card in getattr(self, "_cards", []):
            try:
                card.set_reveal(1.0)
            except Exception:
                pass
        return
        for i, card in enumerate(self._cards):
            if not card.isVisible():
                continue
            card.set_reveal(0.0)
            a = QPropertyAnimation(card, b"revealValue", card)
            a.setDuration(760)
            a.setStartValue(0.0)
            a.setEndValue(1.0)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            QTimer.singleShot(i * 55, a.start)
            card._entry_anim = a

    def _tick(self):
        if not self.isVisible():
            return
        if not getattr(self, "_motion", True):
            if getattr(self, "_backdrop_dirty", False):
                self._backdrop_dirty = False
                self._bd_timer.start()
            return
        # 窗口不在前台时暂停氛围动画，避免后台白耗 CPU
        try:
            w = self.window()
            if w is not None and not w.isActiveWindow():
                return
        except Exception:
            pass
        self._phase = time.time() - self._t0
        for card in (self.temp, self.hum, self.energy, self.activity):
            try:
                if card.isVisible():
                    card.tick(self._phase)
            except Exception:
                pass
        if self._backdrop_dirty:
            self._backdrop_dirty = False
            # 拖动窗口时 resize 很密集：去抖 120ms，别每帧做一次整页模糊
            self._bd_timer.start()

    def set_dots(self, on):
        self._dots_on = bool(on)
        self.update()

    def paintEvent(self, e):
        if getattr(self, "_theme_key", None) != isDarkTheme():
            self._theme_key = isDarkTheme()
            self._backdrop_dirty = True
            self._style_obs_btn()
        c = palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w * 0.7, h)
        g.setColorAt(0, c["bg1"]); g.setColorAt(0.55, c["bg2"]); g.setColorAt(1, c["bg3"])
        p.fillRect(self.rect(), g)
        if isDarkTheme():
            # 极淡的工程网格：只在背景层画，不参与动画。
            gp = QPen(QColor(255, 255, 255, 7), 1)
            p.setPen(gp)
            for xx in range(0, w, 54):
                p.drawLine(xx, 0, xx, h)
            for yy in range(0, h, 54):
                p.drawLine(0, yy, w, yy)
            p.setPen(Qt.PenStyle.NoPen)
        self._paint_aurora(p, c, w, h)
        if getattr(self, "_has_devices", False):
            # 页面标题/状态条：宣传图里有，实机也必须是真的。
            _m = 20 if (w < 900 or h < 540) else 28
            _accent = QColor(c["accent"]); _accent.setAlpha(220)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(_accent)
            p.drawRoundedRect(QRectF(_m, 17, 3, 17), 1.5, 1.5)
            draw_text(p, QRectF(_m + 10, 10, 300, 24), "全屋总览",
                      _font(16, QFont.Weight.DemiBold), QColor(c["text"]))
            _dev = int(getattr(self, "_obs_snapshot", {}).get("devices", 0) or 0)
            _on = int(getattr(self, "_obs_snapshot", {}).get("online", 0) or 0)
            draw_text(p, QRectF(_m + 10, 33, 420, 14),
                      "%d 台设备  ·  %d 在线  ·  本地同步" % (_dev, _on),
                      _font(9.5, QFont.Weight.Medium), QColor(c["muted"]))
        if getattr(self, "_dots_on", False):
            dot = QColor("#1D4ED8" if not isDarkTheme() else "#93C5FD")
            dot.setAlpha(30 if not isDarkTheme() else 38)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(dot)
            for yy in range(24, h, 36):
                for xx in range(24, w, 36):
                    p.drawEllipse(QPointF(xx, yy), 2.2, 2.2)
        if self._intro < 1.0:
            sx = w * (-0.35 + 1.7 * self._intro)
            band = QLinearGradient(sx - w * 0.22, 0, sx + w * 0.22, 0)
            c0 = QColor(255, 255, 255, 0)
            c1 = QColor(255, 255, 255, 90 if not isDarkTheme() else 55)
            band.setColorAt(0.0, c0); band.setColorAt(0.5, c1); band.setColorAt(1.0, c0)
            p.fillRect(self.rect(), band)
        rg = QRadialGradient(QPointF(w * 0.5, h * 0.42), max(w, h) * 0.75)
        rg.setColorAt(0, QColor(0, 0, 0, 0))
        rg.setColorAt(1, QColor(0, 0, 0, 36 if isDarkTheme() else 12))
        p.fillRect(self.rect(), rg)
        p.end()

    def _paint_aurora(self, p, c, w, h):
        """深色模式用静态、低饱和的一层冷光；不再每 700ms 漂移闪烁。

        浅色模式也收紧光球尺寸。背景只在窗口大小/主题变化时重算。
        """
        dark = isDarkTheme()
        phase = 0.0 if dark else self._phase
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        items = ((c["aurora1"], 0.36, 0.30, 0.10),
                 (c["aurora3"], 0.47, 0.78, 0.08))
        if not dark:
            items = ((c["aurora1"], 0.36, 0.30, 0.10),
                     (c["aurora2"], 0.22, 0.55, 0.13),
                     (c["aurora3"], 0.47, 0.78, 0.08))
        for i, (col, speed, ybase, amp) in enumerate(items):
            y = h * (ybase + amp * math.sin(phase * speed + i))
            band = QLinearGradient(0, y - h * 0.24, w, y + h * 0.24)
            c0 = QColor(col); c0.setAlpha(9 if dark else 16)
            c1 = QColor(col); c1.setAlpha(0)
            band.setColorAt(0.0, c1)
            band.setColorAt(0.5, c0)
            band.setColorAt(1.0, c1)
            p.setBrush(band)
            p.drawRect(QRectF(0, y - h * 0.24, w, h * 0.48))
        orbs = ((c["aurora1"], 0.30, 0.35),) if dark else (
            (c["aurora1"], 0.30, 0.35), (c["aurora2"], 0.52, 0.55),
            (c["aurora3"], 0.72, 0.70))
        for i, (col, xbase, ybase) in enumerate(orbs):
            cx = w * (xbase + (0.0 if dark else 0.18 * math.sin(phase * 0.11 + i * 2.1)))
            cy = h * (ybase + (0.0 if dark else 0.14 * math.cos(phase * 0.09 + i * 1.7)))
            rad = max(w, h) * ((0.15 + 0.01 * math.sin(phase * 0.13 + i)) if dark else 0.22)
            gg = QRadialGradient(QPointF(cx, cy), rad)
            c0 = QColor(col); c0.setAlpha(10 if dark else 15)
            c1 = QColor(col); c1.setAlpha(0)
            gg.setColorAt(0.0, c0)
            gg.setColorAt(1.0, c1)
            p.setBrush(gg)
            p.drawEllipse(QPointF(cx, cy), rad, rad)
        p.restore()

    def _refresh_backdrop(self):
        try:
            self._bd_timer.stop()
        except Exception:
            pass
        try:
            w, h = self.width(), self.height()
            if w < 10 or h < 10:
                return
            key = (w, h, isDarkTheme())
            if self._bd_key == key and self._backdrop is not None:
                return
            self._bd_key = key
            img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            c = palette()
            g = QLinearGradient(0, 0, w * 0.7, h)
            g.setColorAt(0, c["bg1"]); g.setColorAt(0.55, c["bg2"]); g.setColorAt(1, c["bg3"])
            p.fillRect(img.rect(), g)
            self._paint_aurora(p, c, w, h)
            p.end()
            small = img.scaled(max(1, w // 12), max(1, h // 12),
                               Qt.AspectRatioMode.IgnoreAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            blurred = small.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            pix = QPixmap.fromImage(blurred)
            self._backdrop = pix
            for card in self._cards:
                pos = card.mapTo(self, card.rect().topLeft())
                card.set_backdrop(pix, (pos.x(), pos.y()))
        except Exception:
            log.exception("玻璃底图生成失败")
