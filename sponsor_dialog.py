# -*- coding: utf-8 -*-
"""赞助支持：只展示本机微信赞赏码图片，不接支付、不校验、不影响功能。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel,
                               QVBoxLayout)
from qfluentwidgets import PushButton, isDarkTheme


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#1B1E24" if dark else "#FFFFFF",
        "line": "#30353F" if dark else "#E9EDF3",
        "text": "#F2F5FA" if dark else "#0B0F17",
        "sub": "#B4BCC8" if dark else "#5F6B7A",
        "muted": "#8D97A6" if dark else "#8A93A3",
        "accent": "#7BA7FF" if dark else "#2F6BFF",
        "field": "#22262E" if dark else "#F7F9FC",
    }


class SponsorDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.resize(420, 540)
        c = _c()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        card = QFrame(self)
        card.setObjectName("sponsorCard")
        card.setStyleSheet(
            f"#sponsorCard{{background:{c['bg']};border:1px solid {c['line']};"
            "border-radius:20px;}")
        root.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        left = QVBoxLayout(); left.setSpacing(2)
        title = QLabel("赞助支持", card)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:22px;font-weight:700;")
        sub = QLabel("开源免费，赞助完全自愿", card)
        sub.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11.5px;")
        left.addWidget(title); left.addWidget(sub)
        head.addLayout(left, 1)
        close = PushButton("×", card)
        close.setFixedSize(30, 30)
        close.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:16px;"
            f"color:{c['sub']};}}"
            "QPushButton:hover{background:rgba(128,128,128,40);border-radius:8px;}")
        close.clicked.connect(self.accept)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)

        qr_box = QFrame(card)
        qr_box.setFixedHeight(300)
        qr_box.setStyleSheet(
            f"QFrame{{background:{c['field']};border:1px solid {c['line']};"
            "border-radius:14px;}")
        qb = QVBoxLayout(qr_box)
        qb.setContentsMargins(16, 12, 16, 12)
        qb.setSpacing(4)
        self.hint = QLabel("", qr_box)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        img = self._find_qr()
        self._has_qr = bool(img)
        if img:
            pm = QPixmap(img)
            if not pm.isNull():
                pm = pm.scaled(238, 238, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
                self.qr = QLabel(qr_box)
                self.qr.setPixmap(pm)
                self.qr.setFixedSize(258, 258)
                self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.qr.setStyleSheet(
                    "background:#FFFFFF;border-radius:14px;")
                qb.addWidget(self.qr, 1)
                self.hint.setText("微信扫码赞赏")
                self.hint.setStyleSheet(
                    f"background:transparent;color:{c['muted']};font-size:10.5px;")
                qb.addWidget(self.hint)
            else:
                self._placeholder(c)
                qb.addWidget(self.hint, 1)
        else:
            self._placeholder(c)
            qb.addWidget(self.hint, 1)
        lay.addWidget(qr_box)
        if self._has_qr:
            reward = QLabel("赞赏了奖励一个棍母", card)
            reward.setAlignment(Qt.AlignmentFlag.AlignCenter)
            reward.setStyleSheet(
                f"background:transparent;color:{c['accent']};"
                "font-size:12px;font-weight:600;")
            lay.addWidget(reward)

        if not self._has_qr:
            note = QLabel("把微信赞赏码保存为 assets/sponsor_qr.png 后重新打开即可。",
                          card)
            note.setWordWrap(True)
            note.setStyleSheet(
                f"background:transparent;color:{c['muted']};font-size:10.5px;")
            lay.addWidget(note)

        foot = QHBoxLayout()
        if not self._has_qr:
            folder = PushButton("打开图片文件夹", card)
            folder.setStyleSheet(
                "QPushButton{background:transparent;border:none;font-size:11px;"
                f"color:{c['sub']};}}"
                f"QPushButton:hover{{color:{c['accent']};}}")
            folder.clicked.connect(self._open_folder)
            foot.addWidget(folder)
        foot.addStretch(1)
        done = PushButton("关闭", card)
        done.setFixedHeight(34)
        done.setStyleSheet(
            f"QPushButton{{background:{c['accent']};color:#FFFFFF;border:none;"
            "border-radius:9px;padding:0 20px;font-size:12px;font-weight:600;}")
        done.clicked.connect(self.accept)
        foot.addWidget(done)
        lay.addLayout(foot)

    def _placeholder(self, c):
        self.hint.setText("微信赞赏码\n\n把赞赏码图片保存为\nassets/sponsor_qr.png")
        self.hint.setStyleSheet(
            f"background:transparent;color:{c['muted']};font-size:12px;line-height:1.8;")

    def _find_qr(self):
        base = os.path.join(os.path.dirname(__file__), "assets")
        for name in ("sponsor_qr.png", "wechat_qr.png", "sponsor.png"):
            p = os.path.join(base, name)
            if os.path.exists(p):
                return p
        return None

    def _open_folder(self):
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(
                os.path.join(os.path.dirname(__file__), "assets")))
        except Exception:
            pass

    def show_centered(self):
        try:
            if self.parent() is not None:
                g = self.parent().frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
        except Exception:
            pass
        return self.exec()
