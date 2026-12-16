# -*- coding: utf-8 -*-
"""记录面板：设备、场景、同步和异常的本机时间线。"""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (QDialog, QFrame, QGraphicsDropShadowEffect,
                               QHBoxLayout, QLabel, QScrollArea, QVBoxLayout,
                               QWidget)
from qfluentwidgets import ComboBox, PushButton, isDarkTheme


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#1B1E24" if dark else "#FFFFFF",
        "line": "#2F343D" if dark else "#E9EDF3",
        "text": "#F2F5FA" if dark else "#0B0F17",
        "sub": "#AEB7C4" if dark else "#5F6B7A",
        "muted": "#8D97A6" if dark else "#8A93A3",
        "row": "#22262E" if dark else "#F7F9FC",
        "accent": "#7BA7FF" if dark else "#2F6BFF",
        "good": "#5FE0B7" if dark else "#12B886",
        "bad": "#FF9B8F" if dark else "#E8590C",
        "scene": "#C4A7FF" if dark else "#7C5CFF",
    }


class RecordDialog(QDialog):
    KINDS = ["全部", "设备", "场景", "同步", "异常"]
    COLORS = {"device": "accent", "scene": "scene", "sync": "good", "error": "bad"}

    def __init__(self, event_log, parent=None):
        super().__init__(parent)
        self._log = event_log
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.resize(660, 640)
        c = _c()
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 22, 22, 22)
        card = QFrame(self)
        card.setObjectName("recordCard")
        card.setStyleSheet(
            f"#recordCard{{background:{c['bg']};border:1px solid {c['line']};"
            "border-radius:22px;}")
        try:
            sh = QGraphicsDropShadowEffect(card)
            sh.setBlurRadius(48); sh.setOffset(0, 16); sh.setColor(Qt.GlobalColor.black)
            card.setGraphicsEffect(sh)
        except Exception:
            pass
        root.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(26, 22, 26, 18)
        lay.setSpacing(10)

        head = QHBoxLayout()
        left = QVBoxLayout(); left.setSpacing(2)
        title = QLabel("记录", card)
        title.setStyleSheet(f"background:transparent;color:{c['text']};font-size:22px;font-weight:700;")
        sub = QLabel("设备、场景、同步与异常，只保存在本机", card)
        sub.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11.5px;")
        left.addWidget(title); left.addWidget(sub)
        head.addLayout(left, 1)
        close = PushButton("×", card)
        close.setFixedSize(30, 30)
        close.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:16px;"
            f"color:{c['sub']};}}"
            "QPushButton:hover{background:rgba(128,128,128,40);border-radius:8px;}")
        close.clicked.connect(self.reject)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)

        tools = QHBoxLayout()
        self.filter = ComboBox(card)
        for k in self.KINDS:
            self.filter.addItem(k)
        self.filter.setCurrentIndex(0)
        self.filter.setFixedWidth(120)
        self.filter.currentIndexChanged.connect(lambda _i: self._refresh())
        tools.addWidget(self.filter)
        tools.addStretch(1)
        self.count = QLabel("", card)
        self.count.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:11px;")
        tools.addWidget(self.count)
        lay.addLayout(tools)

        self.scroll = QScrollArea(card)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        self.holder = QWidget()
        self.holder.setStyleSheet("background:transparent;")
        self.rows = QVBoxLayout(self.holder)
        self.rows.setContentsMargins(0, 2, 0, 2)
        self.rows.setSpacing(7)
        self.rows.addStretch(1)
        self.scroll.setWidget(self.holder)
        lay.addWidget(self.scroll, 1)

        foot = QHBoxLayout()
        self.clear_btn = PushButton("清空记录", card)
        self.clear_btn.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:11.5px;"
            f"color:{c['muted']};}}"
            f"QPushButton:hover{{color:{c['bad']};}}")
        self.clear_btn.clicked.connect(self._clear)
        foot.addWidget(self.clear_btn)
        foot.addStretch(1)
        done = PushButton("关闭", card)
        done.setFixedHeight(34)
        done.setStyleSheet(
            f"QPushButton{{background:{c['accent']};color:#FFFFFF;border:none;"
            "border-radius:9px;padding:0 20px;font-size:12px;font-weight:600;}")
        done.clicked.connect(self.accept)
        foot.addWidget(done)
        lay.addLayout(foot)
        self._refresh()

    def show_centered(self):
        try:
            if self.parent() is not None:
                g = self.parent().frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
        except Exception:
            pass
        return self.exec()

    def _clear(self):
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self, "清空记录", "确定清空本机操作记录？",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self._log.clear()
            self._refresh()

    @staticmethod
    def _pretty_detail(it):
        """把底层报错翻成人话，记录页不展示属性列表。"""
        detail = str(it.get("detail") or "")
        low = detail.lower()
        if "不支持的属性" in detail or "unsupported" in low:
            return "该设备不支持这个开关，已自动跳过"
        if "timeout" in low or "超时" in detail:
            return "设备响应超时，已保留原状态"
        if "offline" in low or "离线" in detail:
            return "设备离线，已跳过"
        if len(detail) > 90:
            detail = detail[:90].rstrip() + "…"
        return detail

    @classmethod
    def _merge_linked(cls, items):
        """同一秒内的 1 次成功 + 多次失败，是联动组的一次操作，合成一行。"""
        out = []
        i = 0
        while i < len(items):
            first = items[i]
            ts0 = int(first.get("ts") or 0)
            group = [first]
            j = i + 1
            while j < len(items) and int(items[j].get("ts") or 0) == ts0:
                group.append(items[j])
                j += 1
            ok = [x for x in group if str(x.get("kind")) != "error"]
            bad = [x for x in group if str(x.get("kind")) == "error"]
            if len(ok) == 1 and bad:
                base = dict(ok[0])
                base["_n"] = len(group)
                base["_bad"] = len(bad)
                base["_linked"] = True
                out.append(base)
            else:
                out.extend(group)
            i = j
        return out

    def _refresh(self):
        c = _c()
        while self.rows.count() > 1:
            it = self.rows.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        idx = self.filter.currentIndex()
        mapping = {0: "", 1: "device", 2: "scene", 3: "sync", 4: "error"}
        want = mapping.get(idx, "")
        items = [x for x in self._log.all() if not want or x.get("kind") == want]
        items.sort(key=lambda x: int(x.get("ts") or 0), reverse=True)
        if not want:
            items = self._merge_linked(items)
        self.count.setText("%d 条" % len(items))
        if not items:
            empty = QLabel("还没有记录。控制设备或执行场景后会出现在这里。")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12px;")
            self.rows.insertWidget(0, empty)
            return
        last_day = None
        for it in items[:120]:
            try:
                ts = time.localtime(int(it.get("ts") or 0))
            except Exception:
                continue
            day = time.strftime("%m-%d", ts)
            if day != last_day:
                last_day = day
                head = QLabel(time.strftime("%Y-%m-%d", ts))
                head.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:10.5px;padding:6px 2px 0;")
                self.rows.insertWidget(self.rows.count() - 1, head)
            row = QFrame(self.holder)
            row.setStyleSheet(f"QFrame{{background:{c['row']};border-radius:10px;}}")
            rl = QHBoxLayout(row); rl.setContentsMargins(12, 8, 12, 8); rl.setSpacing(10)
            color = c[self.COLORS.get(str(it.get("kind")), "accent")]
            dot = QLabel("●", row)
            dot.setStyleSheet(f"background:transparent;color:{color};font-size:10px;")
            rl.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            mid = QVBoxLayout(); mid.setSpacing(2)
            _title = str(it.get("title") or "")
            if it.get("_linked"):
                _title = "%s · 联动 %d 台" % (_title, int(it.get("_n") or 0))
            title = QLabel(_title, row)
            title.setStyleSheet(f"background:transparent;color:{c['text']};font-size:12.5px;font-weight:600;")
            mid.addWidget(title)
            detail = self._pretty_detail(it)
            detail = (detail.replace("已开", "开启").replace("已关", "关闭")
                      .replace("已打开", "开启").replace("已关闭", "关闭"))
            if it.get("_linked"):
                if detail in ("", "设置"):
                    detail = "联动执行"
                if int(it.get("_bad") or 0):
                    detail = "%s · %d 台联动设备已跳过" % (detail, int(it.get("_bad") or 0))
            if detail:
                d = QLabel(detail, row)
                d.setWordWrap(True)
                d.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:10.5px;")
                mid.addWidget(d)
            rl.addLayout(mid, 1)
            hm = QLabel(time.strftime("%H:%M", ts), row)
            hm.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:10px;")
            rl.addWidget(hm, 0, Qt.AlignmentFlag.AlignTop)
            self.rows.insertWidget(self.rows.count() - 1, row)
