# -*- coding: utf-8 -*-
"""个性化保存后的重启提示。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout
from qfluentwidgets import PushButton, isDarkTheme


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#1B1E24" if dark else "#FFFFFF",
        "line": "#30353F" if dark else "#E9EDF3",
        "text": "#F2F5FA" if dark else "#0B0F17",
        "sub": "#B4BCC8" if dark else "#5F6B7A",
        "accent": "#7BA7FF" if dark else "#2F6BFF",
    }


class RestartDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.resize(430, 230)
        c = _c()
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        card = QFrame(self)
        card.setObjectName("restartCard")
        card.setStyleSheet(
            f"#restartCard{{background:{c['bg']};border:1px solid {c['line']};"
            "border-radius:18px;}")
        root.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(8)
        title = QLabel("个性化已保存", card)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:20px;font-weight:700;")
        desc = QLabel("部分设置需要重启嘉米智控后生效。", card)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:12px;")
        lay.addWidget(title); lay.addWidget(desc)
        lay.addStretch(1)
        row = QHBoxLayout()
        later = PushButton("稍后重启", card)
        later.setFixedHeight(34)
        later.setStyleSheet(
            "QPushButton{background:transparent;border:1px solid %s;"
            "border-radius:9px;padding:0 16px;font-size:12px;color:%s;}"
            % (c["line"], c["sub"]))
        later.clicked.connect(self.reject)
        now = PushButton("现在重启", card)
        now.setFixedHeight(34)
        now.setStyleSheet(
            f"QPushButton{{background:{c['accent']};color:#FFFFFF;border:none;"
            "border-radius:9px;padding:0 16px;font-size:12px;font-weight:600;}")
        now.clicked.connect(self.accept)
        row.addStretch(1); row.addWidget(later); row.addWidget(now)
        lay.addLayout(row)

    def show_centered(self):
        try:
            if self.parent() is not None:
                g = self.parent().frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
        except Exception:
            pass
        return self.exec()
