# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 设备卡片渲染层

设计原则（全部来自需求）：
1. 完全按 Spec 能力渲染，不按设备名/型号写死逻辑。
2. 图标永远有底板：识别不出就画浅灰圆圈 + QUESTION，绝不留白。
3. 开关/滑块的鼠标事件必须在本控件内 accept()，绝不冒泡到卡片（防误触弹窗/拖拽）。
4. 滑块拖动期间把设备标为 "占用"，后台刷新跳过它（防鬼畜归位）。
5. 门锁/摄像头/传感器一律不给开关，只读展示 + 标签。
"""
from __future__ import annotations

import logging
import time

from PySide6.QtCore import (Property, QEasingCurve, QPoint, QPointF,
                            QPropertyAnimation, QRectF, Qt, Signal)
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QHBoxLayout, QLabel,
                               QSizePolicy, QSlider, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, Slider,
                            SwitchButton, isDarkTheme)

import device_spec as S

log = logging.getLogger("card")

CARD_W, CARD_H = 240, 104
RADIUS = 14


_THEME_CACHE = {}


def _theme():
    dark = isDarkTheme()
    cached = _THEME_CACHE.get(dark)
    if cached is not None:
        return cached
    d = {
        "card": "#26282C" if dark else "#FFFFFF",
        "hover": "#2E3136" if dark else "#FAFBFC",
        "text": "#E5E7EB" if dark else "#111827",
        "sub": "#9CA3AF" if dark else "#6B7280",
        "border": "#34373C" if dark else "#EEF0F3",
        "tile": "#2F3238" if dark else "#F1F4F9",
        "accent": "#4C8DFF" if dark else "#2563EB",
        "danger": "#F87171" if dark else "#DC2626",
        "ok": "#34D399" if dark else "#16A34A",
    }
    _THEME_CACHE[dark] = d
    return d


_BADGE_CACHE = {}


def _draw_custom_icon(pp, rect, kind, color=None):
    """自有矢量图标：温度计 / 体重秤 / 水滴（FluentIcon 里没有贴切的）"""
    from PySide6.QtGui import QColor, QPainterPath, QPen
    from PySide6.QtCore import QRectF, QPointF
    if color is None:
        try:
            color = "#D7DBE2" if isDarkTheme() else "#3F4A5A"
        except Exception:
            color = "#3F4A5A"
    pp.save()
    pp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pp.setPen(pen)
    pp.setBrush(Qt.BrushStyle.NoBrush)
    r = QRectF(rect)
    if kind == "THERMO":
        tube = QRectF(r.center().x() - 3.2, r.top() + 1.5, 6.4, r.height() * 0.62)
        pp.drawRoundedRect(tube, 3.2, 3.2)
        pp.setBrush(QColor(color))
        pp.drawEllipse(QPointF(r.center().x(), r.bottom() - 5.5), 5.2, 5.2)
        pp.setBrush(Qt.BrushStyle.NoBrush)
        pp.drawLine(QPointF(r.center().x(), r.top() + 5),
                    QPointF(r.center().x(), r.bottom() - 10))
    elif kind == "SCALE":
        body = QRectF(r.left() + 1, r.top() + 3, r.width() - 2, r.height() - 6)
        pp.drawRoundedRect(body, 4, 4)
        pp.drawRoundedRect(QRectF(body.left() + 4, body.top() + 4, body.width() - 8, 6), 2, 2)
        pp.drawLine(QPointF(body.center().x(), body.top() + 15),
                    QPointF(body.center().x(), body.bottom() - 3))
    elif kind == "LIGHT":
        pp.drawEllipse(QPointF(r.center().x(), r.top() + r.height() * 0.40),
                       r.width() * 0.24, r.width() * 0.24)
        pp.drawLine(QPointF(r.center().x() - 4, r.top() + r.height() * 0.72),
                    QPointF(r.center().x() + 4, r.top() + r.height() * 0.72))
        pp.drawLine(QPointF(r.center().x() - 2.5, r.top() + r.height() * 0.82),
                    QPointF(r.center().x() + 2.5, r.top() + r.height() * 0.82))
    elif kind == "PLUG":
        body = QRectF(r.left() + 3, r.top() + 8, r.width() - 6, r.height() - 11)
        pp.drawRoundedRect(body, 4, 4)
        pp.drawLine(QPointF(r.center().x() - 4, r.top() + 4),
                    QPointF(r.center().x() - 4, r.top() + 8))
        pp.drawLine(QPointF(r.center().x() + 4, r.top() + 4),
                    QPointF(r.center().x() + 4, r.top() + 8))
    elif kind == "SWITCH":
        pill = QRectF(r.left() + 2, r.center().y() - 7, r.width() - 4, 14)
        pp.drawRoundedRect(pill, 7, 7)
        pp.setBrush(QColor(color))
        pp.drawEllipse(QPointF(pill.right() - 7, pill.center().y()), 4.2, 4.2)
        pp.setBrush(Qt.BrushStyle.NoBrush)
    elif kind == "AC":
        # 和设备卡共用同一套空调图标，避免类型页出现雪花状乱线
        try:
            import device_icons as _DI
            _DI.paint(pp, "AC", r, QColor(color))
        except Exception:
            pass
    elif kind == "CURTAIN":
        pp.drawLine(QPointF(r.left() + 3, r.top() + 4),
                    QPointF(r.right() - 3, r.top() + 4))
        left = QRectF(r.left() + 5, r.top() + 7, r.width() / 2 - 7, r.height() - 10)
        right = QRectF(r.center().x() + 2, r.top() + 7, r.width() / 2 - 7, r.height() - 10)
        pp.drawRoundedRect(left, 3, 3)
        pp.drawRoundedRect(right, 3, 3)
    elif kind in ("WATER", "HUMID"):
        path = QPainterPath()
        cx = r.center().x(); top = r.top() + 1.5
        path.moveTo(cx, top)
        path.cubicTo(r.right() - 2, top + r.height() * 0.42,
                     r.right() - 3, r.bottom() - 1,
                     cx, r.bottom() - 1)
        path.cubicTo(r.left() + 3, r.bottom() - 1,
                     r.left() + 2, top + r.height() * 0.42, cx, top)
        pp.drawPath(path)
    pp.restore()


_FLUENT_TO_KIND = {
    "CAMERA": "CAMERA", "SPEAKERS": "SPEAKER", "WIFI": "ROUTER",
    "VIDEO": "TV", "ROBOT": "VACUUM", "BROOM": "VACUUM",
    "SPEED_HIGH": "FAN", "HEART": "SENSOR", "LEAF": "SENSOR",
    "ALIGNMENT": "CURTAIN", "FRIGID": "THERMO", "CERTIFICATE": "GENERIC",
    "RINGER": "GENERIC", "QUESTION": "GENERIC",
}


class IconBadge(QWidget):
    """图标底板：永远画一个圆（浅灰兜底），图标识别不出来也绝不留白"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(34, 34)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._icon_name = "QUESTION"
        self._tint = "#EEF2F7"
        self._offline = False

    def set_icon(self, icon_name: str, tint: str = None):
        self._icon_name = icon_name or "QUESTION"
        c = _theme()
        self._tint = tint or c["tile"]
        self._cache_key = None
        self.update()

    def set_offline(self, off):
        if bool(off) != self._offline:
            self._offline = bool(off)
            self._cache_key = None
            self.update()

    def _render_badge(self):
        """把「圆 + 图标」预渲染成 pixmap，只做一次（每帧只 drawPixmap）"""
        from PySide6.QtGui import QPixmap
        from PySide6.QtCore import QRect
        w, h = self.width(), self.height()
        # 按屏幕缩放比渲染，避免高分屏上图标发糊
        try:
            dpr = float(self.devicePixelRatioF())
        except Exception:
            dpr = 1.0
        dpr = dpr if dpr > 0 else 1.0
        pm = QPixmap(int(w * dpr), int(h * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        pp = QPainter(pm)
        pp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        import device_icons as DI
        kind = (str(self._icon_name)[2:] if str(self._icon_name).startswith("X:")
                else _FLUENT_TO_KIND.get(str(self._icon_name), "GENERIC"))
        dark = isDarkTheme()
        pp.setPen(Qt.PenStyle.NoPen)
        if self._offline:
            pp.setBrush(QColor("#ECEEF2") if not dark else QColor("#242830"))
        else:
            pp.setBrush(DI.tint_for(kind, dark))
        pp.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 12, 12)
        try:
            DI.paint(pp, kind, QRectF(w / 2 - 11, h / 2 - 11, 22, 22),
                     QColor("#9AA3B2") if self._offline else DI.icon_color(kind, dark))
        except Exception:
            pp.setPen(QPen(QColor("#9CA3AF"), 2))
            pp.drawText(QRect(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, "?")
        pp.end()
        return pm

    def paintEvent(self, e):
        from PySide6.QtCore import QRect
        try:
            _dpr = round(float(self.devicePixelRatioF()), 2)
        except Exception:
            _dpr = 1.0
        key = (self._icon_name, self._tint, self._offline,
               self.width(), self.height(), _dpr)
        pm = _BADGE_CACHE.get(key)
        if pm is None:
            pm = self._render_badge()
            if len(_BADGE_CACHE) > 200:
                _BADGE_CACHE.clear()
            _BADGE_CACHE[key] = pm
        QPainter(self).drawPixmap(0, 0, pm)

    def _paint_direct(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, self.width(), self.height())
        # 1) 底板圆（无论有没有图标都必须有）
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self._tint))
        p.drawEllipse(rect.adjusted(1, 1, -1, -1))
        # 2) 图标：取不到就画一个问号，绝不留白
        try:
            from PySide6.QtCore import QRect
            icon = getattr(FluentIcon, self._icon_name, FluentIcon.QUESTION)
            qicon = icon.icon()
            r = QRect((self.width() - 20) // 2, (self.height() - 20) // 2, 20, 20)
            qicon.paint(p, r)      # 直接绘制，避免 pixmap 为空导致整卡问号
        except Exception:
            p.setPen(QPen(QColor("#9CA3AF"), 2))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "?")


class SafeSwitch(QAbstractButton):
    """轻量自绘开关：点击立即切换，120ms 圆点滑动，不再套 qfluent 重动画。"""

    checkedChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(52, 28)
        self._pos = 1.0 if self.isChecked() else 0.0
        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(120)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._on_toggled)

    def _get_pos(self):
        return float(self._pos)

    def _set_pos(self, v):
        self._pos = max(0.0, min(1.0, float(v)))
        self.update()

    knobPos = Property(float, _get_pos, _set_pos)

    def _slide_to(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _on_toggled(self, on):
        self._slide_to(bool(on))
        self.checkedChanged.emit(bool(on))

    def setChecked(self, checked):
        checked = bool(checked)
        changed = self.isChecked() != checked
        super().setChecked(checked)
        # 即使调用方 blockSignals，也要把圆点放到正确侧。
        self._slide_to(checked)
        if changed and self.signalsBlocked():
            pass

    def setOnText(self, *_a):
        pass

    def setOffText(self, *_a):
        pass

    def paintEvent(self, e):
        c = _theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        on = self.isChecked()
        enabled = self.isEnabled()
        if not enabled:
            bg = QColor(255, 255, 255, 18) if isDarkTheme() else QColor(15, 23, 42, 14)
        elif on:
            bg = QColor(c["accent"])
        else:
            bg = QColor(255, 255, 255, 28) if isDarkTheme() else QColor(15, 23, 42, 24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(1, 4, w - 2, h - 8), (h - 8) / 2, (h - 8) / 2)
        d = h - 8
        x = 4 + self._pos * (w - d - 8)
        p.setBrush(QColor("#FFFFFF") if enabled else QColor(180, 188, 200))
        p.drawEllipse(QRectF(x, 4, d, d))
        p.end()



def _page_fast_scroll(widget):
    p = widget.parent()
    while p is not None:
        if getattr(p, "_fast_scroll", False):
            return True
        p = p.parent()
    return False


class _FlatSlider(QSlider):
    """自绘滑块：满值时蓝色铺到最右，不再留灰尾"""
    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(orientation, parent)
        self.setFixedHeight(20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._drag = False

    def _val_at(self, x):
        w = max(1, self.width() - 16)
        r = min(1.0, max(0.0, (x - 8) / w))
        if self.maximum() <= self.minimum():
            return self.minimum()
        return int(round(self.minimum() + r * (self.maximum() - self.minimum())))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = True
            self.sliderPressed.emit()
            self.setValue(self._val_at(int(e.position().x())))
            self.sliderMoved.emit(self.value())
            e.accept(); return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag and (e.buttons() & Qt.MouseButton.LeftButton):
            self.setValue(self._val_at(int(e.position().x())))
            self.sliderMoved.emit(self.value())
            e.accept(); return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = False
            self.sliderReleased.emit()
            e.accept(); return
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        c = _theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        y = self.height() / 2 - 2
        x0, x1 = 8, max(9, self.width() - 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#3A3F47" if isDarkTheme() else "#E5E7EB"))
        p.drawRoundedRect(QRectF(x0, y, x1 - x0, 4), 2, 2)
        r = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        hx = x0 + r * (x1 - x0)
        p.setBrush(QColor("#60A5FA" if isDarkTheme() else "#1D4ED8"))
        p.drawRoundedRect(QRectF(x0, y, max(0, hx - x0), 4), 2, 2)
        p.drawEllipse(QPointF(hx, self.height() / 2), 6, 6)
        p.end()

class DeviceCard(QWidget):
    """一张卡片 = 一个设备；控件完全由 Caps 决定"""

    clicked = Signal(str)                    # 卡片空白区点击
    toggleRequested = Signal(str, str, bool)  # did, key, on
    feedback = Signal(str)                    # 控制被拒/过忙提示
    sliderBusy = Signal(str, bool)           # did, 是否正在拖
    sliderCommitted = Signal(str, str, int)  # did, key, value

    def __init__(self, d, values=None, parent=None):
        super().__init__(parent)
        self.d = d if isinstance(d, dict) else {}
        self.did = str(self.d.get("did") or "")
        # 首屏若已带缓存属性，把它交给解析器；未知品牌也能凭真实的 on 属性
        # 得到可控卡片，而不是永久只读。
        self.caps = S.safe_parse(self.d, values if isinstance(values, dict) else None)
        self.name = S.zh_name_of(self.d)
        try:
            import api as A
            self.kind = A.bucket(self.d)      # 兼容旧的抽屉分发
        except Exception:
            self.kind = "box"

        try:
            import api as A
            self._protected = bool(A.is_protected(self.d))
        except Exception:
            self._protected = False
        self.controllable = bool(self.caps.has_power)
        self._online = bool(self.caps.online)
        # 卡片不再挂空 tooltip：qfluentwidgets 的 QToolTip 会闪出一个黑色空框
        self.setToolTip("")
        self._on = False
        self._on_key = self.caps.power_keys[0] if self.caps.power_keys else None
        self._user_lock = 0.0
        self._intent = None
        self._busy = False
        self._no_click = False
        self._no_click_ts = 0.0
        self._hover = False
        self._hov = 0.0
        self._show_room = True
        self._hov = 0.0
        self._slider_drag = False
        self._gangs = {}      # 保留占位：多键控件改在抽屉里
        self.vals = dict(values) if isinstance(values, dict) else {}

        self.setFixedHeight(CARD_H)
        self.setMinimumWidth(200)
        self.setMaximumWidth(380)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setMouseTracking(True)
        self._build()
        self.set_state(self._online, animate=False)
        self.set_values(self.vals)

    # ---------------- 构建 ----------------
    def _build(self):
        c = _theme()
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(6)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        self.icon = IconBadge(self)
        self.icon.set_icon(self.caps.icon)
        row1.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        col.setContentsMargins(0, 0, 0, 0)
        self.title = BodyLabel(self.name, self)
        self.title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:13px;font-weight:600;")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._full_name = self.name
        col.addWidget(self.title)

        self.sub = CaptionLabel("在线", self)
        self.sub.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.sub.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        col.addWidget(self.sub)
        row1.addLayout(col, 1)

        # 右上角：单路开关 / 只读标签
        self.right = QWidget(self)
        self.right_lay = QHBoxLayout(self.right)
        self.right_lay.setContentsMargins(0, 0, 0, 0)
        self.right_lay.setSpacing(4)
        row1.addWidget(self.right, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(row1)

        # 第二行：滑块（亮度/窗帘）
        self.slider_host = QWidget(self)
        self.slider_lay = QHBoxLayout(self.slider_host)
        self.slider_lay.setContentsMargins(0, 0, 0, 0)
        self.slider_lay.setSpacing(4)
        self.slider = None
        root.addWidget(self.slider_host)
        root.addStretch(0)

        self._build_controls()
        self._sync_slider_enabled()
        self._elide_title()

    def _elide_title(self):
        """标题超宽用省略号，绝不让文字被硬切或压到开关上"""
        try:
            from PySide6.QtCore import Qt as _Qt
            avail = max(80, self.width() - 28 - 40 - 10 - (52 if getattr(self, "power", None) else 0))
            self.title.setText(self.title.fontMetrics().elidedText(
                self._full_name, _Qt.TextElideMode.ElideRight, avail))
        except Exception:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide_title()
        self._sub_key = None
        self._update_sub()

    def _build_controls(self):
        """按能力建控件：多键开关 / 单开关 / 亮度滑块 / 开合滑块"""
        c = _theme()
        caps = self.caps
        locked = caps.is_readonly or caps.is_lock or caps.is_camera
        # 门锁/摄像头必标；未知且没有任何可读数据的也只标“只读”，
        # 避免卡片只剩一个“在线”，用户以为还能点。
        _has_readout = bool(caps.temperature or caps.humidity
                            or caps.battery or caps.electric_power)
        need_tag = (caps.is_lock or caps.is_camera
                    or (caps.is_readonly and not _has_readout))

        if need_tag:
            if getattr(self, "_protected", False):
                tag_text = "禁止控制"
            elif caps.is_camera:
                tag_text = "LIVE"
            elif caps.is_lock:
                tag_text = "🔒 只读"
            else:
                tag_text = "只读"
            tag = CaptionLabel(tag_text, self.right)
            color = c["danger"] if (caps.is_lock or caps.is_camera) else c["sub"]
            tag.setStyleSheet(
                f"background:transparent;color:{color};font-size:10px;font-weight:600;")
            self.right_lay.addWidget(tag, 0, Qt.AlignmentFlag.AlignVCenter)

        # 单路开关：右上角
        if caps.has_power and not locked:
            self.power = SafeSwitch(self.right)
            for _set in ("setOnText", "setOffText", "setText"):
                try:
                    getattr(self.power, _set)("")
                except Exception:
                    pass
            self.power.setFixedSize(44, 22)
            self.power.checkedChanged.connect(self._on_power_switch)
            self.right_lay.addWidget(self.power, 0, Qt.AlignmentFlag.AlignVCenter)

        # 滑块：亮度 / 开合
        key = caps.brightness or caps.target_position
        if key and not locked:
            self.slider = _FlatSlider(Qt.Orientation.Horizontal, self.slider_host)
            lo = 1 if caps.brightness else 0
            self.slider.setRange(lo, 100)
            self.slider.setValue(100 if caps.brightness else 0)
            self.slider.setFixedHeight(20)
            self.slider.sliderPressed.connect(self._slider_pressed)
            self.slider.sliderReleased.connect(self._slider_released)
            self.slider_lay.addWidget(self.slider, 1)
            self._slider_key = key
        else:
            self._slider_key = None
            self.slider_host.setVisible(False)

    # ---------------- 事件：防冒泡 ----------------
    def mousePressEvent(self, e):
        # 控件自己的事件不会到这里；到这里的都是卡片空白区
        if e.button() == Qt.MouseButton.LeftButton:
            self._press_pos = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        try:
            if (e.button() == Qt.MouseButton.LeftButton
                    and not getattr(self, "_dragged", False)
                    and not self._busy and not self._click_blocked()):
                pos = e.position().toPoint()
                start = getattr(self, "_press_pos", None) or pos
                if (pos - start).manhattanLength() < 8:
                    self.clicked.emit(self.did)
        except Exception:
            log.exception("卡片点击处理失败")
        super().mouseReleaseEvent(e)

    def get_hov(self):
        return self._hov

    def set_hov(self, v):
        self._hov = float(v)
        self.update()

    hoverGlow = Property(float, get_hov, set_hov)

    def get_glow(self):
        return float(getattr(self, "_glow", 0.0))

    def set_glow(self, v):
        self._glow = max(0.0, min(1.0, float(v)))
        self.update()

    glow = Property(float, get_glow, set_glow)

    def _anim_hover(self, target):
        from PySide6.QtCore import QPropertyAnimation, QEasingCurve
        a = getattr(self, "_hov_anim", None)
        if a is None:
            a = QPropertyAnimation(self, b"hoverGlow", self)
            a.setDuration(180)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._hov_anim = a
        a.stop()
        a.setStartValue(self._hov)
        a.setEndValue(target)
        a.start()

    def enterEvent(self, e):
        self._hover = True
        if _page_fast_scroll(self):
            self._hov = 0.0
            return
        self._anim_hover(1.0)
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        if _page_fast_scroll(self):
            self._hov = 0.0
            return
        self._anim_hover(0.0)
        self.update()

    # ---------------- 控件回调 ----------------
    def _on_power_switch(self, on):
        if self._busy or self._click_blocked():
            self.set_on(not bool(on), force=True)   # 忙时不接受
            try:
                self.feedback.emit("正在处理上一条指令，请稍后再试")
            except Exception:
                pass
            return
        self._intent = bool(on)
        self._user_lock = time.time() + 90      # 组操作后 90 秒内不被刷新刷回
        self._on = bool(on)
        self.toggleRequested.emit(self.did, self._on_key or "on", bool(on))

    def _on_gang_toggle(self, key, on):
        if self._busy or self._click_blocked():
            try:
                self.feedback.emit("正在处理上一条指令，请稍后再试")
            except Exception:
                pass
            return
        self.toggleRequested.emit(self.did, str(key), bool(on))

    def _slider_pressed(self):
        self._slider_drag = True
        self.sliderBusy.emit(self.did, True)

    def _slider_released(self):
        self._slider_drag = False
        try:
            val = int(self.slider.value())
            self.sliderBusy.emit(self.did, False)
            if self._slider_key:
                self.sliderCommitted.emit(self.did, self._slider_key, val)
        except Exception:
            log.debug("滑块提交失败")

    def _sync_slider_enabled(self):
        """进度条始终显示：设备关着就变灰、拖不动；开着才能拖。

        窗帘的开合条是主控，只要在线就能拖。
        """
        try:
            if getattr(self, "slider", None) is None:
                return
            caps = self.caps
            self.slider_host.setVisible(True)
            if caps.target_position:
                enabled = bool(self._online)
            else:
                enabled = bool(self._online) and (bool(self._on) if caps.has_power else True)
            self.slider.setEnabled(enabled)
            self._set_slider_dim(not enabled)
        except Exception:
            pass

    def _set_slider_dim(self, dim: bool):
        """禁用态交给控件自身变灰；不再逐卡挂 QGraphicsOpacityEffect（滚动会卡）"""
        try:
            if getattr(self, "_slider_eff", None) is not None:
                target = getattr(self, "slider_host", None) or self.slider
                target.setGraphicsEffect(None)
                self._slider_eff = None
        except Exception:
            pass

    def is_dragging(self) -> bool:
        """后台刷新用它判断：正在拖滑块就别动这张卡"""
        return bool(self._slider_drag)

    # ---------------- 状态 ----------------
    def lock(self, seconds: float, intent=None):
        self._user_lock = time.time() + float(seconds)
        self._intent = intent

    def set_busy(self, busy: bool):
        self._busy = bool(busy)
        self.update()

    def set_on(self, on: bool, force: bool = False):
        """外部改开关状态：尊重用户锁与意图，避免刷新回弹"""
        try:
            if not force and time.time() < self._user_lock:
                return
            self._on = bool(on)
            if getattr(self, "power", None) is not None:
                self.power.blockSignals(True)
                self.power.setChecked(self._on)
                self.power.blockSignals(False)

            self._sync_slider_enabled()
            self._update_sub()
            self.update()
        except Exception:
            log.debug("设置开关失败")

    def _click_blocked(self):
        """换位动画期间挡点击；超过 1.5 秒视为过期（防止卡住后一直点不开）"""
        if not getattr(self, "_no_click", False):
            return False
        import time as _t
        if _t.time() - getattr(self, "_no_click_ts", 0.0) > 1.5:
            self._no_click = False
            return False
        return True

    def set_state(self, online: bool, animate: bool = True):
        self._online = S.as_bool(online)
        try:
            self.setToolTip("")
        except Exception:
            pass
        try:
            self.setEnabled(True)          # 离线也要能点（给提示），但控件置灰
            disable = not self._online
            if getattr(self, "power", None) is not None:
                self.power.setEnabled(not disable)
                try:
                    self.power.blockSignals(True)
                    self.power.setChecked(False if disable else bool(self._on))
                    self.power.blockSignals(False)
                except Exception:
                    pass
            if getattr(self, "slider", None) is not None:
                self.slider.setEnabled(not disable)

            try:
                self.icon.set_offline(disable)
            except Exception:
                pass
            try:
                if disable:
                    self.title.setStyleSheet(
                        "background:transparent;color:#8E97A6;"
                        "font-size:13px;font-weight:600;")
                    self.sub.setStyleSheet(
                        "background:transparent;color:#A6AEBB;font-size:11px;")
                else:
                    c = _theme()
                    self.title.setStyleSheet(
                        f"background:transparent;color:{c['text']};"
                        "font-size:13px;font-weight:600;")
                    self.sub.setStyleSheet(
                        f"background:transparent;color:{c['sub']};font-size:11px;")
            except Exception:
                pass

            self._sync_slider_enabled()
            self._update_sub()
            self.update()
        except Exception:
            log.debug("设置在线状态失败")

    def set_values(self, vals: dict):
        """数值刷新：拖动滑块时绝不覆盖用户操作（旧的短键也会被翻译）"""
        if not isinstance(vals, dict):
            return
        try:
            v = dict(vals or {})
            # 开关值也兼容字符串/数字，绝不让 "false" 被 bool() 成真
            if "on" in v:
                v["on"] = S.as_bool(v["on"])
            # 兼容数据层的短键命名
            if "temp" in v:
                v.setdefault("temperature", v["temp"])
            if "hum" in v:
                v.setdefault("humidity", v["hum"])
            if "watt" in v:
                v.setdefault("electric-power", v["watt"])
            if "energy" in v:
                v.setdefault("power-consumption", v["energy"])
            # 数据层对开合用短标签 position，解析器/真实属性是 target-position
            if "position" in v:
                v.setdefault("target-position", v["position"])
                v.setdefault("target_position", v["position"])
            # 单路开关：数据层只发 "on"，映射到本设备真实的键（如 on-10）
            if "on" in v and self._on_key and self._on_key not in v:
                v[self._on_key] = v["on"]
            # 值没变就不重绘（39 张卡全量刷新时省掉 ~200ms）
            cmp_v = {k: x for k, x in v.items() if not str(k).startswith("@")}
            if cmp_v == getattr(self, "_cmp_vals", None):
                return
            self._cmp_vals = cmp_v
            self.vals = v
            c = self.caps
            # 状态行
            text = S.format_numbers(c, self.vals)
            self._num_text = text
            # 滑块
            if getattr(self, "slider", None) is not None and not self._slider_drag:
                key = getattr(self, "_slider_key", None)
                v = S.valid_pct(self.vals.get(key)) if key else None
                if v is not None:
                    self.slider.blockSignals(True)
                    self.slider.setValue(int(round(v)))
                    self.slider.blockSignals(False)
            # 多键：卡片只跟第一路（其余在抽屉里）
            if self.caps.multi_gang and self.caps.power_keys:
                v = self.vals.get(self.caps.power_keys[0])
                if v is not None and time.time() >= self._user_lock:
                    self._on = S.as_bool(v)
            # 单路开关（没被用户锁住时跟随真实值）
            if getattr(self, "power", None) is not None and time.time() >= self._user_lock:
                v = self.vals.get(self._on_key) if self._on_key else None
                if v is not None:
                    self._on = S.as_bool(v)
                    self.power.blockSignals(True)
                    self.power.setChecked(self._on)
                    self.power.blockSignals(False)
            self._sync_slider_enabled()
            self._update_sub()
            self.update()
        except Exception:
            log.debug("刷新数值失败")

    def refresh_value(self):
        """兼容旧接口：数值统一走 set_values"""
        return None

    def _power_text(self) -> str:
        """插座必须显功率与电量（W / kWh）"""
        try:
            _v = self.vals or {}
            _w = _v.get("watt")
            if _w is None:
                _w = _v.get("electric-power")
            _e = _v.get("energy")
            if _e is None:
                _e = _v.get("power-consumption")
            w = S.valid_power(_w)
            e = S.valid_power(_e)
            parts = []
            if w is not None:
                parts.append(f"{w:.0f}W" if w < 1000 else f"{w/1000:.2f}kW")
            if e is not None:
                parts.append(f"{e:.2f}kWh")
            return " · ".join(parts)
        except Exception:
            return ""

    def set_show_room(self, on):
        self._show_room = bool(on)
        self._sub_key = None
        self._update_sub()

    def _update_sub(self):
        c = _theme()
        caps = self.caps
        if not self._online:
            text, color = "离线", c["sub"]
        elif caps.is_lock:
            # 门锁只读：读不到就明确写"状态未知"，绝不瞎猜
            raw = None
            for k in ("lock-state", "lock_state", "lock", "door-state"):
                if k in (self.vals or {}):
                    raw = self.vals[k]
                    break
            if raw is None:
                text, color = "状态未知", c["sub"]
            else:
                locked = str(raw).lower() in ("1", "true", "closed", "lock", "locked")
                text, color = ("已上锁" if locked else "未上锁"), (c["ok"] if locked else c["danger"])
        elif caps.is_camera:
            text, color = "因安全原因，不展示监控画面", c["sub"]
        elif caps.kind == "插座" and self._power_text():
            text, color = self._power_text(), c["sub"]
        elif getattr(self, "_num_text", ""):
            text, color = self._num_text, c["sub"]
        elif caps.multi_gang and caps.has_power:
            state = "已打开" if self._on else "已关闭"
            text, color = "%s · 共 %d 键" % (state, len(caps.power_keys)), c["sub"]
        elif caps.has_power:
            if self._busy:
                text, color = "指令发送中…", c["accent"]
            else:
                text, color = ("已打开" if self._on else "已关闭"), c["sub"]
        else:
            text, color = "在线", c["sub"]
            try:
                import device_props as _DP
                for _label, _val in _DP.rows(self.vals)[:2]:
                    if _val:
                        text, color = "%s %s" % (_label, _val), c["sub"]
                        break
            except Exception:
                pass
        room = str((self.d or {}).get("_room") or "").strip()
        if room and self._show_room and self._online and room != "未分组":
            text = "%s · %s" % (room, text)
        try:
            key = (text, color)
            if getattr(self, "_sub_key", None) == key:
                return
            self._sub_key = key
            self.sub.setText(text)
            self.sub.setStyleSheet(
                f"background:transparent;color:{color};font-size:11px;")
        except Exception:
            pass

    # ---------------- 绘制 ----------------
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = _theme()
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, RADIUS, RADIUS)
        bg = c["hover"] if self._hover else c["card"]
        if not self._online:
            bg = "#F3F5F8" if not isDarkTheme() else "#1B1F26"
        p.fillPath(path, QColor(bg))
        glow = getattr(self, "_glow", 0.0)
        if glow > 0.02:
            col = QColor(c["accent"])
            col.setAlphaF(min(1.0, glow))
            p.setPen(QPen(col, 2))
        else:
            p.setPen(QPen(QColor(c["border"]), 1))
        p.drawPath(path)
        # 悬停只做静态边框/底色，不再沿边缘跑一圈发光，避免看起来像有线条在动
        # 离线：一层很淡的雾，从左上到右下渐隐，不压文字
        if not self._online:
            if isDarkTheme():
                fog = QLinearGradient(r.topLeft(), r.bottomRight())
                fog.setColorAt(0.0, QColor(12, 15, 20, 130))
                fog.setColorAt(1.0, QColor(12, 15, 20, 70))
            else:
                fog = QLinearGradient(r.topLeft(), r.bottomRight())
                fog.setColorAt(0.0, QColor(255, 255, 255, 150))
                fog.setColorAt(1.0, QColor(250, 251, 254, 90))
            p.fillPath(path, fog)




class GroupCard(QWidget):
    """联动大卡：主体是灯（空调），下面列出绑定的开关名，
    底部只有一个大开关 —— 点它整组一起开/关；点卡片打开二级窗口。"""

    clicked = Signal(str)
    toggleRequested = Signal(str, str, bool)
    feedback = Signal(str)
    sliderBusy = Signal(str, bool)
    sliderCommitted = Signal(object, str, int)

    def __init__(self, target, members, values=None, parent=None):
        super().__init__(parent)
        self.members = list(members or [])
        self.d = target if isinstance(target, dict) else {}
        self.did = str(self.d.get("did") or "")
        # 首屏若已带缓存属性，把它交给解析器；未知品牌也能凭真实的 on 属性
        # 得到可控卡片，而不是永久只读。
        self.caps = S.safe_parse(self.d, values if isinstance(values, dict) else None)
        self.name = S.zh_name_of(self.d)
        try:
            import api as A
            self.kind = A.bucket(self.d)
        except Exception:
            self.kind = "box"
        self.controllable = bool(self.caps.has_power)
        self._protected = False
        self._online = bool(self.caps.online)
        # 卡片不再挂空 tooltip：qfluentwidgets 的 QToolTip 会闪出一个黑色空框
        self.setToolTip("")
        self._on = False
        self._on_key = self.caps.power_keys[0] if self.caps.power_keys else None
        self._user_lock = 0.0
        self._intent = None
        self._busy = False
        self._no_click = False
        self._hover = False
        self._hov = 0.0
        self._show_room = True
        self.vals = {}
        self._member_rows = []
        self.setMouseTracking(True)
        self.setMinimumWidth(200)       # 宽度由布局拉伸，高度按内容
        self.setMaximumWidth(380)
        self._build()
        self.set_state(self._online, animate=False)

    def _build(self):
        c = _theme()
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 16, 12)
        root.setSpacing(10)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.icon = IconBadge(self)
        self.icon.set_icon(self.caps.icon)
        row.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(3)
        self.title = BodyLabel(self.name, self)
        self.title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:15px;font-weight:600;")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._full_name = self.name
        col.addWidget(self.title)
        self.sub = CaptionLabel("在线", self)
        self.sub.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.sub.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        col.addWidget(self.sub)
        row.addLayout(col, 1)

        self.power = SafeSwitch(self)
        for _s in ("setOnText", "setOffText", "setText"):
            try:
                getattr(self.power, _s)("")
            except Exception:
                pass
        self.power.setFixedSize(58, 30)
        self.power.checkedChanged.connect(self._on_power)
        row.addWidget(self.power, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(row)

        self.section = CaptionLabel("联动开关 · 一起开 / 一起关", self)
        self.section.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.section.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11px;")
        root.addWidget(self.section)

        self.member_host = QWidget(self)
        ml = QVBoxLayout(self.member_host)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        for mdev in self.members[:4]:
            nm = S.zh_name_of(mdev)
            rowm = QHBoxLayout()
            rowm.setSpacing(8)
            dot = CaptionLabel("·", self.member_host)
            dot.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:12px;")
            rowm.addWidget(dot)
            lb = BodyLabel(nm, self.member_host)
            lb.setStyleSheet(
                f"background:transparent;color:{c['text']};font-size:12px;")
            rowm.addWidget(lb, 1)
            _on = True
            try:
                _on = S.as_bool(mdev.get("isOnline", True))
            except Exception:
                _on = True
            tag = CaptionLabel("已联动" if _on else "离线", self.member_host)
            tag.setStyleSheet(
                "background:transparent;font-size:10px;"
                f"color:{c['accent'] if _on else c['sub']};")
            rowm.addWidget(tag)
            ml.addLayout(rowm)
            self._member_rows.append(rowm)
        if len(self.members) > 4:
            more = CaptionLabel("还有 %d 个开关…" % (len(self.members) - 4),
                                self.member_host)
            more.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
            ml.addWidget(more)
        root.addWidget(self.member_host)
        # 网格里保持和普通卡一样高，成员列表收进二级窗口
        self.section.hide()
        self.member_host.hide()
        self.setFixedHeight(104)

        self.hint = CaptionLabel("点击卡片查看详情与单独控制", self)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.hint.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:10px;")
        root.addWidget(self.hint)
        root.addStretch(1)

        try:
            self.hint.hide()
        except Exception:
            pass
        self.setFixedHeight(104)
        self.member_host.setStyleSheet("background:transparent;")
        self._elide_title()

    def _elide_title(self):
        try:
            from PySide6.QtCore import Qt as _Qt
            avail = max(80, self.width() - 36 - 40 - 12 - 70)
            self.title.setText(self.title.fontMetrics().elidedText(
                self._full_name, _Qt.TextElideMode.ElideRight, avail))
        except Exception:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide_title()
        self._sub_key = None
        self._update_sub()

    # ---- 状态 ----
    def _on_power(self, on):
        if self._busy or self._click_blocked():
            try:
                self.set_on(not bool(on), force=True)
                self.feedback.emit("正在处理上一条指令，请稍后再试")
            except Exception:
                pass
            return
        self._intent = bool(on)
        self._user_lock = time.time() + 90      # 组操作后 90 秒内不被刷新刷回
        self._on = bool(on)
        self.toggleRequested.emit(self.did, self._on_key or "on", bool(on))

    def set_group(self, on):
        try:
            self.set_on(bool(on), force=True)
            self.lock(90.0, bool(on))
        except Exception:
            log.debug("组状态设置失败")

    def _click_blocked(self):
        """换位动画期间挡点击；超过 1.5 秒视为过期（防止卡住后一直点不开）"""
        if not getattr(self, "_no_click", False):
            return False
        import time as _t
        if _t.time() - getattr(self, "_no_click_ts", 0.0) > 1.5:
            self._no_click = False
            return False
        return True

    def set_on(self, on, force=False):
        try:
            if not force and time.time() < self._user_lock:
                return
            self._on = bool(on)
            self.power.blockSignals(True)
            self.power.setChecked(self._on)
            self.power.blockSignals(False)
            self._update_sub()
            self.update()
        except Exception:
            pass

    def set_state(self, online, animate=True):
        self._online = S.as_bool(online)
        # 主设备离线不代表整组不可用：只要还有联动成员在线，总开关仍应可点
        try:
            any_online = bool(self._online) or any(
                S.as_bool(m.get("isOnline")) for m in (getattr(self, "members", None) or []))
        except Exception:
            any_online = bool(self._online)
        try:
            self.power.setEnabled(any_online)
            try:
                self.power.blockSignals(True)
                self.power.setChecked(False if not any_online else bool(self._on))
                self.power.blockSignals(False)
            except Exception:
                pass
            try:
                self.icon.set_offline(not any_online)
            except Exception:
                pass
            c = _theme()
            try:
                if any_online:
                    self.title.setStyleSheet(
                        f"background:transparent;color:{c['text']};"
                        "font-size:13px;font-weight:600;")
                    self.sub.setStyleSheet(
                        f"background:transparent;color:{c['sub']};font-size:11px;")
                else:
                    self.title.setStyleSheet(
                        "background:transparent;color:#8E97A6;"
                        "font-size:13px;font-weight:600;")
                    self.sub.setStyleSheet(
                        "background:transparent;color:#A6AEBB;font-size:11px;")
            except Exception:
                pass
            self._update_sub()
            self.update()
        except Exception:
            pass

    def set_values(self, patch, did=None):
        try:
            did = str(did or self.did)
            if did != self.did:
                return
            v = dict(patch or {})
            if "on" in v and self._on_key and self._on_key not in v:
                v[self._on_key] = v["on"]
            if "temp" in v:
                v.setdefault("temperature", v["temp"])
            if "watt" in v:
                v.setdefault("electric-power", v["watt"])
            cmp_v = {k: x for k, x in v.items() if not str(k).startswith("@")}
            if cmp_v == getattr(self, "_cmp_vals", None):
                return
            self._cmp_vals = cmp_v
            self.vals = v
            on = v.get(self._on_key) if self._on_key else v.get("on")
            if on is not None:
                # 关键：不能 force —— 否则后台刷新的旧值会绕过用户锁，
                # 造成"灯关了过一会又自己变开"
                self.set_on(S.as_bool(on))
            self._update_sub()
        except Exception:
            log.debug("组卡刷新失败")

    def _click_blocked(self):
        """换位动画期间挡点击；超过 1.5 秒视为过期（防止卡住后一直点不开）"""
        if not self._no_click:
            return False
        import time as _t
        if _t.time() - getattr(self, "_no_click_ts", 0.0) > 1.5:
            self._no_click = False
            return False
        return True

    def is_dragging(self):
        return False

    def lock(self, seconds, intent=None):
        self._user_lock = time.time() + float(seconds)
        self._intent = intent

    def set_busy(self, busy):
        self._busy = bool(busy)
        self.update()

    def set_show_room(self, on):
        self._show_room = bool(on)
        self._sub_key = None
        self._update_sub()

    def _update_sub(self):
        c = _theme()
        try:
            if not self._online:
                text, color = "离线", c["sub"]
            else:
                nums = S.format_numbers(self.caps, self.vals)
                text = nums or ("已打开" if self._on else "已关闭")
                color = c["sub"]
            self.sub.setText("%s · 联动 %d 个开关" % (text, len(self.members)))
            self.sub.setStyleSheet(
                f"background:transparent;color:{color};font-size:11px;")
        except Exception:
            pass

    # ---- 交互 ----
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press_pos = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        try:
            if (e.button() == Qt.MouseButton.LeftButton
                    and not getattr(self, "_dragged", False)):
                pos = e.position().toPoint()
                start = getattr(self, "_press_pos", None) or pos
                if (pos - start).manhattanLength() < 8:
                    self.clicked.emit(self.did)
        except Exception:
            pass
        super().mouseReleaseEvent(e)

    def get_hov(self):
        return self._hov

    def set_hov(self, v):
        self._hov = float(v)
        self.update()

    hoverGlow = Property(float, get_hov, set_hov)

    def get_glow(self):
        return float(getattr(self, "_glow", 0.0))

    def set_glow(self, v):
        self._glow = max(0.0, min(1.0, float(v)))
        self.update()

    glow = Property(float, get_glow, set_glow)

    def _anim_hover(self, target):
        from PySide6.QtCore import QPropertyAnimation, QEasingCurve
        a = getattr(self, "_hov_anim", None)
        if a is None:
            a = QPropertyAnimation(self, b"hoverGlow", self)
            a.setDuration(180)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._hov_anim = a
        a.stop()
        a.setStartValue(self._hov)
        a.setEndValue(target)
        a.start()

    def enterEvent(self, e):
        self._hover = True
        if _page_fast_scroll(self):
            self._hov = 0.0
            return
        self._anim_hover(1.0)
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        if _page_fast_scroll(self):
            self._hov = 0.0
            return
        self._anim_hover(0.0)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = _theme()
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, RADIUS, RADIUS)
        p.fillPath(path, QColor(c["hover"] if self._hover else c["card"]))
        glow = getattr(self, "_glow", 0.0)
        if glow > 0.02:
            col = QColor(c["accent"])
            col.setAlphaF(min(1.0, glow))
            p.setPen(QPen(col, 2))
        else:
            p.setPen(QPen(QColor(c["accent"] if self._hover else c["border"]),
                          1.5 if self._hover else 1))
        p.drawPath(path)
        # 悬停只做静态边框/底色，不再沿边缘跑一圈发光
        # 不再画左侧蓝色竖杠：组开关和副标题已经表达状态，独立竖杠容易被误认成控件
