# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""设备开关二次确认：先确认再下发，绝不点完即执行"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout
from qfluentwidgets import PushButton, isDarkTheme


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#23262C" if dark else "#FFFFFF",
        "line": "#3A3F47" if dark else "#E5EAF2",
        "text": "#F2F5FA" if dark else "#111827",
        "sub": "#9CA3AF" if dark else "#6B7280",
        "accent": "#60A5FA" if dark else "#1D4ED8",
    }


class ToggleConfirmDialog(QDialog):
    def __init__(self, name, on, parent=None):
        # 不把主窗口设为 parent：从桌面挂件/后台触发确认时，不应把主窗口拉到前台
        super().__init__(None)
        self._parent = parent
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedWidth(390)
        c = _c()
        self._c = c
        self._action = "开启" if on else "关闭"
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(10)
        title = QLabel("确认%s？" % self._action, self)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:16px;font-weight:700;")
        root.addWidget(title)
        sub = QLabel(str(name), self)
        sub.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:13px;font-weight:600;")
        root.addWidget(sub)
        tip = QLabel("确认后才会向设备下发指令，点取消不会执行。", self)
        tip.setWordWrap(True)
        tip.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11px;")
        root.addWidget(tip)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = PushButton("取消", self)
        cancel.setFixedHeight(32)
        cancel.clicked.connect(self.reject)
        ok = PushButton("%s设备" % self._action, self)
        ok.setFixedHeight(32)
        ok.setStyleSheet(
            f"QPushButton{{background:{c['accent']};color:#FFFFFF;border:none;"
            "border-radius:9px;padding:0 16px;font-size:12px;font-weight:600;}"
            f"QPushButton:hover{{background:{QColor(c['accent']).lighter(112).name()};}}")
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addSpacing(8)
        row.addWidget(ok)
        root.addLayout(row)
        self.adjustSize()
        self.setWindowOpacity(0.0)

    def showEvent(self, e):
        super().showEvent(e)
        try:
            self.raise_(); self.activateWindow()
        except Exception:
            pass
        try:
            from PySide6.QtCore import QPropertyAnimation
            a = QPropertyAnimation(self, b"windowOpacity", self)
            a.setDuration(150)
            a.setStartValue(0.0); a.setEndValue(1.0)
            a.start()
            self._anim = a
        except Exception:
            pass
        try:
            p = self._parent
            if p is not None and p.isVisible():
                g = p.window().frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
            else:
                from PySide6.QtGui import QCursor
                scr = QCursor.pos()
                self.move(scr.x() - self.width() // 2,
                          scr.y() - self.height() // 2)
        except Exception:
            pass

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        p.fillPath(path, QColor(self._c["bg"]))
        p.setPen(QPen(QColor(self._c["line"]), 1))
        p.drawPath(path)
        p.end()
