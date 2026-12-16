# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""定时任务（本地，不依赖云端）

- 每天 / 工作日 / 仅一次
- 目标：设备开、设备关、执行场景
- 只在本机运行；执行失败写日志，不影响主程序
"""
from __future__ import annotations

import logging
import os
import time
import uuid

from PySide6.QtCore import QDate, QObject, QSize, QTime, QTimer, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QComboBox as QtComboBox, QDateEdit,
                               QDialog, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QTimeEdit,
                               QVBoxLayout, QWidget)
from qfluentwidgets import (CheckBox, ComboBox, PrimaryPushButton,
                            PushButton, TimePicker, isDarkTheme)

log = logging.getLogger("jiami.schedule")


def _fg():
    return "#F2F5FA" if isDarkTheme() else "#0B0F17"


def _sub():
    return "#9BA3AF" if isDarkTheme() else "#6B7280"


class ScheduleService(QObject):
    fired = Signal(dict)

    def __init__(self, schedules=None, parent=None, last=None):
        super().__init__(parent)
        self.schedules = list(schedules or [])
        self.last = dict(last or {})
        self.online_check = None
        self._last = {}
        self._timer = QTimer(self)
        self._timer.setInterval(20000)
        self._timer.timeout.connect(self.check)
        self._timer.start()

    def set_schedules(self, items):
        self.schedules = list(items or [])

    def check(self):
        if os.environ.get("JIAMI_READONLY") == "1":
            return
        now = time.localtime()
        hhmm = "%02d:%02d" % (now.tm_hour, now.tm_min)
        today = time.strftime("%Y-%m-%d", now)
        weekday = now.tm_wday < 5
        for s in self.schedules:
            try:
                if str(s.get("time") or "") != hhmm:
                    continue
                rep = str(s.get("repeat") or "daily")
                if rep == "weekday" and not weekday:
                    continue
                if rep == "once" and str(s.get("date") or "") != today:
                    continue
                if s.get("online_only") and self.online_check is not None:
                    try:
                        if not self.online_check(str(s.get("target") or "")):
                            log.info("定时跳过（设备离线）：%s", s.get("name"))
                            continue
                    except Exception:
                        pass
                key = "%s %s" % (today, hhmm)
                sid = str(s.get("id"))
                if self.last.get(sid) == key or self._last.get("key") == key + sid:
                    continue
                self._last = {"key": key + sid}
                self.last[sid] = key
                self.fired.emit(dict(s))
                log.info("定时触发：%s %s", s.get("name"), s.get("time"))
            except Exception:
                log.exception("定时任务检查失败")


class ScheduleDialog(QDialog):
    def __init__(self, schedules, devices, scenes, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        try:
            _av = QApplication.primaryScreen().availableGeometry()
            self.resize(min(940, max(720, _av.width() - 40)),
                        min(660, max(420, _av.height() - 40)))
        except Exception:
            self.resize(940, 660)
        self._schedules = [dict(s) for s in (schedules or [])]
        self._devices = list(devices or [])
        self._scenes = list(scenes or [])
        dark = isDarkTheme()
        c = {
            "bg": "#1B1E24" if dark else "#FFFFFF",
            "line": "#30353F" if dark else "#E9EDF3",
            "text": "#F2F5FA" if dark else "#0B0F17",
            "sub": "#B4BCC8" if dark else "#5F6B7A",
            "muted": "#8D97A6" if dark else "#8A93A3",
            "field": "#22262E" if dark else "#F7F9FC",
            "accent": "#7BA7FF" if dark else "#2F6BFF",
            "good": "#5FE0B7" if dark else "#12B886",
        }
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        card = QFrame(self)
        card.setObjectName("scheduleCard")
        card.setStyleSheet(
            f"#scheduleCard{{background:{c['bg']};border:1px solid {c['line']};"
            "border-radius:20px;}")
        try:
            from PySide6.QtWidgets import QGraphicsDropShadowEffect
            sh = QGraphicsDropShadowEffect(card)
            sh.setBlurRadius(48); sh.setOffset(0, 14); sh.setColor(QColor(0, 0, 0, 110))
            card.setGraphicsEffect(sh)
        except Exception:
            pass
        root.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(10)

        head = QHBoxLayout()
        left = QVBoxLayout(); left.setSpacing(2)
        title = QLabel("定时任务", card)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:22px;font-weight:700;")
        sub = QLabel("到点自动执行，只在本机运行", card)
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

        # 小屏（例如 1366×768@150%）可用的高度很短：原来固定的双栏会把
        # 底部字段和按钮裁掉。把主体放进透明滚动区，窗口再矮也能滚到“添加任务”。
        body_host = QWidget(card)
        body = QHBoxLayout(body_host)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)
        # 左：已安排
        left_box = QFrame(card)
        left_box.setObjectName("schedList")
        left_box.setStyleSheet(
            f"#schedList{{background:{c['field']};border:1px solid {c['line']};"
            "border-radius:14px;}")
        ll = QVBoxLayout(left_box); ll.setContentsMargins(12, 12, 12, 10); ll.setSpacing(6)
        lh = QHBoxLayout()
        lt = QLabel("已安排", left_box)
        lt.setStyleSheet(f"background:transparent;color:{c['text']};font-size:13px;font-weight:600;")
        self.count = QLabel("", left_box)
        self.count.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:10.5px;")
        lh.addWidget(lt); lh.addStretch(1); lh.addWidget(self.count)
        ll.addLayout(lh)
        self.list = QListWidget(left_box)
        self.list.setStyleSheet(
            "QListWidget{background:transparent;border:none;outline:0;}"
            "QListWidget::item{padding:0;margin:2px 0;border-radius:9px;}"
            f"QListWidget::item:selected{{background:{'rgba(123,167,255,35)' if dark else 'rgba(47,107,255,24)'};}}")
        ll.addWidget(self.list, 1)
        del_btn = PushButton("删除选中", left_box)
        del_btn.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:11px;"
            f"color:{c['muted']};}}"
            f"QPushButton:hover{{color:{'#FFB4A8' if dark else '#E8590C'};}}")
        del_btn.clicked.connect(self._remove)
        ll.addWidget(del_btn, 0, Qt.AlignmentFlag.AlignRight)
        left_box.setMinimumWidth(250)
        body.addWidget(left_box, 1)

        # 右：新建
        right_box = QFrame(card)
        right_box.setObjectName("schedForm")
        right_box.setStyleSheet(
            f"#schedForm{{background:{c['field']};border:1px solid {c['line']};"
            "border-radius:14px;}")
        rl = QVBoxLayout(right_box); rl.setContentsMargins(16, 14, 16, 14); rl.setSpacing(6)
        rt = QLabel("新建任务", right_box)
        rt.setStyleSheet(f"background:transparent;color:{c['text']};font-size:13px;font-weight:600;")
        rl.addWidget(rt)

        def field(label, widget):
            l = QLabel(label, right_box)
            l.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
            rl.addWidget(l); rl.addWidget(widget)

        self.time_edit = TimePicker(right_box)
        self.time_edit.setTime(QTime.currentTime())
        self.time_edit.setFixedHeight(34)
        field("时间", self.time_edit)

        self.repeat = ComboBox(right_box)
        self.repeat.addItems(["每天", "工作日", "仅一次"])
        field("重复", self.repeat)
        self.date_lbl = QLabel("日期", right_box)
        self.date_lbl.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        self.date_edit = QDateEdit(right_box)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate())
        self.date_edit.setFixedHeight(34)
        self.date_edit.setStyleSheet(
            "QDateEdit{background:%s;border:1px solid %s;border-radius:8px;"
            "padding:0 10px;font-size:12px;color:%s;}"
            "QDateEdit::drop-down{border:none;width:22px;}"
            % (c['bg'], c['line'], c['text']))
        rl.addWidget(self.date_lbl)
        rl.addWidget(self.date_edit)
        self.repeat.currentIndexChanged.connect(self._sync_once_date)
        self._sync_once_date(self.repeat.currentIndex())

        # 这里用原生 QComboBox：qfluent 的弹出层在无边框弹窗里偶尔不展开
        self.target = QtComboBox(right_box)
        self.target.setFixedHeight(34)
        self.target.setMinimumWidth(300)
        self.target.setStyleSheet(
            "QComboBox{background:%s;border:1px solid %s;border-radius:8px;"
            "padding:0 10px;font-size:12px;color:%s;}"
            "QComboBox::drop-down{border:none;width:22px;}"
            % (c['bg'], c['line'], c['text']))
        for d in self._devices:
            self.target.addItem("设备 · " + str(d.get("name")),
                                userData=("device", str(d.get("did"))))
        for s in self._scenes:
            self.target.addItem("场景 · " + str(s.get("name")),
                                userData=("scene", str(s.get("id"))))
        self.target.currentIndexChanged.connect(self._sync_target_kind)
        target_lbl = QLabel("目标", right_box)
        target_lbl.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11px;")
        rl.addWidget(target_lbl)
        target_row = QHBoxLayout()
        target_row.setSpacing(6)
        target_row.addWidget(self.target, 1)
        pick = PushButton("选择", right_box)
        pick.setFixedSize(56, 34)
        pick.setStyleSheet(
            "QPushButton{background:transparent;border:1px solid %s;"
            "border-radius:8px;font-size:11px;color:%s;}"
            "QPushButton:hover{border-color:#2F6BFF;color:#2F6BFF;}"
            % (c["line"], c["sub"]))
        pick.clicked.connect(self.target.showPopup)
        target_row.addWidget(pick)
        rl.addLayout(target_row)

        self.action = ComboBox(right_box)
        self.action.addItems(["打开", "关闭", "执行场景"])
        field("动作", self.action)

        self.online_only = CheckBox("仅在线时执行", right_box)
        self.online_only.setStyleSheet(f"font-size:11px;color:{c['sub']};")
        rl.addWidget(self.online_only)
        rl.addStretch(1)
        add = PrimaryPushButton("添加任务", right_box)
        add.setFixedHeight(34)
        self._add_btn = add
        if self.target.count() == 0:
            add.setEnabled(False)
            add.setToolTip("先刷新出设备或场景，再添加定时任务")
        add.setStyleSheet(
            "QPushButton{background:#2F6BFF;color:#FFFFFF;border:none;"
            "border-radius:8px;font-size:12px;font-weight:600;}"
            "QPushButton:hover{background:#3F7BFF;}")
        add.clicked.connect(self._add)
        rl.addWidget(add)
        right_box.setFixedWidth(400)
        body.addWidget(right_box, 0)
        from PySide6.QtWidgets import QScrollArea as _QSA2
        _body_scroll = _QSA2(card)
        _body_scroll.setWidgetResizable(True)
        _body_scroll.setFrameShape(_QSA2.Shape.NoFrame)
        _body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        _body_scroll.setStyleSheet(
            "QScrollArea{background:transparent;border:none;}"
            "QScrollArea > QWidget > QWidget{background:transparent;}"
            "QScrollBar:vertical{width:8px;background:transparent;}"
            "QScrollBar::handle:vertical{background:%s;border-radius:3px;min-height:24px;}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
            % ("#475569" if dark else "#CBD5E1"))
        _body_scroll.viewport().setStyleSheet("background:transparent;")
        _body_scroll.setWidget(body_host)
        self._body_scroll = _body_scroll
        lay.addWidget(_body_scroll, 1)
        self._sync_target_kind(self.target.currentIndex())

        foot = QHBoxLayout()
        foot.addStretch(1)
        cancel = PushButton("取消", card)
        cancel.clicked.connect(self.reject)
        ok = PrimaryPushButton("保存", card)
        ok.setFixedHeight(34)
        ok.setStyleSheet(
            "QPushButton{background:#2F6BFF;color:#FFFFFF;border:none;"
            "border-radius:8px;padding:0 18px;font-size:12px;font-weight:600;}"
            "QPushButton:hover{background:#3F7BFF;}")
        ok.clicked.connect(self.accept)
        foot.addWidget(cancel); foot.addWidget(ok)
        lay.addLayout(foot)
        self._refresh_list()

    def _text(self, s):
        rep = {"daily": "每天", "weekday": "工作日", "once": "仅一次"}.get(
            str(s.get("repeat")), "每天")
        act = {"on": "打开", "off": "关闭", "run": "执行"}.get(str(s.get("action")), "执行")
        return "%s  %s  %s %s" % (s.get("time"), rep, act, s.get("name") or "")

    def _refresh_list(self):
        self.list.clear()
        self.count.setText("%d 条" % len(self._schedules))
        if not self._schedules:
            it = QListWidgetItem("还没有定时任务")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
            return
        for s in self._schedules:
            it = QListWidgetItem()
            it.setData(256, s.get("id"))
            it.setSizeHint(QSize(0, 64))
            self.list.addItem(it)
            row = QWidget(self.list)
            row.setStyleSheet("background:transparent;")
            rl = QHBoxLayout(row); rl.setContentsMargins(12, 8, 12, 8); rl.setSpacing(10)
            tm = QLabel(str(s.get("time") or ""), row)
            tm.setStyleSheet(f"background:transparent;color:{_fg()};font-size:20px;font-weight:300;")
            leftv = QVBoxLayout(); leftv.setSpacing(1)
            nm = QLabel(str(s.get("name") or ""), row)
            nm.setStyleSheet(f"background:transparent;color:{_fg()};font-size:12px;font-weight:600;")
            rep = self._text(s).split("  ", 2)[1:2]
            sub = QLabel((rep[0] if rep else "") + " · " + {"on":"打开","off":"关闭","run":"执行场景"}.get(str(s.get("action")),""), row)
            sub.setStyleSheet(f"background:transparent;color:{_sub()};font-size:10.5px;")
            leftv.addWidget(nm); leftv.addWidget(sub)
            rl.addWidget(tm); rl.addLayout(leftv, 1)
            self.list.setItemWidget(it, row)

    def _sync_once_date(self, idx):
        once = int(idx) == 2
        self.date_lbl.setVisible(once)
        self.date_edit.setVisible(once)

    def _sync_target_kind(self, _idx=-1):
        """目标是场景时动作固定为执行场景；并禁用不适用的控件，避免填出矛盾任务。"""
        try:
            data = self.target.currentData()
            kind = data[0] if isinstance(data, (tuple, list)) and data else "device"
            is_scene = str(kind) == "scene"
            self.action.setEnabled(not is_scene)
            if is_scene:
                self.action.setCurrentIndex(2)
            elif self.action.currentIndex() == 2:
                self.action.setCurrentIndex(0)
            try:
                self.online_only.setEnabled(not is_scene)
            except Exception:
                pass
        except Exception:
            pass

    def _add(self):
        if self.target.currentIndex() < 0 or self.target.count() == 0:
            return
        kind, key = self.target.currentData() or ("device", "")
        sel_text = self.target.currentText()
        name = sel_text.split(" · ", 1)[-1]
        idx = self.action.currentIndex()
        if kind == "scene" or idx == 2:
            action = "run"
        else:
            action = "on" if idx == 0 else "off"
        repeat = ["daily", "weekday", "once"][self.repeat.currentIndex()]
        s = {"id": "sch_" + uuid.uuid4().hex[:8],
             "time": self.time_edit.getTime().toString("HH:mm"),
             "repeat": repeat,
             "date": self.date_edit.date().toString("yyyy-MM-dd") if repeat == "once" else "",
             "kind": kind, "target": key, "name": name, "action": action,
             "online_only": bool(self.online_only.isChecked())}
        self._schedules.append(s)
        self._refresh_list()

    def _remove(self):
        it = self.list.currentItem()
        if it is None:
            return
        sid = it.data(256)
        self._schedules = [s for s in self._schedules if s.get("id") != sid]
        self._refresh_list()

    def result_data(self):
        return list(self._schedules)
