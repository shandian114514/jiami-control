# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""场景详情：点击场景卡后的「大气」面板"""
from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QVBoxLayout,
                               QWidget)
from qfluentwidgets import PushButton, isDarkTheme

log = logging.getLogger("jiami.scene")


def _c():
    dark = isDarkTheme()
    return {
        "surface": "#171A20" if dark else "#FFFFFF",
        "line": "#262B33" if dark else "#ECEDF1",
        "text": "#F2F4F7" if dark else "#0B0D12",
        "sub": "#9BA3AF" if dark else "#6B7280",
        "chip": "#1E232B" if dark else "#F4F6FA",
        "accent": "#5B8CFF" if dark else "#2F6BFF",
        "accent2": "#9B7CFF" if dark else "#7C5CFF",
    }


class SceneHeader(QWidget):
    """渐变头图：大标题 + 副标题"""

    def __init__(self, title, sub, parent=None):
        super().__init__(parent)
        self._title = title
        self._sub = sub
        self.setFixedHeight(132)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#2F6BFF"))
        g.setColorAt(1, QColor("#7C5CFF"))
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 18, 18)
        p.fillPath(path, g)
        p.setPen(QColor(255, 255, 255, 235))
        f = QFont(); f.setPixelSize(23); f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(28, 34, self.width() - 56, 34),
                   Qt.AlignmentFlag.AlignLeft, self._title)
        p.setPen(QColor(255, 255, 255, 180))
        f2 = QFont(); f2.setPixelSize(12)
        p.setFont(f2)
        p.drawText(QRectF(28, 74, self.width() - 56, 22),
                   Qt.AlignmentFlag.AlignLeft, self._sub)


class SceneDetail(QDialog):
    """点击场景卡：详情 + 执行"""

    def __init__(self, scene, on_run, parent=None, on_deleted=None, on_edit=None):
        super().__init__(parent)
        c = _c()
        self.scene = scene
        self.on_run = on_run
        self.on_deleted = on_deleted
        self.on_edit = on_edit
        self.setWindowTitle(str(scene.get("name") or "场景"))
        self.resize(520, 480)
        self.setStyleSheet(f"QDialog{{background:{c['surface']};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 16)
        lay.setSpacing(14)

        name = str(scene.get("name") or "场景")
        acts = list(scene.get("actions") or [])
        local = bool(scene.get("local"))
        sub = ("%d 个动作 · 本地场景" % len(acts)) if local else "米家云端场景"
        lay.addWidget(SceneHeader(name, sub, self))

        cap = QLabel("执行内容", self)
        cap.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:10px;letter-spacing:2px;")
        lay.addWidget(cap)

        body = QVBoxLayout()
        body.setSpacing(8)
        if acts:
            for i, a in enumerate(acts):
                row = QWidget(self)
                row.setFixedHeight(46)
                row.setStyleSheet(f"background:{c['chip']};border-radius:12px;")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(14, 0, 14, 0)
                idx = QLabel(str(i + 1), row)
                idx.setFixedSize(22, 22)
                idx.setAlignment(Qt.AlignmentFlag.AlignCenter)
                idx.setStyleSheet(
                    f"background:{c['surface']};color:{c['sub']};border-radius:11px;"
                    "font-size:10px;")
                rl.addWidget(idx)
                nm = QLabel(str(a.get("name") or "设备"), row)
                nm.setStyleSheet(
                    f"background:transparent;color:{c['text']};font-size:13px;")
                rl.addWidget(nm, 1)
                if a.get("kind") == "num":
                    _u = {"brightness": "%", "color-temperature": "K",
                          "target-temperature": "°C",
                          "target-position": "%"}.get(a.get("key"), "")
                    _txt = "%s %d%s" % ({"brightness": "亮度",
                                         "color-temperature": "色温",
                                         "target-temperature": "温度",
                                         "target-position": "位置"}.get(a.get("key"), "设置"),
                                        int(a.get("value") or 0), _u)
                else:
                    _txt = "打开" if a.get("value") else "关闭"
                st = QLabel(_txt, row)
                st.setStyleSheet(
                    f"background:transparent;color:{c['accent']};font-size:12px;"
                    "font-weight:600;")
                rl.addWidget(st)
                body.addWidget(row)
        else:
            tip = QLabel("这个场景没有可展示的动作（米家云端场景由米家执行）", self)
            tip.setWordWrap(True)
            tip.setStyleSheet(
                f"background:transparent;color:{c['sub']};font-size:12px;")
            body.addWidget(tip)
        lay.addLayout(body)
        lay.addStretch(1)

        foot = QHBoxLayout()
        if local and self.on_edit is not None:
            edit = PushButton("编辑", self)
            edit.clicked.connect(self._edit)
            foot.addWidget(edit)
        if local and self.on_deleted is not None:
            dele = PushButton("删除场景", self)
            dele.setStyleSheet(
                "QPushButton{background:transparent;border:none;font-size:12px;"
                "color:#E5484D;}")
            dele.clicked.connect(self._delete)
            foot.addWidget(dele)
        close = PushButton("关闭", self)
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        foot.addStretch(1)
        run = PushButton("执行场景", self)
        run.setFixedSize(148, 42)
        run.setStyleSheet(
            "QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            f"stop:0 {c['accent']},stop:1 {c['accent2']});color:#FFFFFF;"
            "border:none;border-radius:12px;font-size:13px;font-weight:600;}")
        run.clicked.connect(self._run)
        foot.addWidget(run)
        lay.addLayout(foot)

    def _edit(self):
        try:
            if self.on_edit:
                self.on_edit(self.scene)
        except Exception:
            log.exception("编辑场景失败")
        self.accept()

    def _delete(self):
        try:
            from PySide6.QtWidgets import QMessageBox
            if QMessageBox.question(self, "删除场景",
                                    "确定删除「%s」？" % (self.scene.get("name") or ""),
                                    QMessageBox.StandardButton.Yes
                                    | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            sid = str(self.scene.get("scene_id") or "").replace("local:", "")
            import scene_store
            scene_store.delete_scene(sid)
            if self.on_deleted:
                self.on_deleted()
            self.accept()
        except Exception:
            log.exception("删除场景失败")

    def _run(self):
        try:
            self.on_run(self.scene)
        except Exception:
            log.exception("执行场景失败")
        self.accept()
