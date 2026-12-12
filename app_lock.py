# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""应用锁：启动/手动锁定后需要密码才能进入。

密码只存 PBKDF2 派生值和随机盐，不存明文。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QGraphicsBlurEffect, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)
from qfluentwidgets import ComboBox, isDarkTheme

ITER = 120_000


def make_hash(password: str, salt: str | None = None) -> dict:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                             bytes.fromhex(salt), ITER)
    return {"salt": salt, "hash": dk.hex(), "iter": ITER, "ts": int(time.time())}


def verify(password: str, lock: dict) -> bool:
    try:
        salt = str(lock.get("salt") or "")
        want = str(lock.get("hash") or "")
        if not salt or not want:
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 bytes.fromhex(salt),
                                 int(lock.get("iter") or ITER))
        return hmac.compare_digest(dk.hex(), want)
    except Exception:
        return False


def _c():
    dark = isDarkTheme()
    return {
        "bg1": QColor(28, 31, 38, 252) if dark else QColor(255, 255, 255, 254),
        "bg2": QColor(18, 20, 26, 252) if dark else QColor(246, 248, 252, 254),
        "line": QColor(255, 255, 255, 40) if dark else QColor(15, 23, 42, 18),
        "text": QColor("#F2F5FA") if dark else QColor("#0B0F17"),
        "sub": QColor(200, 208, 222, 180) if dark else QColor(90, 100, 115),
        "field": QColor(255, 255, 255, 18) if dark else QColor(244, 246, 250),
        "accent": QColor("#7BA7FF") if dark else QColor("#2F6BFF"),
        "bad": QColor("#FF8E8E") if dark else QColor("#D64545"),
    }


class _LockBase(QDialog):
    def __init__(self, parent=None, width=420, height=340):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.resize(width, height)
        self._c = _c()
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(30, 26, 30, 22)
        self.root.setSpacing(10)

    def _make_backdrop(self):
        self._blur_parts = []
        try:
            parent = self.parent()
            if parent is None or not parent.isVisible():
                return
            pm = parent.grab()
            if pm.isNull():
                return
            blur = QLabel(parent)
            blur.setPixmap(pm)
            blur.setScaledContents(True)
            blur.setGeometry(parent.rect())
            eff = QGraphicsBlurEffect(blur)
            eff.setBlurRadius(24)
            blur.setGraphicsEffect(eff)
            dim = QWidget(parent)
            dim.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            dim.setStyleSheet("background:rgba(8,12,20,105);")
            dim.setGeometry(parent.rect())
            blur.show(); blur.raise_()
            dim.show(); dim.raise_()
            self._blur_parts = [blur, dim]
        except Exception:
            self._blur_parts = []

    def _drop_backdrop(self):
        for w in getattr(self, "_blur_parts", []):
            try:
                w.hide(); w.deleteLater()
            except Exception:
                pass
        self._blur_parts = []

    def show_centered(self):
        try:
            if self.parent() is not None:
                g = self.parent().frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
        except Exception:
            pass
        self._make_backdrop()
        try:
            return self.exec()
        finally:
            self._drop_backdrop()

    def paintEvent(self, e):
        c = self._c
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 22, 22)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, c["bg1"])
        g.setColorAt(1, c["bg2"])
        p.fillPath(path, g)
        p.setPen(QPen(c["line"], 1))
        p.drawPath(path)
        p.end()

    def _title(self, text, sub=""):
        t = QLabel(text, self)
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(20)
        f.setWeight(QFont.Weight.DemiBold)
        t.setFont(f)
        t.setStyleSheet(f"background:transparent;color:{self._c['text'].name()};")
        self.root.addWidget(t)
        if sub:
            s = QLabel(sub, self)
            s.setWordWrap(True)
            s.setStyleSheet(
                f"background:transparent;color:{self._c['sub'].name()};font-size:11.5px;")
            self.root.addWidget(s)

    def _field(self, placeholder):
        e = QLineEdit(self)
        e.setPlaceholderText(placeholder)
        e.setEchoMode(QLineEdit.EchoMode.Password)
        e.setMinimumHeight(40)
        e.setStyleSheet(
            f"QLineEdit{{background:{self._c['field'].name()};border:1px solid "
            f"{self._c['line'].name()};border-radius:10px;padding:8px 12px;"
            f"font-size:13px;color:{self._c['text'].name()};}}"
            f"QLineEdit:focus{{border:1px solid {self._c['accent'].name()};}}")
        self.root.addWidget(e)
        return e

    def _buttons(self, ok_text, cancel_text="取消"):
        row = QHBoxLayout()
        row.addStretch(1)
        if cancel_text:
            cancel = QPushButton(cancel_text, self)
            cancel.setMinimumHeight(34)
            cancel.setStyleSheet(
                "QPushButton{background:transparent;border:none;padding:6px 14px;"
                f"color:{self._c['sub'].name()};font-size:12px;}}")
            cancel.clicked.connect(self.reject)
            row.addWidget(cancel)
        ok = QPushButton(ok_text, self)
        ok.setMinimumHeight(34)
        ok.setDefault(True)
        ok.setStyleSheet(
            "QPushButton{background:%s;color:#FFFFFF;border:none;border-radius:9px;"
            "padding:7px 18px;font-size:12px;font-weight:600;}"
            % self._c["accent"].name())
        row.addWidget(ok)
        self.root.addLayout(row)
        return ok

    def shake(self):
        try:
            base = self.pos()
            a = QPropertyAnimation(self, b"pos", self)
            a.setDuration(260)
            a.setStartValue(base)
            keys = [QPoint(base.x() - 8, base.y()), QPoint(base.x() + 8, base.y()),
                    QPoint(base.x() - 5, base.y()), QPoint(base.x() + 5, base.y()),
                    base]
            for i, pt in enumerate(keys):
                a.setKeyValueAt((i + 1) / len(keys), pt)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._shake = a
            a.start()
        except Exception:
            pass


class SetPasswordDialog(_LockBase):
    def __init__(self, parent=None, title="设置应用锁",
                 sub="开启后需要输入密码；密码只保存派生值", mode="launch"):
        super().__init__(parent, 440, 410)
        self._title(title, sub)
        self.pw1 = self._field("新密码（至少 4 位）")
        self.pw2 = self._field("再输一次")
        row = QHBoxLayout()
        lb = QLabel("锁定时机", self)
        lb.setStyleSheet("background:transparent;font-size:11.5px;")
        self.mode_combo = ComboBox(self)
        self.mode_combo.addItem("退出应用后，下次打开再输入（默认）", "launch")
        self.mode_combo.addItem("每次关闭主窗口就锁定", "close")
        self.mode_combo.setCurrentIndex(0 if mode != "close" else 1)
        self.mode_combo.setMinimumHeight(34)
        row.addWidget(lb)
        row.addWidget(self.mode_combo, 1)
        self.root.addLayout(row)
        self.err = QLabel("", self)
        self.err.setStyleSheet(
            f"background:transparent;color:{self._c['bad'].name()};font-size:11px;")
        self.root.addWidget(self.err)
        self.root.addStretch(1)
        ok = self._buttons("保存")
        ok.clicked.disconnect()
        ok.clicked.connect(self._save)

    def _save(self):
        a, b = self.pw1.text().strip(), self.pw2.text().strip()
        if len(a) < 4:
            self.err.setText("密码至少 4 位")
            self.shake()
            return
        if a != b:
            self.err.setText("两次输入不一致")
            self.shake()
            return
        self._password = a
        self.accept()

    def password(self):
        return getattr(self, "_password", "")

    def mode(self):
        try:
            return "close" if self.mode_combo.currentIndex() == 1 else "launch"
        except Exception:
            return "launch"


class UnlockDialog(_LockBase):
    def __init__(self, lock, parent=None, title="嘉米智控已锁定",
                 sub="输入应用密码继续", cancel_text="退出", allow_forgot=True):
        super().__init__(parent, 400, 350)
        self.lock = dict(lock or {})
        self._fails = 0
        self._title(title, sub)
        self.pw = self._field("应用密码")
        self.err = QLabel("", self)
        self.err.setStyleSheet(
            f"background:transparent;color:{self._c['bad'].name()};font-size:11px;")
        self.root.addWidget(self.err)
        self.root.addStretch(1)
        if allow_forgot:
            forgot = QPushButton("忘记密码？", self)
            forgot.setCursor(Qt.CursorShape.PointingHandCursor)
            forgot.setStyleSheet(
                "QPushButton{background:transparent;border:none;text-align:left;"
                f"color:{self._c['accent'].name()};font-size:11px;padding:2px 0;}}"
                "QPushButton:hover{text-decoration:underline;}")
            forgot.clicked.connect(self._forgot)
            self.root.addWidget(forgot, 0, Qt.AlignmentFlag.AlignLeft)
        ok = self._buttons("解锁", cancel_text)
        ok.clicked.disconnect()
        ok.clicked.connect(self._try)
        self.pw.returnPressed.connect(self._try)
        self.pw.setFocus()

    def _forgot(self):
        self.forgot = True
        self.reject()

    def _try(self):
        if verify(self.pw.text(), self.lock):
            self.accept()
            return
        self._fails += 1
        self.err.setText("密码不对，再试一次" if self._fails < 3
                         else "密码错误次数过多，已退出")
        self.pw.selectAll()
        self.shake()
        if self._fails >= 3:
            self.reject()
