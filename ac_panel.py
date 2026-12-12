# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 空调专属面板（HomeKit 风环形温控）

设计：背景按模式（制冷/制热/除湿）渐变并平滑过渡；中央 QPainter 自绘圆环温控盘
      （拖拽圆环旋转调温 / 滚轮微调）；模式三键带高亮光圈动画；底部丝滑风速滑条。
约束：网络指令全部 daemon 线程 + 互斥锁 + 防抖，异常只 toast/log，不阻塞 UI、不重建控件。
"""
import logging
import math
import threading

from PySide6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, QRect,
                            QTimer, QVariantAnimation, Qt, Signal)
from PySide6.QtGui import (QColor, QConicalGradient, QFont, QLinearGradient,
                           QPainter, QPainterPath, QPen, QRadialGradient)
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, Slider, SwitchButton, isDarkTheme

log = logging.getLogger("ac")

# 模式 -> (名称, 主色, 背景渐变起, 背景渐变止, 数字色)
MODES = {
    "cool": ("制冷", "#3B82F6", "#F2F8FF", "#DCEBFF", "#1E3A8A"),
    "heat": ("制热", "#F97316", "#FFF6F0", "#FFE4D2", "#7C2D12"),
    "dry":  ("除湿", "#14B8A6", "#F1FBFA", "#D9F2EF", "#115E59"),
}
DARK_MODES = {
    "cool": ("制冷", "#60A5FA", "#17222E", "#1B2A3A", "#DBEAFE"),
    "heat": ("制热", "#FB923C", "#2A1E17", "#33241A", "#FFE4D2"),
    "dry":  ("除湿", "#2DD4BF", "#152524", "#1A2E2C", "#CCFBF1"),
}
MODE_VALUE = {"cool": 0, "heat": 1, "dry": 2}       # 兜底：设备没有 value_list 时用
T_MIN, T_MAX = 16, 30



from api import read_mode_map


class RingThermometer(QWidget):
    """圆环进度 + 中央大号温度；圆环可拖拽旋转、滚轮微调"""
    valueChanged = Signal(int)

    def __init__(self, value: int = 24, parent=None):
        super().__init__(parent)
        self.setFixedSize(320, 320)
        self.setMouseTracking(True)
        self._v = max(T_MIN, min(T_MAX, int(value)))
        self._mode = "cool"
        self._prev = "cool"
        self._blend = 1.0
        self._dragging = False
        self._is_on = False   # 默认关闭，等 _read_state 回来再设真实值
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_blend)
        self._anim.finished.connect(self._finish_blend)

    # ---- 状态 ----
    def set_mode(self, mode: str):
        if mode not in MODES or mode == self._mode:
            return
        self._prev, self._mode = self._mode, mode
        self._blend = 0.0
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self.update()

    def mode(self) -> str:
        return self._mode

    def value(self) -> int:
        return self._v

    def set_value(self, v: int, emit: bool = False):
        if not self._is_on and emit:
            return                             # 关闭时禁止拖拽/滚轮调温
        v = max(T_MIN, min(T_MAX, int(v)))
        if v == self._v:
            return
        self._v = v
        self.update()
        if emit:
            self.valueChanged.emit(v)

    def _on_blend(self, val):
        self._blend = float(val)
        self.update()

    def _finish_blend(self):
        self._blend = 1.0
        self.update()

    # ---- 配色插值 ----
    def _colors(self):
        table = DARK_MODES if isDarkTheme() else MODES
        a, b = table[self._prev], table[self._mode]
        t = self._blend

        def mix(i, is_color=True):
            ca, cb = QColor(a[i]), QColor(b[i])
            return QColor(int(ca.red() + (cb.red() - ca.red()) * t),
                          int(ca.green() + (cb.green() - ca.green()) * t),
                          int(ca.blue() + (cb.blue() - ca.blue()) * t)) if is_color else b[i]

        return {"accent": mix(1), "bg1": mix(2), "bg2": mix(3), "num": mix(4)}

    # ---- 绘制 ----
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self._colors()
        rect = self.rect().adjusted(6, 6, -6, -6)
        cx, cy = rect.center().x(), rect.center().y()
        r = min(rect.width(), rect.height()) / 2 - 24

        # 背景：关闭时中性灰，打开时模式色
        bg = QRadialGradient(QPointF(cx, cy * 0.85), r * 2.1)
        if self._is_on:
            bg.setColorAt(0.0, c["bg1"])
            bg.setColorAt(1.0, c["bg2"])
        else:
            bg.setColorAt(0.0, QColor("#2A2D33") if isDarkTheme() else QColor("#F9FAFB"))
            bg.setColorAt(1.0, QColor("#1E1F22") if isDarkTheme() else QColor("#F3F4F6"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawEllipse(rect)

        # 环形轨道（270°，从 135° 起）
        start_deg, span_deg = 135, 270
        arc_rect = QRect(int(cx - r), int(cy - r), int(r * 2), int(r * 2))
        track = QPen(QColor(0, 0, 0, 18), 14)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.drawArc(arc_rect, int(-start_deg * 16), int(-span_deg * 16))

        # 进度弧：关闭时灰色，打开时用模式色
        if not self._is_on:
            gray = QPen(QColor("#D1D5DB"), 14)
            gray.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(gray)
            ratio = (self._v - T_MIN) / (T_MAX - T_MIN)
            p.drawArc(arc_rect, int(-start_deg * 16), int(-span_deg * ratio * 16))
            self._draw_closed_center(p, cx, cy, r)
            p.end()
            return

        ratio = (self._v - T_MIN) / (T_MAX - T_MIN)
        grad = QConicalGradient(QPointF(cx, cy), start_deg)
        grad.setColorAt(0.0, c["accent"].lighter(120))
        grad.setColorAt(0.55, c["accent"])
        grad.setColorAt(0.95, c["accent"].darker(110))
        pen = QPen(grad, 14)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(arc_rect, int(-start_deg * 16), int(-span_deg * ratio * 16))

        # 末端圆点
        ang = math.radians(-(start_deg + span_deg * ratio))
        hx, hy = cx + r * math.cos(ang), cy - r * math.sin(ang)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(hx, hy), 11, 11)
        p.setBrush(c["accent"])
        p.drawEllipse(QPointF(hx, hy), 7, 7)

        # 中央图标：关闭时电源键，打开时雪花/太阳
        if not self._is_on:
            from qfluentwidgets import FluentIcon
            icon = FluentIcon.POWER_BUTTON.icon(color=QColor("#9CA3AF"))
            pm = icon.pixmap(52, 52)
            p.drawPixmap(int(cx - 26), int(cy - 50), pm)
        else:
            self._draw_mode_icon(p, cx, cy - 20)

        # 中央：关闭时只画电源图标，打开时画温度数字
        if self._is_on:
            p.setPen(c["num"])
            f = QFont("Microsoft YaHei UI")
            f.setPixelSize(92)
            f.setBold(True)
            p.setFont(f)
            num_rect = QRect(int(cx - r * 0.62), int(cy - 62), int(r * 1.24), 96)
            p.drawText(num_rect, Qt.AlignmentFlag.AlignCenter, str(self._v))
            f.setPixelSize(24)
            f.setBold(False)
            p.setFont(f)
            p.drawText(QRect(int(cx + r * 0.30), int(cy - 40), 46, 34),
                       Qt.AlignmentFlag.AlignCenter, "°C")

        # 关闭时模式标签置灰
        if not self._is_on:
            f = QFont("Microsoft YaHei UI")
            f.setPixelSize(14)
            p.setFont(f)
            p.setPen(QColor("#9CA3AF"))
            p.drawText(QRect(int(cx - r), int(cy + 58), int(r * 2), 24),
                       Qt.AlignmentFlag.AlignCenter, "已关闭")
            p.end()
            return

        # 模式与提示
        f.setPixelSize(14)
        p.setFont(f)
        p.setPen(QColor(c["accent"].red(), c["accent"].green(), c["accent"].blue(), 200))
        p.drawText(QRect(int(cx - r), int(cy + 58), int(r * 2), 24),
                   Qt.AlignmentFlag.AlignCenter,
                   ("已关闭" if not self._is_on else f"{MODES[self._mode][0]}中 · 目标温度"))

        # 拖拽提示环
        if self._dragging:
            p.setPen(QPen(QColor(c["accent"].red(), c["accent"].green(),
                                 c["accent"].blue(), 60), 2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRect(int(cx - r - 12), int(cy - r - 12),
                                int((r + 12) * 2), int((r + 12) * 2)))
        p.end()

    # ---- 交互 ----
    def _draw_closed_center(self, p, cx, cy, r):
        """关闭状态：只画电源图标 + 已关闭"""
        from qfluentwidgets import FluentIcon
        icon = FluentIcon.POWER_BUTTON.icon(color=QColor("#9CA3AF"))
        pm = icon.pixmap(56, 56)
        p.drawPixmap(int(cx - 28), int(cy - 52), pm)
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(15)
        p.setFont(f)
        p.setPen(QColor("#9CA3AF"))
        p.drawText(QRect(int(cx - r), int(cy + 20), int(r * 2), 28),
                   Qt.AlignmentFlag.AlignCenter, "已关闭")

    def _draw_mode_icon(self, p, cx, cy):
        from PySide6.QtGui import QPen
        accent = QColor(MODES[self._mode][1])
        p.setPen(QPen(accent, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self._mode == "cool":
            for k in range(3):
                a = math.radians(k * 60)
                dx, dy = math.cos(a) * 18, math.sin(a) * 18
                p.drawLine(QPointF(cx - dx, cy - dy), QPointF(cx + dx, cy + dy))
        elif self._mode == "heat":
            p.drawEllipse(QPointF(cx, cy), 10, 10)
            for k in range(8):
                a = math.radians(k * 45)
                p.drawLine(QPointF(cx + math.cos(a) * 14, cy + math.sin(a) * 14),
                           QPointF(cx + math.cos(a) * 22, cy + math.sin(a) * 22))
        else:
            path = QPainterPath()
            path.moveTo(cx, cy - 18)
            path.cubicTo(cx + 14, cy - 2, cx + 10, cy + 14, cx, cy + 14)
            path.cubicTo(cx - 10, cy + 14, cx - 14, cy - 2, cx, cy - 18)
            p.drawPath(path)

    def _value_from_pos(self, pos):
        cx, cy = self.rect().center().x(), self.rect().center().y()
        dx, dy = pos.x() - cx, cy - pos.y()
        deg = math.degrees(math.atan2(dy, dx))          # -180..180
        deg = (deg + 360) % 360                          # 0..360
        rel = (deg - (360 - 135)) % 360                  # 以起始角为 0
        if rel > 270:                                    # 落在缺口区 → 取近端
            rel = 0 if rel > 315 else 270
        return T_MIN + round(rel / 270 * (T_MAX - T_MIN))

    def _hit_ring(self, pos) -> bool:
        cx, cy = self.rect().center().x(), self.rect().center().y()
        r = min(self.width(), self.height()) / 2 - 24
        d = math.hypot(pos.x() - cx, pos.y() - cy)
        return abs(d - r) <= 26

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._hit_ring(e.position().toPoint()):
            self._dragging = True
            self.setCursor(Qt.CursorShape.SizeAllCursor)
            self.set_value(self._value_from_pos(e.position().toPoint()), emit=True)

    def mouseMoveEvent(self, e):
        if self._dragging:
            self.set_value(self._value_from_pos(e.position().toPoint()), emit=True)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor
                           if self._hit_ring(e.position().toPoint()) else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, e):
        self._dragging = False
        self._is_on = False   # 默认关闭，等 _read_state 回来再设真实值
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, e):
        step = 1 if e.angleDelta().y() > 0 else -1
        self.set_value(self._v + step, emit=True)


# ==================== 模式按钮（自绘图标 + 光圈动画） ====================
class ModeButton(QWidget):
    clicked = Signal(str)

    def __init__(self, mode: str, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.setFixedSize(72, 88)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sel = False
        self._glow = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_glow)

    def _on_glow(self, v):
        self._glow = float(v)
        self.update()

    def set_selected(self, sel: bool):
        if sel == self._sel:
            return
        self._sel = sel
        self._anim.stop()
        self._anim.setStartValue(self._glow)
        self._anim.setEndValue(1.0 if sel else 0.0)
        self._anim.start()

    # ---- 自绘细线图标 ----
    def _draw_icon(self, p: QPainter, cx: float, cy: float, s: float, color: QColor):
        p.setPen(QPen(color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self.mode == "cool":                       # 雪花
            for k in range(3):
                a = math.radians(k * 60)
                dx, dy = math.cos(a) * s, math.sin(a) * s
                p.drawLine(QPointF(cx - dx, cy - dy), QPointF(cx + dx, cy + dy))
            for k in range(3):
                a = math.radians(k * 60 + 30)
                for sign in (-1, 1):
                    p.drawLine(QPointF(cx + math.cos(a) * s * 0.55,
                                       cy + math.sin(a) * s * 0.55),
                               QPointF(cx + math.cos(a + sign * 0.6) * s * 0.9,
                                       cy + math.sin(a + sign * 0.6) * s * 0.9))
        elif self.mode == "heat":                     # 太阳
            p.drawEllipse(QPointF(cx, cy), s * 0.42, s * 0.42)
            for k in range(8):
                a = math.radians(k * 45)
                p.drawLine(QPointF(cx + math.cos(a) * s * 0.60, cy + math.sin(a) * s * 0.60),
                           QPointF(cx + math.cos(a) * s, cy + math.sin(a) * s))
        else:                                          # 水滴
            path = QPainterPath()
            path.moveTo(cx, cy - s)
            path.cubicTo(cx + s * 0.85, cy - s * 0.15, cx + s * 0.62, cy + s * 0.85, cx, cy + s * 0.85)
            path.cubicTo(cx - s * 0.62, cy + s * 0.85, cx - s * 0.85, cy - s * 0.15, cx, cy - s)
            p.drawPath(path)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(MODES[self.mode][1])
        cx, cy = self.width() / 2, 34
        # 光圈
        if self._glow > 0.01:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(),
                              int(38 * self._glow)))
            p.drawEllipse(QPointF(cx, cy), 30 + 4 * self._glow, 30 + 4 * self._glow)
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(),
                                 int(200 * self._glow)), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 30, 30)
        # 禁用时整体灰显
        if not self.isEnabled():
            accent = QColor("#9CA3AF")
        # 图标
        color = accent if self._sel else QColor("#6B7280")
        self._draw_icon(p, cx, cy, 14, color)
        # 文字
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(accent if self._sel else QColor("#6B7280"))
        p.drawText(QRect(0, 60, self.width(), 20), Qt.AlignmentFlag.AlignCenter,
                   MODES[self.mode][0])
        p.end()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.mode)


# ==================== 风速条 ====================
class FanBar(QWidget):
    """丝滑滑条 + 扇叶微动画（滑得越快扇叶转得越快）"""
    changed = Signal(int)          # 0..100

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(78)
        self._pct = 60
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def showEvent(self, e):
        self._timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def set_pct(self, pct: int, emit=False):
        pct = max(0, min(100, int(pct)))
        if pct == self._pct:
            return
        self._pct = pct
        self.update()
        if emit:
            self.changed.emit(pct)

    def pct(self) -> int:
        return self._pct

    def _tick(self):
        self._phase = (self._phase + 1.6 + self._pct * 0.12) % 360
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        # 扇叶（三个短线，随速度旋转）
        cx, cy = 30, 34
        accent = QColor("#3B82F6")
        for k in range(3):
            a = math.radians(self._phase + k * 120)
            x2, y2 = cx + math.cos(a) * 13, cy + math.sin(a) * 13
            p.setPen(QPen(accent, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx + math.cos(a) * 4, cy + math.sin(a) * 4), QPointF(x2, y2))
        # 文本
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor("#9CA3AF") if not self.isEnabled() else QColor("#374151"))
        p.drawText(QRect(58, 14, w - 58, 20), Qt.AlignmentFlag.AlignLeft,
                   f"风速 {self._pct}%")
        # 轨道
        y = 56
        p.setPen(QPen(QColor(0, 0, 0, 22), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(58, y), QPointF(w - 10, y))
        # 进度
        end_x = 58 + (w - 68) * self._pct / 100
        grad = QLinearGradient(58, y, end_x, y)
        grad.setColorAt(0, QColor("#93C5FD"))
        grad.setColorAt(1, accent)
        p.setPen(QPen(grad, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(58, y), QPointF(end_x, y))
        # 圆点
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(end_x, y), 9, 9)
        p.setBrush(accent)
        p.drawEllipse(QPointF(end_x, y), 5.5, 5.5)
        p.end()

    # 在轨道上按下/拖动即设值
    def _set_from_x(self, x):
        w = self.width()
        pct = (x - 58) / max(1, (w - 68)) * 100
        self.set_pct(round(pct), emit=True)

    def mousePressEvent(self, e):
        self._set_from_x(e.position().x())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._set_from_x(e.position().x())

    def wheelEvent(self, e):
        self.set_pct(self._pct + (5 if e.angleDelta().y() > 0 else -5), emit=True)


# ==================== 面板 ====================
class AcPanel(QWidget):
    """右侧滑入的空调面板：动态渐变背景 + 环形温控 + 模式 + 风速"""
    _state_ready = Signal(object)          # 子线程读完状态 → 主线程更新 UI

    def __init__(self, parent, card, ctrl, lock=None, toast=None, on_state=None,
                 embedded=False):
        super().__init__(parent)
        self._embedded = embedded
        self.card = card
        self.ctrl = ctrl
        self.lock = lock or threading.Lock()
        self.toast = toast or (lambda *a, **k: None)
        self.on_state = on_state or (lambda payload: None)
        self.mode = "cool"
        self._prev_mode = "cool"
        self._blend = 1.0
        self._pending = {}
        self._state_ready.connect(self._on_state_ready)
        self._mode_map = read_mode_map(ctrl, card.did)
        self._value_mode = {v: k for k, v in self._mode_map.items()}
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(380)
        self._debounce.timeout.connect(self._flush)

        if embedded:
            self._anim = None
        else:
            self.setFixedWidth(420)
            top = 48
            self.setGeometry(parent.width(), top, 420, max(320, parent.height() - top))
            self._anim = QPropertyAnimation(self, b"geometry", self)
        self._build()
        self._set_controls_enabled(False)   # 初始禁用，等真实状态回来再启用
        self._bg_anim = QVariantAnimation(self)
        self._bg_anim.setDuration(420)
        self._bg_anim.valueChanged.connect(self._on_bg)

    # ---------- UI ----------
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 20, 26, 22)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        # 嵌入抽屉时标题/关闭由外壳提供，这里不再重复
        self.close_btn = None
        if not getattr(self, "_embedded", False):
            head = QHBoxLayout()
            head.addWidget(QLabel(self.card.name, self), 1)
            self.close_btn = PushButton("✕", self)
            self.close_btn.setFixedSize(30, 30)
            self.close_btn.setStyleSheet("PushButton{border:none;background:transparent;}")
            self.close_btn.clicked.connect(self.close_panel)
            head.addWidget(self.close_btn)
            lay.addLayout(head)

        self.ring = RingThermometer(24, self)
        self.ring.valueChanged.connect(self._on_temp)
        lay.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignCenter)

        row = QHBoxLayout()
        row.setSpacing(18)
        row.addStretch(1)
        self.mode_btns = {}
        for m in ("cool", "heat", "dry"):
            b = ModeButton(m, self)
            b.clicked.connect(self._on_mode)
            self.mode_btns[m] = b
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

        self.mode_btns["cool"].set_selected(True)
        self.fan = FanBar(self)
        self.fan.changed.connect(self._on_fan)
        lay.addWidget(self.fan)

        power_row = QHBoxLayout()
        power_row.addWidget(QLabel("电源", self))
        power_row.addStretch(1)
        self.power = SwitchButton(self)
        self.power.setOnText("开")
        self.power.setOffText("关")
        self.power.checkedChanged.connect(self._on_power)
        power_row.addWidget(self.power)
        lay.addLayout(power_row)
        lay.addStretch(1)

    # ---------- 背景渐变（模式平滑过渡） ----------
    def _on_bg(self, v):
        self._blend = float(v)
        self.update()

    def paintEvent(self, e):
        if getattr(self, "_embedded", False):
            return                       # 背景交给抽屉外壳
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        table = DARK_MODES if isDarkTheme() else MODES
        a, b = table[self._prev_mode], table[self.mode]
        t = self._blend

        def mix(i):
            ca, cb = QColor(a[i]), QColor(b[i])
            return QColor(int(ca.red() + (cb.red() - ca.red()) * t),
                          int(ca.green() + (cb.green() - ca.green()) * t),
                          int(ca.blue() + (cb.blue() - ca.blue()) * t))

        g = QLinearGradient(0, 0, 0, self.height())
        if not self.ring._is_on:
            if isDarkTheme():
                g.setColorAt(0.0, QColor("#2A2D33"))
                g.setColorAt(1.0, QColor("#1E1F22"))
            else:
                g.setColorAt(0.0, QColor("#FFFFFF"))
                g.setColorAt(1.0, QColor("#F7F8FA"))
        else:
            g.setColorAt(0.0, mix(2))
            g.setColorAt(1.0, mix(3))
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(0, 0, -1, -1), 14, 14)
        p.fillPath(path, g)
        # 左侧描边阴影感
        p.setPen(QPen(QColor(0, 0, 0, 18), 1))
        p.drawLine(0, 20, 0, self.height() - 20)
        p.end()

    # ---------- 打开/关闭 ----------
    def open_panel(self):
        if getattr(self, "_embedded", False):
            return
        self.show()
        self.raise_()
        self.refresh()
        pw, ph = self.parent().width(), self.parent().height()
        top = 48
        end = QRect(pw - self.width(), top, self.width(), max(320, ph - top))
        start = QRect(pw, top, self.width(), max(320, ph - top))
        self._anim.stop()
        self._anim.setDuration(300)
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.start()

    def close_panel(self):
        self._flush()                      # 关闭前把防抖里的值发出去
        pw, ph = self.parent().width(), self.parent().height()
        top = 48
        end = QRect(pw, top, self.width(), max(320, ph - top))
        a = QPropertyAnimation(self, b"geometry", self)
        a.setDuration(240)
        a.setStartValue(self.geometry())
        a.setEndValue(end)
        a.setEasingCurve(QEasingCurve.Type.InCubic)
        a.finished.connect(self.hide)
        a.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    # ---------- 状态回读（增量更新，不重建） ----------
    def refresh(self):
        threading.Thread(target=self._read_state, daemon=True).start()

    def _read_state(self):
        try:
            on_key = self.ctrl.on_key(self.card.did) or "on"
            with self.lock:
                # 批量读：一次网络拿全部，避免 4 次往返排队
                vals = self.ctrl.read_batch(self.card.did,
                                            ["target-temperature", on_key,
                                             "mode", "fan-level"])
            t = vals.get("target-temperature")
            on = vals.get(on_key)
            mode = vals.get("mode")
            fan = vals.get("fan-level")
            try:
                self._state_ready.emit({"t": t, "on": on, "mode": mode, "fan": fan})
            except RuntimeError:
                return      # 面板已销毁
            self.on_state({"ac": (self.card.did, t, on, mode, fan)})
        except Exception:
            log.exception("读取空调状态失败")

    def _set_controls_enabled(self, enabled):
        """关闭时：隐藏模式和风速，只留电源开关；打开时恢复"""
        self.ring._is_on = enabled
        self.ring.update()
        self.ring.setEnabled(enabled)
        # 关闭时彻底隐藏，不再让人以为能点
        self.fan.setVisible(bool(enabled))
        for b in self.mode_btns.values():
            b.setVisible(bool(enabled))

    def _on_state_ready(self, state):
        self.apply_state(t=state.get("t"), on=state.get("on"),
                         mode=state.get("mode"), fan=state.get("fan"))

    def apply_state(self, t=None, on=None, mode=None, fan=None):
        if isinstance(t, (int, float)):
            self.ring.set_value(int(t))
        on = bool(on) if on is not None else False
        self.power.blockSignals(True)
        self.power.setChecked(on)
        self.power.blockSignals(False)
        self._set_controls_enabled(on)
        if isinstance(mode, (int, float)) and int(mode) in self._value_mode:
            self._set_mode_ui(self._value_mode[int(mode)], animate=True)
        if isinstance(fan, (int, float)):
            self.fan.set_pct(int(round(float(fan) / 3 * 100)))

    # ---------- 交互 ----------
    def _set_mode_ui(self, mode, animate=True):
        if mode == self.mode:
            return
        self._prev_mode = self.mode
        self.mode = mode
        for m, b in self.mode_btns.items():
            b.set_selected(m == mode)
        self.ring.set_mode(mode)
        if animate:
            self._bg_anim.stop()
            self._bg_anim.setStartValue(0.0)
            self._bg_anim.setEndValue(1.0)
            self._bg_anim.start()
        self.update()

    def _on_mode(self, mode):
        val = self._mode_map.get(mode)
        if val is None:
            self.toast("该设备没有这个模式", False)
            return
        self._set_mode_ui(mode)                  # 乐观更新
        self._pending["mode"] = val
        self._debounce.start()
        # 稍后回读真实模式，若不一致则回滚
        QTimer.singleShot(1200, self._verify_mode)

    def _verify_mode(self):
        def work():
            try:
                with self.lock:
                    real = self.ctrl.read(self.card.did, "mode")
                QTimer.singleShot(0, lambda: self._apply_real_mode(real))
            except Exception:
                log.exception("回读模式失败")
        threading.Thread(target=work, daemon=True).start()

    def _apply_real_mode(self, real):
        if isinstance(real, (int, float)) and int(real) in self._value_mode:
            actual = self._value_mode[int(real)]
            if actual != self.mode:
                log.info("模式回读不一致：UI=%s 实际=%s，回滚", self.mode, actual)
                self._set_mode_ui(actual, animate=False)

    def _on_temp(self, v):
        self._queue("target-temperature", int(v))

    def _on_fan(self, pct):
        level = int(round(pct / 100 * 3))          # 0..3 档
        self._queue("fan-level", level)

    def _on_power(self, on):
        self._set_controls_enabled(bool(on))
        key = self.ctrl.on_key(self.card.did) or "on"
        self._queue(key, bool(on))

    # ---------- 防抖 + 异步下发 ----------
    def _queue(self, prop, value):
        self._pending[prop] = value
        self._debounce.start()

    def _flush(self):
        if not self._pending:
            return
        items, self._pending = list(self._pending.items()), {}
        threading.Thread(target=self._send, args=(items,), daemon=True).start()

    def _send(self, items):
        try:
            with self.lock:
                for prop, value in items:
                    if prop not in self.ctrl.dev(self.card.did).prop_list:
                        log.info("空调不支持属性 %s，跳过", prop)
                        continue
                    self.ctrl.set(self.card.did, prop, value)
        except Exception as e:
            log.exception("空调设置失败")
            self.toast(f"设置失败：{e}", False)
