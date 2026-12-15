# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""可拖动的悬浮小部件：猜拳/骰子/语录/时钟/番茄钟/计数器/便签"""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QPoint, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMenu, QPushButton,
                               QTextEdit, QVBoxLayout, QWidget)
from qfluentwidgets import isDarkTheme


def _theme():
    dark = isDarkTheme()
    return {
        "card": "#26282C" if dark else "#FFFFFF",
        "border": "#34373C" if dark else "#E7EAF0",
        "text": "#E5E7EB" if dark else "#111827",
        "sub": "#9CA3AF" if dark else "#6B7280",
        "accent": "#60A5FA" if dark else "#1D4ED8",
    }



def menu_qss():
    try:
        import app_menu
        return app_menu.qss()
    except Exception:
        return ""


class MiniCard(QWidget):
    def paintEvent(self, e):
        c = _theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(0, 0, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.fillPath(path, QColor(c["card"]))
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawPath(path)


class ClockCard(MiniCard):
    def __init__(self, parent=None):
        super().__init__(parent)
        c = _theme()
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 12, 18, 10)
        v.setSpacing(0)
        self.t = QLabel("", self)
        self.t.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:30px;font-weight:300;")
        self.d = QLabel("", self)
        self.d.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        v.addWidget(self.t)
        v.addWidget(self.d)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._tick()

    def _tick(self):
        lt = time.localtime()
        self.t.setText(time.strftime("%H:%M", lt))
        self.d.setText(time.strftime("%Y-%m-%d  %A", lt))


class PomodoroCard(MiniCard):
    def __init__(self, parent=None):
        super().__init__(parent)
        c = _theme()
        self.left = 25 * 60
        self.running = False
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 10, 18, 8)
        v.setSpacing(2)
        self.t = QLabel("25:00", self)
        self.t.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:26px;font-weight:300;")
        v.addWidget(self.t)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn = QPushButton("开始", self)
        self.btn.setFixedHeight(22)
        self.btn.setStyleSheet(
            f"QPushButton{{background:{c['accent']};color:#fff;border:none;"
            "border-radius:6px;padding:0 10px;font-size:11px;}")
        self.btn.clicked.connect(self._toggle)
        rst = QPushButton("重置", self)
        rst.setFixedHeight(22)
        rst.setStyleSheet(
            f"QPushButton{{background:transparent;color:{c['sub']};border:1px solid {c['border']};"
            "border-radius:6px;padding:0 8px;font-size:11px;}")
        rst.clicked.connect(self._reset)
        row.addWidget(self.btn)
        row.addWidget(rst)
        row.addStretch(1)
        v.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

    def _toggle(self):
        self.running = not self.running
        self.btn.setText("暂停" if self.running else "开始")
        if self.running:
            self._timer.start()
        else:
            self._timer.stop()

    def _reset(self):
        self.running = False
        self._timer.stop()
        self.left = 25 * 60
        self.btn.setText("开始")
        self._show()

    def _show(self):
        self.t.setText("%02d:%02d" % (self.left // 60, self.left % 60))

    def _tick(self):
        self.left = max(0, self.left - 1)
        self._show()
        if self.left <= 0:
            self.running = False
            self._timer.stop()
            self.btn.setText("开始")


class CounterCard(MiniCard):
    def __init__(self, parent=None):
        super().__init__(parent)
        c = _theme()
        self.n = 0
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 10, 18, 8)
        v.setSpacing(2)
        self.t = QLabel("0", self)
        self.t.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:30px;font-weight:300;")
        v.addWidget(self.t)
        row = QHBoxLayout()
        row.setSpacing(6)
        for txt, delta in (("−", -1), ("+", 1)):
            b = QPushButton(txt, self)
            b.setFixedSize(30, 22)
            b.setStyleSheet(
                f"QPushButton{{background:transparent;color:{c['accent']};"
                f"border:1px solid {c['border']};border-radius:6px;font-size:14px;}}")
            b.clicked.connect(lambda _=False, d=delta: self._bump(d))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)

    def _bump(self, d):
        self.n += d
        self.t.setText(str(self.n))


class NoteCard(MiniCard):
    def __init__(self, parent=None):
        super().__init__(parent)
        c = _theme()
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 10, 14, 10)
        self.edit = QTextEdit(self)
        self.edit.setPlaceholderText("记点什么…")
        self.edit.setStyleSheet(
            f"QTextEdit{{background:transparent;color:{c['text']};border:none;"
            "font-size:12px;}")
        v.addWidget(self.edit)



class StatusCard(MiniCard):
    """设备概览小挂件：总设备 / 在线 / 房间，不额外请求接口"""

    def __init__(self, parent=None):
        super().__init__(parent)
        c = _theme()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.big = QLabel("0", self)
        self.big.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:26px;font-weight:700;")
        top.addWidget(self.big)
        top.addStretch(1)
        self.dot = QLabel("●", self)
        self.dot.setStyleSheet("background:transparent;color:#22C55E;font-size:11px;")
        top.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        self.sub = QLabel("设备 · 在线 0", self)
        self.sub.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:10.5px;")
        lay.addWidget(self.sub)
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        QTimer.singleShot(80, self.refresh)

    def refresh(self):
        try:
            page = getattr(self.window(), "page_devices", None)
            if page is None:
                from PySide6.QtWidgets import QApplication
                for _w in QApplication.topLevelWidgets():
                    if hasattr(_w, "page_devices"):
                        page = _w.page_devices
                        break
            cards = page.cards() if page is not None else []
            total = online = 0
            for c in cards:
                members = getattr(c, "members", None) or []
                total += 1 + len(members)
                if getattr(c, "_online", False):
                    online += 1 + sum(1 for m in members if m.get("isOnline"))
            rooms = len(getattr(page, "_room_cards", []) or [])
            self.big.setText(str(total))
            self.sub.setText(f"在线 {online}  ·  房间 {rooms}")
        except Exception:
            pass

class UnknownCard(QWidget):
    """未知/旧版小部件占位：可见、可拖动，不再静默掉进游戏占位层。"""

    def __init__(self, parent=None, variant=""):
        super().__init__(parent)
        self.variant = str(variant or "?")
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def paintEvent(self, e):
        c = _theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 14, 14)
        p.fillPath(path, QColor(c["card"]))
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawPath(path)
        p.setPen(QColor(c["text"]))
        p.setFont(__import__("PySide6.QtGui", fromlist=["QFont"]).QFont("Microsoft YaHei UI", 10))
        p.drawText(QRectF(16, 20, self.width() - 32, 24),
                   Qt.AlignmentFlag.AlignLeft, "未知小部件")
        p.setPen(QColor(c["sub"]))
        p.setFont(__import__("PySide6.QtGui", fromlist=["QFont"]).QFont("Consolas", 8))
        p.drawText(QRectF(16, 46, self.width() - 32, 20),
                   Qt.AlignmentFlag.AlignLeft, "variant: " + self.variant)
        p.end()


class FloatingGame(QWidget):
    """悬浮小部件：可拖动、右键移除；desktop=True 时是独立桌面窗口"""

    moved = Signal()
    removed = Signal(object)

    def __init__(self, variant, parent, pos, desktop=False):
        if desktop:
            super().__init__(None)
            self.setWindowFlags(Qt.WindowType.Tool
                                | Qt.WindowType.FramelessWindowHint
                                | Qt.WindowType.WindowStaysOnTopHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        else:
            super().__init__(parent)
        self._desktop = bool(desktop)
        self.setFixedSize(260, 104)
        self._drag = None
        self.variant = variant
        self.inner = self._build(variant)
        self.inner.setGeometry(0, 0, 260, 104)
        self.inner.show()
        self._install_filter(self.inner)
        self.move(pos)

    def _build(self, variant):
        if variant in ("clock", "digital"):
            return ClockCard(self)
        if variant == "pomodoro":
            return PomodoroCard(self)
        if variant == "counter":
            return CounterCard(self)
        if variant == "note":
            return NoteCard(self)
        if variant == "status":
            return StatusCard(self)
        if variant in ("game", "quote"):
            from minigame import FillerBox
            return FillerBox(self, variant="clock" if variant == "quote" else "game")
        __import__("logging").getLogger("float").warning(
            "未知桌面小部件 variant=%s，使用可见占位", variant)
        return UnknownCard(self, variant)

    def _install_filter(self, w):
        w.installEventFilter(self)
        for c in w.findChildren(QWidget):
            c.installEventFilter(self)

    def showEvent(self, e):
        super().showEvent(e)
        if getattr(self, "_fade_done", False):
            return
        self._fade_done = True
        try:
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            from PySide6.QtCore import QPropertyAnimation, QEasingCurve
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.0)
            self.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", self)
            anim.setDuration(180)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda: self.setGraphicsEffect(None))
            anim.start()
            self._fade_anim = anim
        except Exception:
            pass

    def _remove(self):
        try:
            par = self.parent()
            if par is not None and hasattr(par, "remove_float"):
                par.remove_float(self)
                return
        except Exception:
            pass
        if self._desktop:
            self.removed.emit(self)
        self.deleteLater()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
            self._drag = (ev.globalPosition().toPoint(), self.pos())
            return False
        if t == QEvent.Type.MouseMove and self._drag is not None:
            gp = ev.globalPosition().toPoint()
            if (gp - self._drag[0]).manhattanLength() > 4:
                self._user_moved = True
                self.move(self._drag[1] + (gp - self._drag[0]))
                self.raise_()
                return True
        if t == QEvent.Type.MouseButtonRelease:
            self._drag = None
            try:
                par = self.parent()
                if par is not None and hasattr(par, "save_float_positions"):
                    par.save_float_positions()
                if self._desktop:
                    self.moved.emit()
            except Exception:
                pass
        if t == QEvent.Type.ContextMenu:
            menu = QMenu(self)
            menu.setStyleSheet(menu_qss())
            par = self.parent()
            if par is not None and hasattr(par, "pin_float"):
                menu.addAction("固定到卡片列表",
                               lambda: par.pin_float(self))
                menu.addSeparator()
            menu.addAction("移除这个小部件", self._remove)
            menu.exec(ev.globalPos())
            return True
        return False
