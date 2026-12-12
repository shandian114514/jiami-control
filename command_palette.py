# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""一句话命令面板（Ctrl+K）

输入「打开 卧室大灯」「关掉 路由器插座」「执行 回家模式」，回车执行。
只做本地规则解析：先选条目，再执行，不猜、不乱开。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QLineEdit, QListWidget, QListWidgetItem,
                               QVBoxLayout, QLabel, QWidget)
from qfluentwidgets import isDarkTheme

ACTIONS = (("打开", True), ("开启", True), ("开", True),
           ("关闭", False), ("关掉", False), ("关", False))


def _c():
    dark = isDarkTheme()
    return {"bg": QColor(24, 27, 33, 246) if dark else QColor(255, 255, 255, 250),
            "line": QColor(255, 255, 255, 40) if dark else QColor(15, 23, 42, 22),
            "text": QColor("#F2F5FA") if dark else QColor("#0B0F17"),
            "sub": QColor(200, 208, 222, 180) if dark else QColor(80, 90, 105),
            "sel": QColor(47, 107, 255, 60) if dark else QColor(47, 107, 255, 30),
            "accent": QColor("#7BA7FF") if dark else QColor("#2F6BFF")}


class CommandPalette(QDialog):
    chosen = Signal(str, str, str, str)   # kind, key, name, action

    def __init__(self, devices, scenes, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self._devices = list(devices or [])
        self._scenes = list(scenes or [])
        self._results = []

        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 22)
        v.setSpacing(10)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("试试：打开 卧室大灯 / 关掉 路由器插座 / 执行 回家模式")
        self.edit.setStyleSheet(
            "QLineEdit{background:transparent;border:none;font-size:17px;"
            "padding:4px 2px;color:%s;}"
            "QLineEdit::placeholder{color:%s;}" % (
                _c()["text"].name(), _c()["sub"].name()))
        self.edit.textChanged.connect(self._refresh)
        self.edit.returnPressed.connect(self._accept)
        v.addWidget(self.edit)

        self.hint = QLabel("↑↓ 选择 · Enter 执行 · Esc 关闭", self)
        self.hint.setStyleSheet(
            f"background:transparent;color:{_c()['sub'].name()};font-size:11px;")
        v.addWidget(self.hint)

        self.list = QListWidget(self)
        c = _c()
        sel = ("rgba(123,167,255,46)" if isDarkTheme() else "rgba(47,107,255,36)")
        self.list.setStyleSheet(
            f"QListWidget{{background:transparent;border:none;font-size:13px;"
            f"color:{c['text'].name()};}}"
            "QListWidget::item{padding:9px 8px;border-radius:9px;}"
            f"QListWidget::item:selected{{background:{sel};"
            f"color:{c['text'].name()};}}")
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemActivated.connect(lambda _: self._accept())
        v.addWidget(self.list, 1)
        self.setMinimumSize(620, 300)

        if parent is not None:
            g = parent.frameGeometry()
            self.resize(min(680, max(520, int(g.width() * 0.56))), 340)
            self.move(g.center().x() - self.width() // 2,
                      g.top() + int(g.height() * 0.22))
        self._refresh()

    # ---- 解析 ----
    def _parse(self, text):
        t = (text or "").strip()
        action = None
        for word, value in ACTIONS:
            if t.startswith(word):
                action = value
                t = t[len(word):].strip()
                break
        if t.startswith("执行") or t.startswith("运行"):
            action = "scene"
            t = t[2:].strip()
        return t, action

    def _refresh(self):
        q, action = self._parse(self.edit.text())
        self.list.clear()
        self._results = []
        if not q:
            for d in self._devices[:4]:
                self._add("设备", str(d.get("did")), str(d.get("name")), "打开/关闭",
                          str(d.get("room") or ""))
            for s in self._scenes[:2]:
                self._add("场景", str(s.get("id")), str(s.get("name")), "执行",
                          "本地" if s.get("local") else "米家云")
            if self.list.count():
                self.list.setCurrentRow(0)
            return
        ql = q.lower()
        for d in self._devices:
            name = str(d.get("name") or "")
            room = str(d.get("room") or "")
            if ql in name.lower() or ql in room.lower():
                if action in (True, False):
                    self._add("设备", str(d.get("did")), name,
                              "打开" if action else "关闭", room)
                else:
                    self._add("设备", str(d.get("did")), name, "打开", room)
                    self._add("设备", str(d.get("did")), name, "关闭", room)
        for s in self._scenes:
            name = str(s.get("name") or "")
            if ql in name.lower():
                self._add("场景", str(s.get("id")), name, "执行",
                          "本地" if s.get("local") else "米家云")
        if self.list.count():
            self.list.setCurrentRow(0)

    def _add(self, kind, key, name, action, sub):
        dot = "●" if action == "执行" else ("○" if action == "关闭" else "●")
        it = QListWidgetItem("%s  %s    %s" % (dot, name, sub))
        it.setData(256, (kind, key, name, action))
        self.list.addItem(it)
        self._results.append((kind, key, name, action))

    def _accept(self):
        it = self.list.currentItem()
        if it is None:
            return
        kind, key, name, action = it.data(256)
        if kind == "device":
            if action == "执行":
                return
            self.chosen.emit(kind, key, name, "on" if action == "打开" else "off")
        else:
            self.chosen.emit(kind, key, name, "run")
        self.accept()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.list.keyPressEvent(e)
            return
        super().keyPressEvent(e)

    def paintEvent(self, e):
        c = _c()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 20, 20)
        p.fillPath(path, c["bg"])
        p.setPen(QPen(c["line"], 1))
        p.drawPath(path)
        p.end()
