# -*- coding: utf-8 -*-
"""观测模式：座舱式观测终端（只读，信息优先）。"""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, QLineF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

INTRO_DUR = 1.3
N_PARTICLES = 480
MAX_EDGES = 1500

BG = QColor(4, 8, 6)
PANEL = QColor(7, 13, 10)
BORDER = QColor(30, 54, 40)
TEXT_DIM = QColor(108, 138, 116)
TEXT = QColor(176, 204, 182)
TEXT_HI = QColor(226, 244, 230)
GREEN = QColor(110, 235, 150)
RED = QColor(255, 92, 104)
BLUE = QColor(96, 196, 255)
AMBER = QColor(255, 186, 100)


def _ease_out(t):
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _chamfer(x, y, w, h, c=8):
    path = QPainterPath()
    path.moveTo(x + c, y)
    path.lineTo(x + w - c, y)
    path.lineTo(x + w, y + c)
    path.lineTo(x + w, y + h - c)
    path.lineTo(x + w - c, y + h)
    path.lineTo(x + c, y + h)
    path.lineTo(x, y + h - c)
    path.lineTo(x, y + c)
    path.closeSubpath()
    return path


class ObservationOverlay(QWidget):
    closing = Signal()
    closed = Signal()
    MODES = ("空间 SPACE", "能源 ENERGY", "环境 CLIMATE")
    KIND_CN = {"light": "灯", "ac": "空调", "switch": "开关", "plug": "插座",
               "curtain": "窗帘", "camera": "摄像头", "sensor": "传感器",
               "router": "路由/网关", "lock": "门锁", "speaker": "音箱",
               "watch": "手表", "scale": "体脂秤", "peephole": "猫眼",
               "box": "其他", "other": "其他"}

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Window)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self._overlay_pix = None
        self._overlay_key = None
        self._grid_pix = None
        self._grid_key = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._phase = 0.0
        self._intro = 0.0
        self._intro_t0 = 0.0
        self._spin = 0.0
        self._mode = 0
        self._mode_switched_at = 0.0
        self._data = {}
        self._devices = []
        self._hover = -1
        self._selected = -1
        self._drag = None
        self._drag_mode = None
        self._drag_last = None
        self._pan = QPointF(0, 0)
        self._zoom = 1.0
        self._tilt = 0.16
        self._vel_spin = 0.0
        self._vel_tilt = 0.0
        self._tickn = 0
        self._t0 = time.time()
        self._time_period = False
        self._data_version = 0
        self._ui_pix = None
        self._ui_key = None
        self._fps = 0.0
        self._fps_n = 0
        self._fps_t0 = time.time()
        self._device_rows = []
        self._scene_hits = []
        self._panel_mode_hits = []
        self._event_hits = []
        self._selected_scene = -1
        self._note = ""
        self._note_t = 0.0
        self._closing = False
        self._close_anim = None
        self._power_hist = []
        self._temp_hist = []
        self._hum_hist = []
        self._online_hist = []
        self._particles = self._gen_particles(N_PARTICLES)
        self._edges = self._gen_edges()
        self._pulses = self._gen_pulses()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._exit = QPushButton("✕   退出观测   ESC", self)
        self._exit.setCursor(Qt.CursorShape.PointingHandCursor)
        self._exit.setFixedSize(176, 30)
        self._exit.setStyleSheet(
            "QPushButton{background:rgba(12,24,16,235);color:#9ab8a0;"
            "border:1px solid rgba(70,140,100,150);border-radius:3px;"
            "padding:0 10px;font-family:Consolas;font-size:10px;}"
            "QPushButton:hover{background:rgba(24,48,34,245);"
            "border-color:rgba(110,235,150,230);color:#e2f4e6;}")
        self._exit.clicked.connect(self._close)

    # ---------- 粒子 ----------
    @staticmethod
    def _gen_particles(n):
        pts = []
        golden = math.pi * (3.0 - math.sqrt(5.0))
        for i in range(n):
            y = 1.0 - (i / max(1, n - 1)) * 2.0
            r = math.sqrt(max(0.0, 1.0 - y * y))
            th = golden * i
            shell = 0.58 + 0.46 * ((i * 37) % 17) / 17.0
            rr = shell + 0.05 * math.sin(i * 1.7)
            pts.append((math.cos(th) * r * rr, y * rr, math.sin(th) * r * rr))
        return pts

    def _gen_edges(self):
        cell = 0.20
        grid = {}
        for i, p in enumerate(self._particles):
            key = (int(p[0] / cell), int(p[1] / cell), int(p[2] / cell))
            grid.setdefault(key, []).append(i)
        seen = set()
        out = []
        for i, p in enumerate(self._particles):
            key = (int(p[0] / cell), int(p[1] / cell), int(p[2] / cell))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for j in grid.get((key[0] + dx, key[1] + dy,
                                           key[2] + dz), ()):
                            if j <= i:
                                continue
                            q = self._particles[j]
                            d2 = ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
                                  + (p[2] - q[2]) ** 2)
                            if d2 < 0.058:
                                k = (i, j)
                                if k not in seen:
                                    seen.add(k)
                                    out.append(k)
                                    if len(out) >= MAX_EDGES:
                                        return out
        return out

    def _gen_pulses(self):
        rnd = random.Random(20261201)
        out = []
        for _ in range(54):
            if not self._edges:
                break
            out.append([rnd.randrange(len(self._edges)),
                        rnd.random(), 0.006 + rnd.random() * 0.012])
        return out

    # ---------- 数据 ----------
    def set_data(self, data):
        self._data_version = getattr(self, "_data_version", 0) + 1
        self._data = dict(data or {})
        # 后端偶尔会给 "--" / 字符串；观测层不能因为一个脏值整屏崩掉
        for _k in ("temp", "hum", "watt", "energy"):
            _v = self._data.get(_k)
            if _v is not None:
                try:
                    self._data[_k] = float(_v)
                except Exception:
                    self._data[_k] = None
        for _k in ("devices", "online", "scenes", "rooms", "sensors", "groups"):
            _v = self._data.get(_k)
            if _v is not None:
                try:
                    self._data[_k] = int(_v)
                except Exception:
                    self._data[_k] = 0
        self._devices = [n for n in (self._data.get("nodes") or [])
                         if isinstance(n, dict)]
        for _n in self._devices:
            for _k in ("temp", "hum", "watt", "battery"):
                _v = _n.get(_k)
                if _v is not None:
                    try:
                        _n[_k] = float(_v) if not isinstance(_v, bool) else None
                    except Exception:
                        _n[_k] = None
        # 扩展遥测（类型/房间/告警/联动/定时）——全部来自 App 的真实数据；
        # 兼容旧测试或旧调用方只传基础字段的情况。
        self._type_stats = [x for x in (self._data.get("type_stats") or [])
                            if isinstance(x, dict)]
        self._room_stats = [x for x in (self._data.get("room_stats") or [])
                            if isinstance(x, dict)]
        self._links = [x for x in (self._data.get("links") or [])
                       if isinstance(x, dict)]
        self._alerts = [x for x in (self._data.get("alerts") or [])
                        if isinstance(x, dict)]
        try:
            self._schedule_count = int(self._data.get("schedule_count") or 0)
        except Exception:
            self._schedule_count = 0
        self._schedule_next = str(self._data.get("schedule_next") or "")
        has_power = (self._data.get("has_power")
                     if self._data.get("has_power") is not None
                     else self._data.get("watt") is not None)
        has_temp = (self._data.get("has_temp")
                    if self._data.get("has_temp") is not None
                    else self._data.get("temp") is not None)
        has_hum = (self._data.get("has_hum")
                   if self._data.get("has_hum") is not None
                   else self._data.get("hum") is not None)
        if has_power:
            try:
                self._power_hist.append(float(self._data.get("watt") or 0.0))
            except Exception:
                self._power_hist.append(0.0)
            if len(self._power_hist) == 1:
                base = self._power_hist[0]
                # 首帧没有历史，先画平线，后续样本自然长出波形，不伪造历史
                self._power_hist = [base] * 36
        else:
            self._power_hist = []
        if has_temp:
            try:
                self._temp_hist.append(float(self._data.get("temp") or 0.0))
            except Exception:
                self._temp_hist.append(0.0)
            if len(self._temp_hist) == 1:
                self._temp_hist = [self._temp_hist[0]] * 36
        else:
            self._temp_hist = []
        if has_hum:
            try:
                self._hum_hist.append(float(self._data.get("hum") or 0.0))
            except Exception:
                self._hum_hist.append(0.0)
            if len(self._hum_hist) == 1:
                self._hum_hist = [self._hum_hist[0]] * 36
        else:
            self._hum_hist = []
        if int(self._data.get("devices") or 0) <= 0:
            self._online_hist = []
        else:
            try:
                self._online_hist.append(int(self._data.get("online") or 0))
            except Exception:
                self._online_hist.append(0)
        if len(self._online_hist) == 1:
            base = self._online_hist[0]
            _cap = max(base, int(self._data.get("devices") or base))
            self._online_hist = [max(0, min(_cap, int(round(base))))] * 36
        self._power_hist = self._power_hist[-90:]
        self._temp_hist = self._temp_hist[-90:]
        self._hum_hist = self._hum_hist[-90:]
        self._online_hist = self._online_hist[-90:]
        if self._selected >= len(self._devices):
            self._selected = -1
        if self._hover >= len(self._devices):
            self._hover = -1
        if self.isVisible():
            self.update()

    # ---------- 生命周期 ----------
    def launch(self, data=None):
        if data:
            self.set_data(data)
        self._intro = 0.0
        self._intro_t0 = time.time()
        self._phase = 0.0
        self._spin = 0.0
        self._t0 = time.time()
        self._fps_n = 0
        self._fps_t0 = time.time()
        self._pan = QPointF(0, 0)
        self._hover = self._selected = -1
        scr = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if scr is not None:
            self.setGeometry(scr.geometry())
        try:
            import ctypes
            if not self._time_period:
                ctypes.windll.winmm.timeBeginPeriod(1)
                self._time_period = True
        except Exception:
            pass
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self._enforce_topmost(activate=True)
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._timer.start()

    def _enforce_topmost(self, activate=False):
        try:
            import ctypes
            from ctypes import wintypes
            hwnd = wintypes.HWND(int(self.winId()))
            u = ctypes.windll.user32
            u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                                       ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int,
                                       wintypes.UINT]
            u.SetWindowPos.restype = wintypes.BOOL
            u.BringWindowToTop.argtypes = [wintypes.HWND]
            u.SetForegroundWindow.argtypes = [wintypes.HWND]
            u.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0,
                           0x0001 | 0x0002 | 0x0010)
            if activate:
                u.BringWindowToTop(hwnd)
                u.SetForegroundWindow(hwnd)
        except Exception:
            pass

    def _tick(self):
        now = time.time()
        elapsed = now - self._t0
        self._phase = elapsed * 1.35
        if self._drag_mode is None:
            if abs(self._vel_spin) > 2e-4 or abs(self._vel_tilt) > 2e-4:
                self._spin += self._vel_spin
                self._tilt += self._vel_tilt
                self._vel_spin *= 0.93
                self._vel_tilt *= 0.93
            else:
                self._spin += 0.0016
        self._tilt = max(-1.25, min(1.25, self._tilt))
        self._intro = min(1.0, (now - self._intro_t0) / INTRO_DUR)
        self._fps_n += 1
        if now - self._fps_t0 >= 1.0:
            self._fps = self._fps_n / max(0.001, now - self._fps_t0)
            self._fps_n = 0
            self._fps_t0 = now
        for pulse in self._pulses:
            pulse[1] = (pulse[1] + pulse[2]) % 1.0
        self._tickn += 1
        if self._tickn % 60 == 0:
            self._enforce_topmost(False)
        self.update()

    def _close(self):
        if self._closing:
            return
        self._closing = True
        self.closing.emit()
        try:
            from PySide6.QtCore import QPropertyAnimation, QEasingCurve
            a = QPropertyAnimation(self, b"windowOpacity", self)
            a.setDuration(180)
            a.setStartValue(1.0)
            a.setEndValue(0.0)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.finished.connect(self._finish_close)
            self._close_anim = a
            a.start()
        except Exception:
            self._finish_close()

    def _finish_close(self):
        self._timer.stop()
        try:
            import ctypes
            if self._time_period:
                ctypes.windll.winmm.timeEndPeriod(1)
                self._time_period = False
        except Exception:
            pass
        self.hide()
        try:
            self.setWindowOpacity(1.0)
        except Exception:
            pass
        self._closing = False
        self.closed.emit()

    def showEvent(self, e):
        super().showEvent(e)
        # 关闭淡出未结束时又被打开：停掉旧动画，避免它稍后 hide() 新窗口
        try:
            self._close_anim.stop()
        except Exception:
            pass
        self._closing = False
        try:
            self.setWindowOpacity(1.0)
        except Exception:
            pass
        if self._intro_t0 == 0.0:
            self._intro_t0 = time.time()
        self._timer.start()
        self._enforce_topmost(activate=True)

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        try:
            _c, _s, _tx, _tw, _ex = self._top_geom()
            self._exit.move(_ex, 5)
        except Exception:
            try:
                self._exit.move(max(16, self.width() - self._exit.width() - 16), 5)
            except Exception:
                pass

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self._close()
        elif k in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3):
            self._set_mode(int(k) - int(Qt.Key.Key_1))
        else:
            super().keyPressEvent(e)

    def _set_mode(self, mode):
        """切换观测模式：值立即生效，绘制层用一次短促的扫描淡入衔接。"""
        try:
            i = max(0, min(len(self.MODES) - 1, int(mode)))
        except Exception:
            return
        if i == getattr(self, "_mode", -1):
            return
        self._mode = i
        self._mode_switched_at = time.time()
        self.update()

    # ---------- 投影 ----------
    def _view_rect(self):
        W, H = self.width(), self.height()
        return QRectF(322, 46, max(200, W - 644), max(160, H - 316))

    def _center(self):
        r = self._view_rect()
        return QPointF(r.center().x() + self._pan.x(),
                       r.center().y() + self._pan.y())

    def _scale(self):
        r = self._view_rect()
        return min(r.width(), r.height()) * 0.42

    @staticmethod
    def _rotate(p, yaw, pitch=0.0):
        x, y, z = p
        cy, sy = math.cos(yaw), math.sin(yaw)
        x1 = x * cy - z * sy
        z1 = x * sy + z * cy
        cp, sp = math.cos(pitch), math.sin(pitch)
        y2 = y * cp - z1 * sp
        z2 = y * sp + z1 * cp
        return (x1, y2, z2)

    @staticmethod
    def _project(p, cx, cy, s):
        x, y, z = p
        f = 1.0 / (1.0 + z * 0.24)
        return QPointF(cx + x * s * f, cy - y * s * f), z

    def _device_screen(self):
        cx, cy = self._center().x(), self._center().y()
        s = self._scale()
        out = []
        n = max(1, len(self._devices))
        golden = math.pi * (3.0 - math.sqrt(5.0))
        for i, dev in enumerate(self._devices):
            y = 1.0 - (i / max(1, n - 1)) * 2.0 if n > 1 else 0.0
            r = math.sqrt(max(0.0, 1.0 - y * y))
            th = golden * i
            p3 = (math.cos(th) * r * 1.10, y * 1.10, math.sin(th) * r * 1.10)
            sp, z = self._project(self._rotate(p3, self._spin, self._tilt), cx, cy, s)
            out.append((dev, sp, z))
        return out

    def _hit(self, pos):
        best, dist = -1, 20.0
        for i, (_d, sp, _z) in enumerate(self._device_screen()):
            dd = math.hypot(pos.x() - sp.x(), pos.y() - sp.y())
            if dd < dist:
                best, dist = i, dd
        return best

    def mouseMoveEvent(self, e):
        if self._drag_mode == "rot" and self._drag_last is not None:
            d = e.position() - self._drag_last
            self._drag_last = e.position()
            self._spin += d.x() * 0.006
            self._tilt += d.y() * 0.005
            self._vel_spin = d.x() * 0.006
            self._vel_tilt = d.y() * 0.005
            self.update()
            return
        if self._drag_mode == "pan" and self._drag_last is not None:
            d = e.position() - self._drag_last
            self._drag_last = e.position()
            self._pan += d
            self.update()
            return
        pos = e.position()
        h = self._hit(pos)
        clickable = h >= 0
        if not clickable:
            try:
                clickable = (any(r.contains(pos) for _i, r in self._tab_rects())
                             or any(r.contains(pos) for r, _i in self._scene_hits)
                             or any(r.contains(pos) for r, _i in self._panel_mode_hits)
                             or any(r.contains(pos) for r, _i in self._event_hits)
                             or any(r.contains(pos) for r, _i in self._device_rows))
            except Exception:
                clickable = False
        want = (Qt.CursorShape.PointingHandCursor if clickable
                else Qt.CursorShape.OpenHandCursor)
        if self.cursor().shape() != want:
            self.setCursor(want)
        if h != self._hover:
            self._hover = h
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position()
            for i, r in self._tab_rects():
                if r.contains(pos):
                    self._set_mode(i)
                    return
            for rect, mode in self._panel_mode_hits:
                if rect.contains(pos):
                    self._set_mode(mode)
                    return
            for rect, idx in self._event_hits:
                if rect.contains(pos):
                    _evs = list(self._data.get("events") or [])
                    if _evs and 0 <= idx < len(_evs):
                        _e = _evs[idx]
                        self._note = "EVENT %s  %s  %s" % (
                            str(_e.get("kind") or "").upper()[:7],
                            str(_e.get("title") or "")[:14],
                            "OK" if _e.get("ok") else "FAIL")
                        self._note_t = time.time()
                    elif 0 <= idx < len(self._devices):
                        self._selected = idx
                    self.update()
                    return
            for rect, idx in self._scene_hits:
                if rect.contains(pos):
                    self._selected_scene = idx
                    names = list(self._data.get("scene_names") or [])
                    if names:
                        names = ([n for n in names if not self._is_sample(n)]
                                 + [n for n in names if self._is_sample(n)])
                    nm = names[idx] if idx < len(names) else "场景 %02d" % (idx + 1)
                    self._note = "SCENE %s   %s   READ-ONLY" % (
                        str(nm)[:12],
                        "SAMPLE" if self._is_sample(nm) else "ARMED")
                    self._note_t = time.time()
                    self.update()
                    return
            for rect, idx in self._device_rows:
                if rect.contains(pos):
                    if 0 <= idx < len(self._devices):
                        self._selected = idx
                        self.update()
                    return
            h = self._hit(e.position())
            if h >= 0:
                self._selected = h
                self.update()
                return
            self._drag_mode = "rot"
            self._drag_last = e.position()
            self._vel_spin = self._vel_tilt = 0.0
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif e.button() == Qt.MouseButton.RightButton:
            self._drag_mode = "pan"
            self._drag_last = e.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseReleaseEvent(self, e):
        self._drag_mode = None
        self._drag_last = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        self._zoom = 1.0
        self._tilt = 0.16
        self._spin = 0.0
        self._pan = QPointF(0, 0)
        self._vel_spin = self._vel_tilt = 0.0
        self.update()

    def wheelEvent(self, e):
        old = self._zoom
        delta = e.angleDelta().y()
        self._zoom = max(0.40, min(3.0, self._zoom * (1.0016 ** delta)))
        if abs(self._zoom - old) > 1e-4:
            self.update()
        e.accept()

    # ---------- 绘制工具 ----------
    def _panel(self, p, r, title="", accent=GREEN):
        p.setPen(QPen(BORDER, 1))
        p.setBrush(PANEL)
        p.drawPath(_chamfer(r.x(), r.y(), r.width(), r.height()))
        if title:
            p.setPen(QPen(accent, 1))
            p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            p.drawText(QPointF(r.x() + 10, r.y() + 16), title)
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 60), 1))
            p.drawLine(QPointF(r.x() + 10, r.y() + 22),
                       QPointF(r.right() - 10, r.y() + 22))

    def _label(self, p, x, y, text, color=TEXT_DIM, size=8, bold=False):
        p.setPen(QPen(color))
        f = QFont("Consolas", size)
        if bold:
            f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        p.drawText(QPointF(x, y), text)

    def _wave(self, p, r, vals, color=GREEN, fill=False, grid=True):
        if grid:
            p.setPen(QPen(QColor(40, 70, 52, 120), 1))
            for i in range(1, 4):
                yy = r.y() + r.height() * i / 4.0
                p.drawLine(QPointF(r.x(), yy), QPointF(r.right(), yy))
        if len(vals) < 2:
            return
        vmin = min(vals)
        vmax = max(vals)
        span = vmax - vmin
        if span < 1e-6:
            # 平线画在中线，别贴着底边像没有数据
            yy = r.y() + r.height() / 2.0
            p.setPen(QPen(color, 1.4))
            p.drawLine(QPointF(r.x(), yy), QPointF(r.right(), yy))
            return
        path = QPainterPath()
        for i, v in enumerate(vals):
            x = r.x() + (i / max(1, len(vals) - 1)) * r.width()
            y = r.bottom() - ((v - vmin) / span) * r.height()
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        if fill:
            base_v = 0.0 if vmin <= 0.0 <= vmax else vmin
            base_y = r.bottom() - ((base_v - vmin) / span) * r.height()
            fp = QPainterPath(path)
            fp.lineTo(r.right(), base_y)
            fp.lineTo(r.left(), base_y)
            fp.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color.red(), color.green(), color.blue(), 30))
            p.drawPath(fp)
        p.setPen(QPen(color, 1.4))
        p.drawPath(path)

    def _bar(self, p, x, y, w, h, ratio, color=GREEN):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(30, 50, 38))
        p.drawRect(QRectF(x, y, w, h))
        p.setBrush(QColor(color.red(), color.green(), color.blue(), 210))
        p.drawRect(QRectF(x, y, max(0, w * max(0.0, min(1.0, ratio))), h))

    def _has_power(self):
        v = self._data.get("has_power")
        if v is None:
            return self._data.get("watt") is not None
        return bool(v)

    def _has_climate(self):
        t = self._data.get("has_temp")
        h = self._data.get("has_hum")
        if t is None and h is None:
            return (self._data.get("temp") is not None
                    or self._data.get("hum") is not None)
        return bool(t) or bool(h)

    def _real_scene_count(self):
        names = self._data.get("scene_names") or []
        if names:
            return sum(1 for n in names if not str(n).startswith("示例"))
        return int(self._data.get("scenes") or 0)

    def _is_sample(self, name):
        return str(name or "").startswith("示例")

    # ---------- 顶部 ----------
    def _dpr(self):
        try:
            return max(1.0, float(self.devicePixelRatioF()))
        except Exception:
            return 1.0

    def _top_geom(self):
        W = self.width()
        compact = W < 1460
        very = W < 1200
        step = 55 if very else (62 if compact else 72)
        tab_w = 92
        ex_w = getattr(self._exit, "width", lambda: 176)()
        if compact:
            exit_x = max(360, W - ex_w - 12)
            tabs_x = max(360, exit_x - tab_w * 3 - 12)
        else:
            tabs_x = 360 + step * 6 + 12
            exit_x = max(W - 424, tabs_x + tab_w * 3 + 12)
            exit_x = min(exit_x, W - ex_w - 12)
        return compact, step, tabs_x, tab_w, exit_x

    def _tab_rects(self):
        _c, _s, tx, tw, _ex = self._top_geom()
        return [(i, QRectF(tx + i * tw - 6, 8, tw - 4, 26))
                for i in range(len(self.MODES))]

    def _paint_top(self, p, W, H, intro):
        if intro < 0.2:
            return
        p.fillRect(QRectF(0, 0, W, 40), QColor(6, 11, 8, 245))
        p.setPen(QPen(BORDER, 1))
        p.drawLine(QPointF(0, 40), QPointF(W, 40))
        p.setPen(QPen(GREEN))
        p.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
        p.drawText(QPointF(16, 26), "JIAMI // OBSERVATION")
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(262, 26), "全屋观测")
        # 计数器
        online = int(self._data.get("online") or 0)
        devices = int(self._data.get("devices") or 0)
        scenes = self._real_scene_count()
        rooms = int(self._data.get("rooms") or 0)
        sensors = int(self._data.get("sensors") or 0)
        groups = int(self._data.get("groups") or 0)
        items = (("设备", devices, TEXT_HI), ("在线", online, GREEN),
                 ("离线", max(0, devices - online), RED if devices > online else TEXT),
                 ("场景", scenes, BLUE), ("联动", groups, GREEN),
                 ("房间", rooms, TEXT))
        compact, step, tabs_x, tab_w, exit_x = self._top_geom()
        if W < 1024:
            items = ()
        elif W < 1200:
            items = items[:3]
        x = 360
        for label, val, col in items:
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(x, 15), label)
            p.setPen(QPen(col))
            p.setFont(QFont("Consolas", 15, QFont.Weight.Bold))
            p.drawText(QPointF(x, 33), "%d" % int(val))
            p.setPen(QPen(BORDER, 1))
            p.drawLine(QPointF(x + step - 16, 10), QPointF(x + step - 16, 34))
            x += step
        # 模式
        p.setFont(QFont("Consolas", 8))
        mx = tabs_x
        for i, label in enumerate(self.MODES):
            active = i == self._mode
            p.setPen(QPen(GREEN if active else TEXT_DIM))
            if active:
                p.setBrush(QColor(20, 40, 28))
                p.setPen(QPen(GREEN, 1))
                p.drawRoundedRect(QRectF(mx - 6, 10, tab_w - 8, 22), 3, 3)
                p.setPen(QPen(GREEN))
            p.drawText(QPointF(mx + 2, 26), label)
            mx += tab_w


    # ---------- 左：设备 ----------
    def _paint_left(self, p, W, H, intro):
        if intro < 0.25:
            return
        r = QRectF(0, 40, 322, H - 316)
        self._panel(p, r, "DEVICE REGISTRY / 设备台账", GREEN)
        p.setFont(QFont("Consolas", 8))
        p.setPen(QPen(TEXT_DIM))
        p.drawText(QPointF(r.x() + 10, r.y() + 40), "#  NAME        LINK  TEMP   LOAD")
        y0 = r.y() + 58
        lh = 20
        max_rows = int((r.height() - 70) / lh)
        sel = self._selected
        self._device_rows = []
        for i, d in enumerate(self._devices[:max_rows]):
            y = y0 + i * lh
            self._device_rows.append((QRectF(r.x() + 4, y - 14,
                                             r.width() - 8, lh - 2), i))
            if i == sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(40, 80, 56, 120))
                p.drawRect(QRectF(r.x() + 4, y - 14, r.width() - 8, lh - 2))
            on = bool(d.get("online"))
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 10, y), "%02d" % (i + 1))
            p.setPen(QPen(TEXT_HI if i == sel else TEXT))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            nm = str(d.get("name") or "--")[:10]
            p.drawText(QPointF(r.x() + 40, y), nm)
            p.setPen(QPen(GREEN if on else RED))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 184, y), "ON" if on else "OFF")
            p.setPen(QPen(TEXT if on else TEXT_DIM))
            try:
                _t = "--" if d.get("temp") is None else "%.1f" % float(d["temp"])
            except Exception:
                _t = "--"
            try:
                _w = "--" if d.get("watt") is None else "%.0fW" % float(d["watt"])
            except Exception:
                _w = "--"
            p.drawText(QPointF(r.x() + 230, y), _t[:5])
            p.drawText(QPointF(r.x() + 272, y), _w[:5])
        if len(self._devices) > max_rows:
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 10, r.bottom() - 12),
                       "... +%d 台未显示" % (len(self._devices) - max_rows))
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 7))
        p.drawText(QPointF(r.x() + 10, r.bottom() - 28),
                   "NODES %d / ALL %d   SCAN %04d"
                   % (len(self._devices), int(self._data.get("devices") or 0),
                      self._tickn))

    # ---------- 右：场景/房间 ----------
    def _paint_right(self, p, W, H, intro):
        if intro < 0.25:
            return
        r = QRectF(W - 322, 40, 322, H - 316)
        self._panel(p, r, "SCENE / GROUP / ROOM", BLUE)
        scenes = self._real_scene_count()
        groups = int(self._data.get("groups") or 0)
        rooms = int(self._data.get("rooms") or 0)
        if self._mode != 0:
            self._paint_mode_right(p, r, scenes, groups, rooms)
            return
        names = list(self._data.get("scene_names") or [])
        if names:
            names = ([n for n in names if not self._is_sample(n)]
                     + [n for n in names if self._is_sample(n)])
        y = r.y() + 40

        # 场景
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 10, y), "SCENES / 场景  (%d)" % scenes)
        y += 20
        n = min(5 if r.height() >= 560 else 3, len(names))
        self._scene_hits = []
        if not names:
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, y + 6), "NO SCENES / 暂无场景")
            y += 23
        for i in range(n):
            nm = names[i]
            self._scene_hits.append((QRectF(r.x() + 6, y - 8,
                                            r.width() - 12, 22), i))
            if i == getattr(self, "_selected_scene", -1):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(60, 120, 80, 90))
                p.drawRect(QRectF(r.x() + 6, y - 13, r.width() - 12, 22))
            sample = self._is_sample(nm)
            p.setPen(QPen(TEXT_DIM if sample else TEXT))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, y + 6), str(nm)[:12])
            p.setPen(QPen(TEXT_DIM if sample else GREEN))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 176, y + 6),
                       "SAMPLE" if sample else "ARMED")
            self._bar(p, r.x() + 232, y - 4, 72, 8,
                      0.08 if sample else 1.0,
                      TEXT_DIM if sample else GREEN)
            y += 23

        # 联动组
        y += 10
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 10, y), "LINK GROUPS / 联动组  (%d)" % groups)
        y += 20
        if groups <= 0:
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, y + 6), "NO GROUPS / 暂无联动")
            y += 23
        _lns = [x for x in (getattr(self, "_links", []) or [])
                if isinstance(x, dict)]
        for i in range(min(4 if r.height() >= 560 else 2, max(0, groups))):
            _ln = _lns[i] if i < len(_lns) else {}
            _lname = str(_ln.get("name") or ("联动组 %02d" % (i + 1)))[:10]
            try:
                _lcnt = int(_ln.get("count") or 0)
            except Exception:
                _lcnt = 0
            p.setPen(QPen(TEXT))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, y + 6), _lname)
            p.setPen(QPen(GREEN))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 176, y + 6),
                       ("%d 台 · ACTIVE" % _lcnt) if _lcnt else "ACTIVE")
            y += 23

        # 房间矩阵：不只给一个数字，显示每个真实房间的在线/总数与用电负载。
        _rs = [x for x in (getattr(self, "_room_stats", []) or [])
               if isinstance(x, dict)]
        y += 10
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 10, y), "ROOM MATRIX / 房间矩阵  (%d)" % rooms)
        y += 18
        if _rs:
            _max_rooms = 4 if r.height() >= 600 else 2
            for _rm in _rs[:_max_rooms]:
                if y > r.bottom() - 94:
                    break
                _nm = str(_rm.get("name") or "未分组")[:10]
                try:
                    _cnt = max(0, int(_rm.get("count") or 0))
                    _onl = max(0, min(_cnt, int(_rm.get("online") or 0)))
                    _rw = float(_rm.get("watt") or 0.0)
                except Exception:
                    _cnt, _onl, _rw = 0, 0, 0.0
                p.setPen(QPen(TEXT))
                p.setFont(QFont("Microsoft YaHei UI", 9))
                p.drawText(QPointF(r.x() + 14, y + 6), _nm)
                _ratio = (_onl / _cnt) if _cnt else 0.0
                self._bar(p, r.x() + 140, y - 3, max(48, int(r.width()) - 230),
                          7, _ratio, GREEN if _onl else RED)
                p.setPen(QPen(GREEN if _onl else RED))
                p.setFont(QFont("Consolas", 8))
                p.drawText(QPointF(r.x() + 244, y + 6), "%d/%d" % (_onl, _cnt))
                if _rw > 0.5:
                    p.setPen(QPen(TEXT_DIM))
                    p.setFont(QFont("Consolas", 7))
                    p.drawText(QPointF(r.x() + 286, y + 6), "%.0fW" % _rw)
                y += 22
        else:
            p.setPen(QPen(TEXT_HI))
            p.setFont(QFont("Consolas", 16, QFont.Weight.Bold))
            p.drawText(QPointF(r.x() + 14, y + 8), "%d" % rooms)
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 58, y + 8), "间 · 暂无房间节点明细")
            y += 24

        # 告警：只使用真实离线/低电量数据，不再画“LINK 12ms / MAP 97%”这类假遥测。
        offline = max(0, int(self._data.get("devices") or 0)
                      - int(self._data.get("online") or 0))
        p.setPen(QPen(RED if offline else GREEN))
        p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 10, r.bottom() - 40),
                   "ALERT  %02d  %s" % (offline, "OFFLINE" if offline else "NOMINAL"))
        _alerts = [a for a in (getattr(self, "_alerts", []) or [])
                   if isinstance(a, dict)]
        if _alerts:
            _a0 = _alerts[0]
            p.setPen(QPen(RED if _a0.get("level") == "bad" else AMBER))
            _line = "! %s  %s" % (str(_a0.get("name") or "")[:10],
                                  str(_a0.get("reason") or "")[:10])
        elif int(getattr(self, "_schedule_count", 0) or 0) > 0:
            p.setPen(QPen(BLUE))
            _line = "NEXT  %s  ·  %d 项定时" % (
                (getattr(self, "_schedule_next", "") or "--")[:10],
                int(getattr(self, "_schedule_count", 0) or 0))
        else:
            p.setPen(QPen(TEXT_DIM))
            _line = "TYPES %02d   SENSORS %02d   TIMELINE LOCAL" % (
                len(getattr(self, "_type_stats", []) or []),
                int(self._data.get("sensors") or 0))
        p.setFont(QFont("Consolas", 7))
        p.drawText(QPointF(r.x() + 10, r.bottom() - 20), _line)

    # ---------- 中央 ----------
    def _paint_viewport_frame(self, p, W, H, intro):
        r = self._view_rect()
        if intro < 0.1:
            return
        p.setPen(QPen(BORDER, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(_chamfer(r.x(), r.y(), r.width(), r.height(), 16))
        p.setPen(QPen(GREEN))
        p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 16, r.y() + 18), "NODE FIELD / 全屋节点场")
        if r.width() > 620:
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 7))
            p.drawText(QPointF(r.right() - 268, r.y() + 18),
                       "拖拽旋转 · 滚轮缩放 · 右键平移 · 双击复位")
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(r.x() + 16, r.y() + 56), "LINK    --")

    def _paint_viewport_content(self, p, W, H, intro):
        r = self._view_rect()
        if intro < 0.1:
            return
        p.save()
        p.setClipRect(r.adjusted(1, 1, -1, -1))
        if self._grid_pix is not None:
            p.drawPixmap(int(r.x()), int(r.y()), self._grid_pix)
        if self._mode == 0:
            self._paint_network(p, r, intro)
            self._paint_devices(p, r, intro)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(110, 235, 150, 52), 1, Qt.PenStyle.DashLine))
            rr = self._scale() * 1.16
            p.drawEllipse(self._center(), rr, rr)
            p.setPen(QPen(QColor(110, 235, 150, 22), 1))
            p.drawEllipse(self._center(), rr * 1.28, rr * 1.28)
        else:
            self._paint_mode_view(p, r, intro)
        p.restore()
        # 选中详情卡（仅空间模式有节点可选）
        if self._mode == 0 and 0 <= self._selected < len(self._devices):
            d = self._devices[self._selected]
            cr = QRectF(r.x() + 14, r.bottom() - 116, 260, 100)
            p.setPen(QPen(QColor(70, 140, 100, 200), 1))
            p.setBrush(QColor(6, 14, 10, 235))
            p.drawRoundedRect(cr, 4, 4)
            p.setPen(QPen(TEXT_HI))
            p.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
            p.drawText(QPointF(cr.x() + 12, cr.y() + 22),
                       str(d.get("name") or "--")[:16])
            p.setPen(QPen(GREEN if d.get("online") else RED))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(cr.x() + 12, cr.y() + 40),
                       "ONLINE" if d.get("online") else "OFFLINE")
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(cr.x() + 84, cr.y() + 40),
                       self.KIND_CN.get(str(d.get("kind") or ""),
                                        str(d.get("kind") or "设备")))
            t = "--" if d.get("temp") is None else "%.1f°C" % float(d["temp"])
            h = "--" if d.get("hum") is None else "%.0f%%" % float(d["hum"])
            w = "--" if d.get("watt") is None else "%.0fW" % float(d["watt"])
            p.setPen(QPen(TEXT))
            p.drawText(QPointF(cr.x() + 12, cr.y() + 60),
                       "TEMP %s   HUM %s   LOAD %s" % (t, h, w))
            _extra = []
            try:
                if d.get("battery") is not None:
                    _extra.append("BATT %.0f%%" % float(d["battery"]))
            except Exception:
                pass
            try:
                if d.get("brightness") is not None:
                    _extra.append("BRIGHT %.0f%%" % float(d["brightness"]))
            except Exception:
                pass
            try:
                if d.get("position") is not None:
                    _extra.append("POS %.0f%%" % float(d["position"]))
            except Exception:
                pass
            if _extra:
                p.setPen(QPen(TEXT_DIM))
                p.drawText(QPointF(cr.x() + 12, cr.y() + 77),
                           "   ".join(_extra[:3]))
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 7))
            p.drawText(QPointF(cr.x() + 12, cr.y() + 93), "READ ONLY / 不提供控制")

    def _paint_mode_view(self, p, r, intro):
        """能源/环境模式的中央大图，不再复用空间节点球。"""
        if self._mode == 1:
            watt = self._data.get("watt")
            vals = self._power_hist if len(self._power_hist) > 1 else (
                [float(watt)] if watt is not None else [])
            color, title = AMBER, "ENERGY / 能源"
            big = "--" if watt is None else "%.0f" % float(watt)
            unit = "W"
            _energy = self._data.get("energy")
            stats = ("AVG --   PEAK --   TODAY --" if not vals
                     else "AVG %.1fW   PEAK %.1fW   TODAY %s" % (
                         sum(vals) / len(vals), max(vals),
                         "--" if _energy is None
                         else "%.2fkWh" % float(_energy)))
        else:
            temp = self._data.get("temp")
            hum = self._data.get("hum")
            if temp is not None:
                vals = self._temp_hist if len(self._temp_hist) > 1 else [float(temp)]
                big = "%.1f" % float(temp)
                unit = "°C"
            elif hum is not None:
                vals = self._hum_hist if len(self._hum_hist) > 1 else [float(hum)]
                big = "%.0f" % float(hum)
                unit = "%"
            else:
                vals = []
                big = "--"
                unit = ""
            color, title = BLUE, "CLIMATE / 环境"
            stats = "温度 %s   湿度 %s   SENSORS %d" % (
                "--" if temp is None else "%.1f°C" % float(temp),
                "--" if hum is None else "%.0f%%" % float(hum),
                int(self._data.get("sensors") or 0))
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 40, r.y() + 86), title)
        p.setPen(QPen(color))
        p.setFont(QFont("Consolas", 56, QFont.Weight.Thin))
        p.drawText(QPointF(r.x() + 38, r.y() + 158), big)
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 12))
        _fm = QFontMetrics(QFont("Consolas", 56))
        p.drawText(QPointF(r.x() + 38 + _fm.horizontalAdvance(big) + 16,
                           r.y() + 158), unit)
        chart = QRectF(r.x() + 40, r.y() + 190,
                       max(80.0, r.width() - 80), max(80.0, r.height() - 270))
        if vals:
            self._wave(p, chart, vals, color, fill=(self._mode == 1))
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 9))
        p.drawText(QPointF(r.x() + 40, r.bottom() - 44), stats)

    def _paint_network(self, p, r, intro):
        cx, cy = self._center().x(), self._center().y()
        s = self._scale() * _ease_out(intro)
        if s < 2:
            return
        proj = []
        for i, pt in enumerate(self._particles):
            sway = 0.028 * math.sin(self._phase * 1.35 + i * 0.37)
            sway2 = 0.020 * math.cos(self._phase * 1.05 + i * 0.21)
            p3 = (pt[0] + sway, pt[1] + sway2, pt[2] + sway * 0.5)
            sp, z = self._project(self._rotate(p3, self._spin, self._tilt), cx, cy, s)
            proj.append((sp, z))
        bands = [[], [], []]
        for i, j in self._edges:
            pi, zi = proj[i]
            pj, zj = proj[j]
            z = (zi + zj) * 0.5
            band = 0 if z < -0.28 else (1 if z < 0.28 else 2)
            bands[band].append(QLineF(pi, pj))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for band, lines in enumerate(bands):
            if not lines:
                continue
            alpha = int((20 if band == 0 else (36 if band == 1 else 54)) * intro)
            p.setPen(QPen(QColor(95, 210, 158, alpha), 1))
            p.drawLines(lines)
        groups = [[], [], [], []]
        for sp, z in proj:
            g = 0 if z < -0.38 else (1 if z < 0.0 else (2 if z < 0.38 else 3))
            groups[g].append(sp)
        alphas = (50, 90, 140, 205)
        for g, pts in enumerate(groups):
            if not pts:
                continue
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(150, 240, 190, int(alphas[g] * intro)))
            p.drawPoints(pts)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # 中心扩散光波
        for k in range(3):
            t = (self._phase * 0.22 + k / 3.0) % 1.0
            pr = t * s * 1.15
            pa = int(60 * (1 - t) * intro)
            if pa > 0:
                p.setPen(QPen(QColor(120, 240, 170, pa), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy), pr, pr)
        # 扫描竖线
        sx = cx + math.sin(self._phase * 0.55) * s * 0.9
        sg = QLinearGradient(sx - 10, 0, sx + 10, 0)
        sg.setColorAt(0.0, QColor(120, 255, 170, 0))
        sg.setColorAt(0.5, QColor(120, 255, 170, int(26 * intro)))
        sg.setColorAt(1.0, QColor(120, 255, 170, 0))
        p.fillRect(QRectF(sx - 10, r.y(), 20, r.height()), sg)
        # 沿边流动的能量
        for idx, ph, _spd in self._pulses:
            i, j = self._edges[idx]
            pi, zi = proj[i]
            pj, zj = proj[j]
            x = pi.x() + (pj.x() - pi.x()) * ph
            y = pi.y() + (pj.y() - pi.y()) * ph
            z = zi + (zj - zi) * ph
            a = int(210 * intro * (0.35 + 0.65 * (1.0 - min(1.0, abs(z)))))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(120, 240, 170, a // 5))
            p.drawEllipse(QPointF(x, y), 3.6, 3.6)
            p.setBrush(QColor(210, 255, 225, a))
            p.drawEllipse(QPointF(x, y), 1.4, 1.4)

    def _paint_devices(self, p, r, intro):
        if intro < 0.45:
            return
        di = min(1.0, (intro - 0.45) / 0.3)
        cx, cy = self._center().x(), self._center().y()
        for i, (dev, sp, z) in enumerate(self._device_screen()):
            on = bool(dev.get("online"))
            sel = i == self._selected
            col = GREEN if on else QColor(120, 100, 100)
            if sel:
                col = TEXT_HI
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(),
                                int(26 * di)), 1))
            p.drawLine(QPointF(cx, cy), sp)
            if on or sel:
                gl = QRadialGradient(sp, 12)
                gl.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(),
                                          int(100 * di)))
                gl.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(gl)
                p.drawEllipse(sp, 12, 12)
            p.setBrush(col)
            p.setPen(QPen(QColor(220, 255, 230, int(220 * di)) if sel
                          else QColor(col.red(), col.green(), col.blue(),
                                       int(150 * di)), 1))
            rr = 3.4 if on else 2.4
            p.drawEllipse(sp, rr, rr)
            if sel:
                p.setBrush(Qt.BrushStyle.NoBrush)
                pulse = (self._phase * 1.1) % 1.0
                p.setPen(QPen(QColor(200, 255, 220, int(120 * (1 - pulse) * di)), 1))
                pr = rr + 6 + pulse * 16
                p.drawEllipse(sp, pr, pr)

    # ---------- 底部四块 ----------
    def _paint_bottom(self, p, W, H, intro):
        if intro < 0.35:
            return
        y0 = H - 270
        cw = W / 4.0
        self._panel_mode_hits = []
        self._event_hits = []
        # 1 设备状态
        self._draw_device_status(p, QRectF(8, y0, cw - 14, 262))
        # 2/3 随模式切换
        r2 = QRectF(cw + 4, y0, cw - 14, 262)
        r3 = QRectF(cw * 2 + 4, y0, cw - 14, 262)
        if self._mode == 1:
            self._draw_power(p, r2)
            self._draw_top_loads(p, r3)
        elif self._mode == 2:
            self._draw_metric(p, r2, "TEMPERATURE / 温度",
                              self._temp_hist, self._data.get("temp"),
                              "°C", BLUE)
            self._draw_metric(p, r3, "HUMIDITY / 湿度",
                              self._hum_hist, self._data.get("hum"),
                              "%", GREEN)
        else:
            if self._has_power():
                self._draw_power(p, r2)
            else:
                self._draw_online(p, r2)
            if self._has_climate():
                self._draw_climate(p, r3)
            else:
                self._draw_space(p, r3)
        # 4 事件
        self._draw_events(p, QRectF(cw * 3 + 4, y0, cw - 14, 262), W, H)

    def _draw_device_status(self, p, r):
        self._panel(p, r, "DEVICE STATUS / 设备状态", GREEN)
        online = int(self._data.get("online") or 0)
        devices = int(self._data.get("devices") or 0)
        offline = max(0, devices - online)
        for i, (lab, val, col) in enumerate((
                ("TOTAL", devices, TEXT_HI), ("ONLINE", online, GREEN),
                ("OFFLINE", offline, RED if offline else TEXT))):
            x = r.x() + 14 + i * (r.width() - 28) / 3.0
            self._label(p, x, r.y() + 48, lab, TEXT_DIM, 8)
            p.setPen(QPen(col))
            p.setFont(QFont("Consolas", 22, QFont.Weight.Bold))
            p.drawText(QPointF(x, r.y() + 78), "%d" % val)
        ratio = online / max(1, devices)
        self._bar(p, r.x() + 14, r.y() + 96, r.width() - 28, 14, ratio, GREEN)
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(r.x() + 14, r.y() + 130),
                   "在线率 %.0f%%   告警 %d 台" % (ratio * 100, offline))
        p.setPen(QPen(RED if offline else TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(r.x() + 14, r.y() + 152),
                   "NO DEVICES / 暂无设备" if devices <= 0
                   else ("OFFLINE NODES" if offline else "ALL NODES ONLINE"))
        off = [d.get("name") for d in self._devices if not d.get("online")][:5]
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Microsoft YaHei UI", 8))
        for i, nm in enumerate(off):
            p.drawText(QPointF(r.x() + 14, r.y() + 172 + i * 17),
                       "· %s" % str(nm)[:12])
        # 宽屏时右侧补一列真实品类构成（在线/总数），窄屏自动隐藏避免重叠。
        _ts = [x for x in (getattr(self, "_type_stats", []) or [])
               if isinstance(x, dict)]
        if _ts and r.width() >= 330:
            _tx = r.x() + r.width() * 0.56
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            p.drawText(QPointF(_tx, r.y() + 152), "TYPE MIX / 品类")
            p.setFont(QFont("Microsoft YaHei UI", 8))
            for i, _t in enumerate(_ts[:4]):
                try:
                    _txt = "%s  %d/%d" % (
                        str(_t.get("label") or "其他")[:5],
                        int(_t.get("online") or 0), int(_t.get("count") or 0))
                except Exception:
                    continue
                p.setPen(QPen(TEXT))
                p.drawText(QPointF(_tx, r.y() + 172 + i * 17), _txt)

    @staticmethod
    def _stats_line(vals, unit):
        if not vals:
            return "AVG --   PEAK --"
        return "AVG %.1f%s   PEAK %.1f%s" % (
            sum(vals) / len(vals), unit, max(vals), unit)

    def _draw_power(self, p, r):
        self._panel(p, r, "POWER / 功率", AMBER)
        self._panel_mode_hits.append((QRectF(r), 1))
        watt = self._data.get("watt")
        p.setPen(QPen(AMBER))
        p.setFont(QFont("Consolas", 26, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 14, r.y() + 62),
                   "--" if watt is None else "%.0f" % float(watt))
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 10))
        p.drawText(QPointF(r.x() + 92, r.y() + 62), "W")
        vals = (self._power_hist if len(self._power_hist) > 1
                else ([float(watt)] if watt is not None else []))
        if vals:
            self._wave(p, QRectF(r.x() + 14, r.y() + 80,
                                 r.width() - 28, 110), vals, AMBER, fill=True)
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(r.x() + 14, r.y() + 216),
                   self._stats_line(vals, "W"))
        p.drawText(QPointF(r.x() + 14, r.y() + 234),
                   "SAMPLES %03d   30Hz" % len(vals))

    def _draw_metric(self, p, r, title, hist, value, unit, color):
        self._panel(p, r, title, color)
        p.setPen(QPen(color))
        p.setFont(QFont("Consolas", 26, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 14, r.y() + 62),
                   "--" if value is None else
                   ("%.1f" % float(value) if unit == "°C" else
                    "%.0f" % float(value)))
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 10))
        p.drawText(QPointF(r.x() + 92, r.y() + 62), unit)
        vals = hist if len(hist) > 1 else (
            [float(value)] if value is not None else [])
        if vals:
            self._wave(p, QRectF(r.x() + 14, r.y() + 80,
                                 r.width() - 28, 110), vals, color)
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(r.x() + 14, r.y() + 216),
                   self._stats_line(vals, unit))

    def _draw_top_loads(self, p, r):
        self._panel(p, r, "TOP LOADS / 耗电排行", AMBER)
        top = [x for x in (self._data.get("top") or [])
               if x.get("watt") is not None]
        top.sort(key=lambda x: -float(x.get("watt") or 0))
        if not top:
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, r.y() + 62), "NO LOAD DATA / 暂无功率设备")
            return
        maxw = max(float(x.get("watt") or 0) for x in top) or 1.0
        y = r.y() + 50
        for it in top[:5]:
            w = float(it.get("watt") or 0)
            p.setPen(QPen(TEXT))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, y + 6),
                       str(it.get("name") or "")[:10])
            p.setPen(QPen(AMBER))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 214, y + 6), "%d W" % round(w))
            self._bar(p, r.x() + 14, y + 12,
                      max(40.0, r.width() - 42), 5, w / maxw, AMBER)
            y += 36

    def _draw_online(self, p, r):
        self._panel(p, r, "ONLINE TREND / 在线趋势", GREEN)
        self._panel_mode_hits.append((QRectF(r), 0))
        online = int(self._data.get("online") or 0)
        devices = int(self._data.get("devices") or 0)
        p.setPen(QPen(GREEN))
        p.setFont(QFont("Consolas", 26, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 14, r.y() + 62), "%d" % online)
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 10))
        p.drawText(QPointF(r.x() + 62, r.y() + 62), "/ %d" % devices)
        vals = (self._online_hist if len(self._online_hist) > 1
                else ([online] if devices > 0 else []))
        if vals:
            self._wave(p, QRectF(r.x() + 14, r.y() + 80,
                                 r.width() - 28, 110), vals, GREEN, fill=True)
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(r.x() + 14, r.y() + 216),
                   "AVG --   PEAK --" if not vals
                   else "AVG %.1f   PEAK %d" % (sum(vals) / len(vals), max(vals)))
        p.drawText(QPointF(r.x() + 14, r.y() + 234),
                   "未检测到功率设备 · 自动切换为在线趋势")

    def _draw_climate(self, p, r):
        self._panel(p, r, "CLIMATE / 环境", BLUE)
        self._panel_mode_hits.append((QRectF(r), 2))
        temp = self._data.get("temp")
        hum = self._data.get("hum")
        p.setPen(QPen(BLUE))
        p.setFont(QFont("Consolas", 26, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 14, r.y() + 62),
                   "--" if temp is None else "%.1f" % float(temp))
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 10))
        p.drawText(QPointF(r.x() + 100, r.y() + 62), "°C")
        p.setPen(QPen(TEXT_HI))
        p.setFont(QFont("Consolas", 18, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 170, r.y() + 62),
                   "--" if hum is None else "%.0f%%" % float(hum))
        if temp is not None:
            vals = self._temp_hist if len(self._temp_hist) > 1 else [float(temp)]
        elif hum is not None:
            vals = self._hum_hist if len(self._hum_hist) > 1 else [float(hum)]
        else:
            vals = [0.0]
        self._wave(p, QRectF(r.x() + 14, r.y() + 80,
                             r.width() - 28, 110), vals, BLUE)
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(r.x() + 14, r.y() + 216),
                   "温度 %s   湿度 %s"
                   % ("--" if temp is None else "%.1f°C" % float(temp),
                      "--" if hum is None else "%.0f%%" % float(hum)))
        p.drawText(QPointF(r.x() + 14, r.y() + 234),
                   "SENSOR NODES %d" % int(self._data.get("sensors") or 0))

    def _draw_space(self, p, r):
        self._panel(p, r, "ROOM / SCENE / 空间场景", BLUE)
        self._panel_mode_hits.append((QRectF(r), 0))
        rooms = int(self._data.get("rooms") or 0)
        scenes = self._real_scene_count()
        groups = int(self._data.get("groups") or 0)
        items = (("房间", rooms, BLUE), ("场景", scenes, GREEN),
                 ("联动组", groups, TEXT_HI))
        for i, (lab, val, col) in enumerate(items):
            x = r.x() + 14 + i * (r.width() - 28) / 3.0
            self._label(p, x, r.y() + 48, lab, TEXT_DIM, 8)
            p.setPen(QPen(col))
            p.setFont(QFont("Consolas", 22, QFont.Weight.Bold))
            p.drawText(QPointF(x, r.y() + 78), "%d" % val)
        names = list(self._data.get("scene_names") or [])
        if names:
            names = ([n for n in names if not self._is_sample(n)]
                     + [n for n in names if self._is_sample(n)])
        y = r.y() + 108
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 14, y), "SCENES")
        y += 20
        if not names:
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, y + 6), "NO SCENES / 暂无场景")
        for i in range(min(4, len(names))):
            nm = names[i]
            sample = self._is_sample(nm)
            p.setPen(QPen(TEXT_DIM if sample else TEXT))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, y + 6), str(nm)[:12])
            p.setPen(QPen(TEXT_DIM if sample else GREEN))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 176, y + 6),
                       "SAMPLE" if sample else "ARMED")
            self._bar(p, r.x() + 232, y - 4, 72, 8,
                      0.08 if sample else 1.0,
                      TEXT_DIM if sample else GREEN)
            y += 22
        if not (self._data.get("has_temp") or self._data.get("has_hum")):
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 14, r.bottom() - 14),
                       "未检测到温湿度传感器 · 自动切换为空间/场景")

    def _paint_mode_right(self, p, r, scenes, groups, rooms):
        self._scene_hits = []
        if self._mode == 1:
            self._panel(p, r, "ENERGY SUMMARY / 能源概览", AMBER)
            watt = self._data.get("watt")
            energy = self._data.get("energy")
            vals = self._power_hist or []
            rows = (
                ("实时功率", "--" if watt is None else "%.0f W" % float(watt)),
                ("今日用电", "--" if energy is None else "%.2f kWh" % float(energy)),
                ("平均功率", "--" if not vals
                 else "%.1f W" % (sum(vals) / len(vals))),
                ("峰值功率", "--" if not vals else "%.1f W" % max(vals)),
            )
            y = r.y() + 58
            for lab, val in rows:
                self._label(p, r.x() + 14, y, lab, TEXT_DIM, 8)
                p.setPen(QPen(TEXT_HI))
                p.setFont(QFont("Consolas", 17, QFont.Weight.Bold))
                p.drawText(QPointF(r.x() + 14, y + 24), val)
                y += 54
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            p.drawText(QPointF(r.x() + 14, y + 8), "TOP LOADS / 耗电排行")
            top = [x for x in (self._data.get("top") or [])
                   if x.get("watt") is not None]
            top.sort(key=lambda x: -float(x.get("watt") or 0))
            y += 26
            for it in top[:4]:
                p.setPen(QPen(TEXT))
                p.setFont(QFont("Microsoft YaHei UI", 9))
                p.drawText(QPointF(r.x() + 14, y + 6),
                           str(it.get("name") or "")[:12])
                p.setPen(QPen(AMBER))
                p.setFont(QFont("Consolas", 8))
                p.drawText(QPointF(r.x() + 238, y + 6),
                           "%d W" % round(float(it.get("watt") or 0)))
                y += 24
            # 按品类聚合当前功率（只汇总真实 watt），一眼看出哪类设备在耗电。
            _agg = {}
            for _d in self._devices:
                try:
                    _w = _d.get("watt")
                    if _w is None or float(_w) <= 0:
                        continue
                    _lbl = self.KIND_CN.get(str(_d.get("kind") or ""), "其他")
                    _agg[_lbl] = _agg.get(_lbl, 0.0) + float(_w)
                except Exception:
                    continue
            if _agg and y < r.bottom() - 80:
                p.setPen(QPen(TEXT_DIM))
                p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
                p.drawText(QPointF(r.x() + 14, y + 10), "LOAD BY TYPE / 品类负载")
                y += 26
                _mx = max(_agg.values()) or 1.0
                for _lbl, _w in sorted(_agg.items(), key=lambda kv: -kv[1])[:4]:
                    if y > r.bottom() - 28:
                        break
                    p.setPen(QPen(TEXT))
                    p.setFont(QFont("Microsoft YaHei UI", 9))
                    p.drawText(QPointF(r.x() + 14, y + 6), _lbl[:6])
                    self._bar(p, r.x() + 82, y - 3, max(40.0, r.width() - 182),
                              7, _w / _mx, AMBER)
                    p.setPen(QPen(AMBER))
                    p.setFont(QFont("Consolas", 8))
                    p.drawText(QPointF(r.x() + 238, y + 6), "%d W" % round(_w))
                    y += 22
            return
        self._panel(p, r, "CLIMATE SUMMARY / 环境概览", BLUE)
        temp = self._data.get("temp")
        hum = self._data.get("hum")
        rows = (
            ("温度", "--" if temp is None else "%.1f °C" % float(temp)),
            ("湿度", "--" if hum is None else "%.0f %%" % float(hum)),
            ("传感器", "%d 个" % int(self._data.get("sensors") or 0)),
        )
        y = r.y() + 58
        for lab, val in rows:
            self._label(p, r.x() + 14, y, lab, TEXT_DIM, 8)
            p.setPen(QPen(TEXT_HI))
            p.setFont(QFont("Consolas", 21, QFont.Weight.Bold))
            p.drawText(QPointF(r.x() + 14, y + 26), val)
            y += 58
        _comfort = "--"
        if temp is not None and hum is not None:
            _tv, _hv = float(temp), float(hum)
            if _tv >= 28:
                _comfort = "偏热"
            elif _tv <= 18:
                _comfort = "偏凉"
            elif _hv < 30:
                _comfort = "干燥"
            elif _hv > 70:
                _comfort = "偏湿"
            else:
                _comfort = "舒适"
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(r.x() + 14, y + 4),
                   "COMFORT  " + _comfort)
        y += 24
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(QPointF(r.x() + 14, y + 8), "SENSOR NODES / 传感器")
        y += 24
        for d in self._devices:
            if d.get("temp") is None and d.get("hum") is None:
                continue
            p.setPen(QPen(TEXT))
            p.setFont(QFont("Microsoft YaHei UI", 9))
            p.drawText(QPointF(r.x() + 14, y + 6),
                       str(d.get("name") or "")[:12])
            p.setPen(QPen(BLUE))
            p.setFont(QFont("Consolas", 8))
            t = "--" if d.get("temp") is None else "%.1f°" % float(d["temp"])
            h = "--" if d.get("hum") is None else "%.0f%%" % float(d["hum"])
            p.drawText(QPointF(r.x() + 210, y + 6), "%s %s" % (t, h))
            y += 22
            if y > r.bottom() - 24:
                break

    def _draw_events(self, p, r, W, H):
        self._panel(p, r, "EVENT LOG / 操作记录", GREEN)
        p.setFont(QFont("Consolas", 8))
        rows = []
        evs = list(self._data.get("events") or [])
        if evs:
            for e in evs[:11]:
                try:
                    t = time.strftime("%H:%M:%S",
                                      time.localtime(int(e.get("ts") or 0)))
                except Exception:
                    t = "--:--:--"
                nm = str(e.get("title") or e.get("detail") or "")[:9]
                st = "OK" if e.get("ok") else "FAIL"
                rows.append((t, nm, st))
        else:
            # 没有真实记录时不编时间：统一标 SNAP，表示这是当前状态快照
            for d in self._devices[:11]:
                st = "ONLINE" if d.get("online") else "OFFLINE"
                nm = str(d.get("name") or "")[:9]
                rows.append(("SNAP", nm, st))
        for i, (t, nm, st) in enumerate(rows):
            y = r.y() + 46 + i * 19
            self._event_hits.append((QRectF(r.x() + 6, y - 13,
                                            r.width() - 12, 19), i))
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(r.x() + 12, y), t)
            p.setPen(QPen(TEXT))
            p.setFont(QFont("Microsoft YaHei UI", 8))
            p.drawText(QPointF(r.x() + 92, y), nm)
            if r.width() >= 200:
                p.setPen(QPen(GREEN if st in ("ONLINE", "OK") else RED))
                p.setFont(QFont("Consolas", 8))
                _stx = (r.x() + 210 if r.width() >= 270
                        else r.right() - 46)
                p.drawText(QPointF(_stx, y), st)
        p.setPen(QPen(BORDER, 1))
        p.drawLine(QPointF(0, H - 8), QPointF(W, H - 8))
        p.setPen(QPen(TEXT_DIM))
        p.setFont(QFont("Consolas", 7))
        p.drawText(QPointF(10, H - 1),
                   "OBSERVATION TERMINAL  ·  READ-ONLY  ·  NO CONTROL PATH  ·  "
                   "SESSION %06X" % (self._tickn * 13 % 0xFFFFFF))

    def _ensure_caches(self, W, H):
        dpr = self._dpr()
        key = (W, H, dpr)
        if self._overlay_key != key:
            pix = QPixmap(max(1, int(W * dpr)), max(1, int(H * dpr)))
            pix.setDevicePixelRatio(dpr)
            pix.fill(Qt.GlobalColor.transparent)
            pp = QPainter(pix)
            pp.setPen(QPen(QColor(0, 0, 0, 26), 1))
            for y in range(0, H, 3):
                pp.drawLine(0, y, W, y)
            vg = QRadialGradient(QPointF(W / 2, H / 2), max(W, H) * 0.75)
            vg.setColorAt(0.0, QColor(0, 0, 0, 0))
            vg.setColorAt(0.80, QColor(0, 0, 0, 24))
            vg.setColorAt(1.0, QColor(0, 0, 0, 80))
            pp.fillRect(0, 0, W, H, vg)
            pp.end()
            self._overlay_pix = pix
            self._overlay_key = key
        if self._grid_key != key:
            r = self._view_rect()
            gw, gh = max(1, int(r.width())), max(1, int(r.height()))
            pix = QPixmap(max(1, int(gw * dpr)), max(1, int(gh * dpr)))
            pix.setDevicePixelRatio(dpr)
            pix.fill(Qt.GlobalColor.transparent)
            pp = QPainter(pix)
            pp.setPen(QPen(QColor(22, 42, 32, 110), 1))
            for gx in range(0, gw, 40):
                pp.drawLine(gx, 0, gx, gh)
            for gy in range(0, gh, 40):
                pp.drawLine(0, gy, gw, gy)
            pp.end()
            self._grid_pix = pix
            self._grid_key = key

    # ---------- 叠加 ----------
    def _paint_overlay(self, p, W, H, intro):
        if self._overlay_pix is not None:
            p.drawPixmap(0, 0, self._overlay_pix)

    def _paint_intro(self, p, W, H, intro):
        if intro >= 0.18:
            return
        a = int(255 * (1 - intro / 0.18))
        p.fillRect(self.rect(), QColor(4, 8, 6, a))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        W, H = self.width(), self.height()
        intro = self._intro
        self._ensure_caches(W, H)
        p.fillRect(self.rect(), BG)
        # 动态层：粒子网络 + 节点 + 瞄准环
        self._paint_viewport_content(p, W, H, intro)
        # 新用户没有设备时，不展示“看起来有节点”的装饰星座
        self._empty_hint = False
        if not self._devices and int(self._data.get("devices") or 0) == 0:
            self._empty_hint = True
            try:
                _vr = self._view_rect()
                p.fillRect(_vr, QColor(3, 8, 6, 208))
                p.setPen(QPen(QColor(120, 220, 170, 230)))
                p.setFont(QFont("Microsoft YaHei UI", 26, QFont.Weight.DemiBold))
                p.drawText(_vr, Qt.AlignmentFlag.AlignCenter,
                           "还没有设备\n\n在米家 App 添加设备后，再进入观测模式")
            except Exception:
                pass
        # 静态层：面板/文字/波形缓存，数据或秒变化才重建
        dpr = self._dpr()
        key = (W, H, dpr, self._data_version,
               int(intro * 20),
               int(self._zoom * 100),
               int(getattr(self, "_mode", 0)),
               int(getattr(self, "_selected", -1)),
               int(getattr(self, "_selected_scene", -1)))
        if self._ui_key != key or self._ui_pix is None:
            pix = QPixmap(max(1, int(W * dpr)), max(1, int(H * dpr)))
            pix.setDevicePixelRatio(dpr)
            pix.fill(Qt.GlobalColor.transparent)
            pp = QPainter(pix)
            pp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            self._paint_viewport_frame(pp, W, H, intro)
            self._paint_left(pp, W, H, intro)
            self._paint_right(pp, W, H, intro)
            self._paint_bottom(pp, W, H, intro)
            self._paint_top(pp, W, H, intro)
            self._paint_overlay(pp, W, H, intro)
            pp.end()
            self._ui_pix = pix
            self._ui_key = key
        p.drawPixmap(0, 0, self._ui_pix)
        # FPS 不进缓存：只重建这一行，避免每秒重建整张 UI 缓存
        try:
            _vr = self._view_rect()
            p.setPen(QPen(TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            _load = int(max(0, min(99, round((self._fps or 0) / 30.0 * 100))))
            p.drawText(QPointF(_vr.x() + 16, _vr.y() + 40),
                       "RENDER  %d%%" % _load)
            p.setFont(QFont("Consolas", 7))
            p.drawText(QPointF(_vr.right() - 246, _vr.bottom() - 14),
                       "ZOOM %3d%%   NODES %02d   FPS %d"
                       % (int(self._zoom * 100), len(self._devices),
                          int(self._fps or 0)))
        except Exception:
            pass
        # 时钟不进缓存：每秒重建整张 1920 文本缓存会稳定掉帧
        try:
            _c, _s, _tx, _tw, _ex = self._top_geom()
            live_x = _ex + getattr(self._exit, "width", lambda: 176)() + 16
            if live_x + 118 < W:
                p.setPen(QPen(RED))
                p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
                blink = math.sin(self._phase * 3.0) > 0
                p.drawText(QPointF(live_x, 26), "●" if blink else "○")
                p.setPen(QPen(TEXT))
                p.setFont(QFont("Consolas", 8))
                p.drawText(QPointF(live_x + 16, 26),
                           "LIVE  " + time.strftime("%H:%M:%S"))
        except Exception:
            pass
        # 点击场景后的即时提示（不进缓存，点完立刻出现）
        if self._note and time.time() - self._note_t < 5.0:
            _lr = QRectF(0, 40, 322, self.height() - 316)
            p.save()
            p.setClipRect(_lr)
            p.setPen(QPen(GREEN if "SAMPLE" not in self._note else TEXT_DIM))
            p.setFont(QFont("Consolas", 8))
            p.drawText(QPointF(_lr.x() + 10, _lr.bottom() - 52), self._note)
            p.restore()
        # 悬停提示
        if 0 <= self._hover < len(self._devices):
            d = self._devices[self._hover]
            pos = self.mapFromGlobal(QCursor.pos())
            txt = "%s   %s" % (str(d.get("name") or "--")[:16],
                               "ONLINE" if d.get("online") else "OFFLINE")
            _tf = QFont("Consolas", 8)
            tw = QFontMetrics(_tf).horizontalAdvance(txt) + 20
            tr = QRectF(pos.x() + 14, pos.y() - 30, tw, 24)
            if tr.right() > W - 8:
                tr.moveLeft(W - tr.width() - 8)
            if tr.top() < 4:
                tr.moveTop(4)
            p.setPen(QPen(QColor(90, 200, 140, 220), 1))
            p.setBrush(QColor(6, 14, 10, 238))
            p.drawRoundedRect(tr, 3, 3)
            p.setPen(QPen(GREEN if d.get("online") else RED))
            p.setFont(_tf)
            p.drawText(tr, Qt.AlignmentFlag.AlignCenter, txt)
        # 切换 SPACE / ENERGY / CLIMATE 时叠一层短促的扫描淡入，
        # 避免整屏信息硬切；只画一个半透明矩形，不重建缓存、不拖帧。
        try:
            _age = time.time() - float(getattr(self, "_mode_switched_at", 0.0) or 0.0)
            if 0.0 <= _age < 0.22:
                _u = 1.0 - _age / 0.22
                _a = int(150 * _u * _u)
                p.fillRect(self.rect(), QColor(4, 8, 6, _a))
                _sy = 40 + (H - 80) * (1.0 - _u)
                _sg = QLinearGradient(0, _sy - 22, 0, _sy + 22)
                _sg.setColorAt(0.0, QColor(110, 235, 150, 0))
                _sg.setColorAt(0.5, QColor(110, 235, 150, int(90 * _u)))
                _sg.setColorAt(1.0, QColor(110, 235, 150, 0))
                p.fillRect(QRectF(0, _sy - 22, W, 44), _sg)
        except Exception:
            pass
        self._paint_intro(p, W, H, intro)
        p.end()
