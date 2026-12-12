# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""新建场景页（高级感版式）

设计取向参考 Stripe / Linear / Vercel 一类产品：
- 近白画布、墨色标题、单一强调色，强调色只用在关键动作
- 8pt 间距节奏、大标题紧字距、微标签大写加字距
- 细描边 + 极轻阴影，圆角 16，渐变只用在图标块和主按钮
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, isDarkTheme

log = logging.getLogger("jiami.build")

ACCENT = "#2F6BFF"
ACCENT_2 = "#7C5CFF"


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#0F1115" if dark else "#FAFAFB",
        "surface": "#171A20" if dark else "#FFFFFF",
        "line": "#262B33" if dark else "#ECEDF1",
        "text": "#F2F4F7" if dark else "#0B0D12",
        "sub": "#9BA3AF" if dark else "#6B7280",
        "muted": "#7B8494" if dark else "#9AA1AC",
        "accent": "#5B8CFF" if dark else ACCENT,
        "accent2": "#9B7CFF" if dark else ACCENT_2,
        "chip": "#1E232B" if dark else "#F4F6FA",
    }


class _Eyebrow(QLabel):
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        c = _c()
        self.setStyleSheet(
            f"background:transparent;color:{c['accent']};font-size:10px;"
            "letter-spacing:2px;font-weight:700;")


class _Title(QLabel):
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        c = _c()
        self.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:27px;"
            "font-weight:700;")


class _Sub(QLabel):
    def __init__(self, text, parent=None):
        super().__init__(text, parent)
        c = _c()
        self.setWordWrap(True)
        self.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:12.5px;")


class _Card(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        c = _c()
        self.setObjectName("pcard")
        self.setStyleSheet(
            f"#pcard{{background:{c['surface']};border:1px solid {c['line']};"
            "border-radius:16px;}")


class _Step(QLabel):
    def __init__(self, num, text, parent=None):
        super().__init__(f"{num}    {text}", parent)
        c = _c()
        self.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:13px;"
            "font-weight:600;")


class ScenePreview(QWidget):
    """右侧实时预览：缩小版场景卡"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._name = "场景名称"
        self._count = 0
        self.setFixedHeight(132)

    def set_data(self, name, count):
        self._name = name or "场景名称"
        self._count = count
        self.update()

    def paintEvent(self, e):
        c = _c()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(c["line"]), 1))
        p.setBrush(QColor(c["surface"]))
        p.drawRoundedRect(r, 16, 16)
        tile = QRectF(18, 24, 56, 56)
        g = QLinearGradient(tile.topLeft(), tile.bottomRight())
        g.setColorAt(0, QColor(c["accent"]))
        g.setColorAt(1, QColor(c["accent2"]))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(tile, 16, 16)
        p.setPen(QColor("#FFFFFF"))
        f = QFont(); f.setPixelSize(20); f.setBold(True)
        p.setFont(f)
        p.drawText(tile, Qt.AlignmentFlag.AlignCenter, "▶")
        p.setPen(QColor(c["text"]))
        f2 = QFont(); f2.setPixelSize(15); f2.setBold(True)
        p.setFont(f2)
        p.drawText(QRectF(92, 26, self.width() - 120, 22),
                   Qt.AlignmentFlag.AlignLeft, self._name)
        p.setPen(QColor(c["sub"]))
        f3 = QFont(); f3.setPixelSize(11)
        p.setFont(f3)
        sub = ("%d 个动作 · 本地场景" % self._count) if self._count else "还没有动作"
        p.drawText(QRectF(92, 50, self.width() - 120, 18),
                   Qt.AlignmentFlag.AlignLeft, sub)
        p.setPen(QColor(c["muted"]))
        p.drawText(QRectF(18, 92, self.width() - 36, 18),
                   Qt.AlignmentFlag.AlignLeft,
                   "保存后会出现在「智能」页，可绑全局热键")


class BuildPage(QWidget):
    sceneSaved = Signal(dict)
    createClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pageBuild")
        c = _c()
        self.setStyleSheet(f"#pageBuild{{background:{c['bg']};}}")
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 32, 40, 26)
        root.setSpacing(20)

        # Hero
        head = QVBoxLayout()
        head.setSpacing(8)
        head.addWidget(_Eyebrow("SCENE BUILDER · 场景编排"))
        head.addWidget(_Title("把一连串动作，收成一个场景"))
        head.addWidget(_Sub("选择设备、设定动作，一键执行。创建的是本地场景："
                            "只保存在本机，不会同步到米家 App；米家云端场景仍在「智能」页"
                            "单独显示。"))
        root.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(24)

        # 左：三步
        left = QVBoxLayout()
        left.setSpacing(14)

        card1 = _Card(self)
        l1 = QVBoxLayout(card1)
        l1.setContentsMargins(22, 16, 22, 18)
        l1.setSpacing(8)
        l1.addWidget(_Step("01", "给场景起个名字"))
        self.name_edit = QLineEdit(card1)
        self.name_edit.setPlaceholderText("例如：回家模式、睡前关灯")
        self.name_edit.setMinimumHeight(46)
        self.name_edit.setStyleSheet(
            f"QLineEdit{{background:transparent;border:none;"
            f"border-bottom:1px solid {c['line']};color:{c['text']};"
            "font-size:18px;padding:4px 0 8px 0;}"
            f"QLineEdit:focus{{border-bottom:1px solid {c['accent']};}}")
        self.name_edit.textChanged.connect(self._sync_preview)
        l1.addWidget(self.name_edit)
        left.addWidget(card1)

        card2 = _Card(self)
        l2 = QVBoxLayout(card2)
        l2.setContentsMargins(22, 16, 22, 18)
        l2.setSpacing(12)
        l2.addWidget(_Step("02", "添加要执行的动作"))

        pick = QHBoxLayout()
        pick.setSpacing(10)
        self.device_combo = QComboBox(card2)
        self.device_combo.setMinimumHeight(40)
        self.device_combo.setPlaceholderText("选择设备")
        self.device_combo.setStyleSheet(
            f"QComboBox{{background:{c['chip']};border:none;border-radius:10px;"
            f"color:{c['text']};padding-left:14px;font-size:12.5px;}}"
            "QComboBox::drop-down{border:none;width:22px;}")
        pick.addWidget(self.device_combo, 1)

        self.action_combo = QComboBox(card2)
        self.action_combo.setMinimumHeight(40)
        self.action_combo.addItem("打开", ("bool", "on", True))
        self.action_combo.addItem("关闭", ("bool", "on", False))
        self.action_combo.setFixedWidth(132)
        self.action_combo.setStyleSheet(self.device_combo.styleSheet())
        self.action_combo.currentIndexChanged.connect(self._on_action_type)
        pick.addWidget(self.action_combo)

        add_btn = PushButton("添加", card2)
        add_btn.setFixedSize(80, 40)
        add_btn.clicked.connect(self._add_action)
        pick.addWidget(add_btn)
        l2.addLayout(pick)

        from PySide6.QtWidgets import QSpinBox
        self.value_row = QWidget(card2)
        vr = QHBoxLayout(self.value_row)
        vr.setContentsMargins(0, 0, 0, 0)
        vr.setSpacing(8)
        self.value_spin = QSpinBox(self.value_row)
        self.value_spin.setMinimumHeight(36)
        self.value_spin.setStyleSheet(self.device_combo.styleSheet())
        self.value_spin.setRange(1, 100)
        self.value_unit = QLabel("", self.value_row)
        self.value_unit.setStyleSheet(
            f"background:transparent;color:{c['muted']};font-size:11px;")
        vr.addWidget(self.value_spin, 1)
        vr.addWidget(self.value_unit)
        self.value_row.hide()
        l2.addWidget(self.value_row)

        self.actions_host = QVBoxLayout()
        self.actions_host.setSpacing(8)
        self._empty = QLabel("还没有动作。选一台设备，点「添加」。", card2)
        self._empty.setStyleSheet(
            f"background:transparent;color:{c['muted']};font-size:11.5px;")
        self.actions_host.addWidget(self._empty)
        l2.addLayout(self.actions_host)
        l2.setAlignment(Qt.AlignmentFlag.AlignTop)
        left.addWidget(card2)
        left.addStretch(1)

        save_row = QHBoxLayout()
        self.hint_lbl = QLabel("", self)
        self.hint_lbl.setStyleSheet(
            f"background:transparent;color:{c['muted']};font-size:11px;")
        save_row.addWidget(self.hint_lbl, 1)
        self.btn = PushButton("保存场景", self)
        self.btn.setFixedSize(148, 44)
        self.btn.setStyleSheet(
            "QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            f"stop:0 {c['accent']},stop:1 {c['accent2']});color:#FFFFFF;"
            "border:none;border-radius:12px;font-size:13px;font-weight:600;}"
            "QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            f"stop:0 {c['accent2']},stop:1 {c['accent']});}}")
        self.btn.clicked.connect(self._save)
        save_row.addWidget(self.btn)
        left.addLayout(save_row)
        body.addLayout(left, 1)

        # 右：预览 + 概览
        right = QVBoxLayout()
        right.setSpacing(12)
        cap = QLabel("实时预览", self)
        cap.setStyleSheet(
            f"background:transparent;color:{c['muted']};font-size:10px;"
            "letter-spacing:2px;")
        right.addWidget(cap)
        self.preview = ScenePreview(self)
        right.addWidget(self.preview)

        cap2 = QLabel("账号概览", self)
        cap2.setStyleSheet(cap.styleSheet())
        right.addWidget(cap2)
        card3 = _Card(self)
        gl = QGridLayout(card3)
        gl.setContentsMargins(18, 14, 18, 14)
        gl.setHorizontalSpacing(20)
        gl.setVerticalSpacing(12)
        self._stat_labels = {}
        for i, (key, label) in enumerate((("devices", "设备"), ("online", "在线"),
                                          ("scenes", "场景"), ("rooms", "房间"))):
            box = QVBoxLayout()
            box.setSpacing(1)
            num = QLabel("—", card3)
            num.setStyleSheet(
                f"background:transparent;color:{c['text']};font-size:21px;"
                "font-weight:700;")
            lb = QLabel(label, card3)
            lb.setStyleSheet(
                f"background:transparent;color:{c['muted']};font-size:10.5px;")
            box.addWidget(num)
            box.addWidget(lb)
            gl.addLayout(box, i // 2, i % 2)
            self._stat_labels[key] = num
        right.addWidget(card3)
        right.addStretch(1)
        right_wrap = QWidget(self)
        right_wrap.setFixedWidth(320)
        right_wrap.setLayout(right)
        body.addWidget(right_wrap, 0)

        root.addLayout(body, 1)
        self._actions = []
        self._editing_id = None
        self._sync_preview()

    # ---------- 外部数据 ----------
    def set_devices(self, devices):
        self.device_combo.clear()
        for item in (devices or []):
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                did, name = item[0], item[1]
                caps = item[2] if len(item) > 2 else {}
            else:
                did, name, caps = item, item, {}
            self.device_combo.addItem(str(name), {"did": str(did), "caps": caps or {}})
        if self.device_combo.count():
            self.device_combo.setCurrentIndex(0)
        try:
            self.device_combo.currentIndexChanged.disconnect()
        except Exception:
            pass
        self.device_combo.currentIndexChanged.connect(self._refresh_action_items)
        self._refresh_action_items()

    def set_stats(self, devices=0, online=0, scenes=0, rooms=0):
        for key, val in (("devices", devices), ("online", online),
                         ("scenes", scenes), ("rooms", rooms)):
            try:
                self._stat_labels[key].setText(str(val))
            except Exception:
                pass

    def load_scene(self, item):
        """回填已有本地场景，保存时变成更新"""
        try:
            self._editing_id = str(item.get("id") or "")
            self.name_edit.setText(str(item.get("name") or ""))
            self._actions = [dict(a) for a in (item.get("actions") or [])]
            self._render_actions()
            self.btn.setText("保存修改")
            self.hint_lbl.setText("正在编辑：%s" % (item.get("name") or ""))
        except Exception:
            log.exception("回填场景失败")

    # ---------- 交互 ----------
    def _sync_preview(self):
        try:
            self.preview.set_data(self.name_edit.text().strip(), len(self._actions))
        except Exception:
            pass

    def _caps_of_current(self):
        idx = self.device_combo.currentIndex()
        if idx < 0:
            return {}
        data = self.device_combo.itemData(idx)
        if isinstance(data, dict):
            return data.get("caps") or {}
        return {}

    def _refresh_action_items(self):
        self.action_combo.blockSignals(True)
        self.action_combo.clear()
        self.action_combo.addItem("打开", ("bool", "on", True))
        self.action_combo.addItem("关闭", ("bool", "on", False))
        caps = self._caps_of_current()
        if caps.get("brightness"):
            self.action_combo.addItem("亮度", ("num", "brightness", 60))
        if caps.get("color_temp"):
            self.action_combo.addItem("色温", ("num", "color-temperature", 4000))
        if caps.get("target_temp"):
            self.action_combo.addItem("空调温度", ("num", "target-temperature", 26))
        if caps.get("position"):
            self.action_combo.addItem("窗帘位置", ("num", "target-position", 50))
        self.action_combo.blockSignals(False)
        self._on_action_type()

    def _on_action_type(self):
        data = self.action_combo.currentData()
        if not isinstance(data, tuple):
            self.value_row.hide()
            return
        kind, key, val = data
        if kind != "num":
            self.value_row.hide()
            return
        rng = {"brightness": (1, 100, "%"),
               "color-temperature": (1700, 6500, "K"),
               "target-temperature": (16, 30, "°C"),
               "target-position": (0, 100, "%")}.get(key, (1, 100, ""))
        self.value_spin.setRange(rng[0], rng[1])
        self.value_spin.setValue(int(val))
        self.value_unit.setText(rng[2])
        self.value_row.show()

    def _add_action(self):
        if self.device_combo.currentIndex() < 0 and self.device_combo.count():
            self.device_combo.setCurrentIndex(0)
        data = self.device_combo.currentData()
        did = data.get("did") if isinstance(data, dict) else data
        name = self.device_combo.currentText().strip()
        if not did:
            return
        data = self.action_combo.currentData()
        if isinstance(data, tuple) and len(data) == 3:
            kind, key, default = data
            if kind == "num":
                self._actions.append({"did": str(did), "name": name or "设备",
                                      "key": key, "kind": "num",
                                      "value": int(self.value_spin.value())})
            else:
                self._actions.append({"did": str(did), "name": name or "设备",
                                      "key": key, "kind": "bool",
                                      "value": bool(default)})
        else:
            return
        self._render_actions()

    def _remove_action(self, idx):
        try:
            self._actions.pop(idx)
        except Exception:
            pass
        self._render_actions()

    def _render_actions(self):
        c = _c()
        while self.actions_host.count():
            it = self.actions_host.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if not self._actions:
            self.actions_host.addWidget(self._empty)
            self._empty.show()
            self._sync_preview()
            return
        for i, act in enumerate(list(self._actions)):
            row = QWidget(self)
            row.setFixedHeight(44)
            row.setStyleSheet(f"background:{c['chip']};border-radius:10px;")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 0, 8, 0)
            rl.setSpacing(10)
            num = QLabel(str(i + 1), row)
            num.setFixedSize(20, 20)
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setStyleSheet(
                f"background:{c['surface']};color:{c['sub']};border-radius:10px;"
                "font-size:10px;")
            rl.addWidget(num)
            nm = QLabel(act.get("name") or "设备", row)
            nm.setStyleSheet(
                f"background:transparent;color:{c['text']};font-size:12.5px;")
            rl.addWidget(nm, 1)
            if act.get("kind") == "num":
                unit = {"brightness": "%", "color-temperature": "K",
                        "target-temperature": "°C", "target-position": "%"}.get(act.get("key"), "")
                label = "亮度 %d%s" % (int(act.get("value") or 0), unit)
            else:
                label = "打开" if act.get("value") else "关闭"
            state = QLabel(label, row)
            state.setStyleSheet(
                f"background:transparent;color:{c['accent']};font-size:11.5px;"
                "font-weight:600;")
            rl.addWidget(state)
            rm = PushButton("×", row)
            rm.setFixedSize(24, 24)
            rm.setStyleSheet("QPushButton{background:transparent;border:none;"
                             f"color:{c['muted']};font-size:14px;")
            rm.clicked.connect(lambda _=False, k=i: self._remove_action(k))
            rl.addWidget(rm)
            self.actions_host.addWidget(row)
        self._sync_preview()

    def _save(self):
        name = self.name_edit.text().strip()
        if not name:
            self.hint_lbl.setText("先给场景起个名字")
            return
        if not self._actions:
            self.hint_lbl.setText("至少添加一个动作")
            return
        try:
            import scene_store
            if self._editing_id:
                scene_store.update_scene(self._editing_id, name, self._actions)
                item = {"id": self._editing_id, "name": name,
                        "actions": list(self._actions)}
            else:
                item = scene_store.add_scene(name, self._actions)
        except Exception as e:
            self.hint_lbl.setText("保存失败：%s" % e)
            return
        self._editing_id = None
        self.btn.setText("保存场景")
        self.hint_lbl.setText("已保存，可在「智能」页看到")
        self.sceneSaved.emit(item)
        self.name_edit.clear()
        self._actions = []
        self._render_actions()
