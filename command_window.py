# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""口令窗：快捷键唤出 → 自动开始语音 → 说完按回车执行。

动作支持前缀/后缀两种说法：
  前缀：关 主灯 / 打开 客厅暖光 / 执行 回家
  后缀：主灯 关 / 客厅暖光 开 / 回家 执行
"""
from __future__ import annotations

import device_spec as _S
import difflib
import logging
import os
import re
import time

from PySide6.QtCore import (QEasingCurve, QEvent, QPoint, QPointF,
                            QPropertyAnimation, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)
from qfluentwidgets import isDarkTheme

from voice_input import VoiceListener

log = logging.getLogger("jiami.cmdwin")

_PRE = (("打开", True), ("开启", True), ("关掉", False), ("关闭", False))
_SUF = (("打开", True), ("开启", True), ("关掉", False), ("关闭", False),
        ("开", True), ("关", False))
_SCENE_WORDS = ("执行", "运行", "启动")


def _c():
    dark = isDarkTheme()
    return {
        "bg": QColor(26, 29, 36, 248) if dark else QColor(255, 255, 255, 252),
        "line": QColor(255, 255, 255, 42) if dark else QColor(15, 23, 42, 20),
        "text": QColor("#F2F5FA") if dark else QColor("#0B0F17"),
        "sub": QColor(200, 208, 222, 180) if dark else QColor(80, 90, 105),
        "sel": "rgba(123,167,255,46)" if dark else "rgba(47,107,255,34)",
        "accent": QColor("#7BA7FF") if dark else QColor("#2F6BFF"),
        "good": QColor("#5FE0B7") if dark else QColor("#12B886"),
    }


class CommandWindow(QDialog):
    chosen = Signal(str, str, str)   # kind, key, action ("on"/"off"/"run")

    def __init__(self, provider, parent=None, auto_voice=True):
        super().__init__(parent)
        self._auto_voice = bool(auto_voice)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.Tool
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet("QDialog{background:transparent;}")
        self.resize(600, 230)
        self._provider = provider
        self._devices = []
        self._scenes = []
        self._rows = []
        self._voice_retry = 0
        self._voice = VoiceListener(self)
        self._voice.textReady.connect(self._on_voice)
        self._voice.partial.connect(self._on_voice_partial)
        self._voice.failed.connect(self._on_voice_fail)
        self._voice.ready.connect(self._voice_ready)
        # 悬浮窗不会一直赖在屏幕上：14 秒没有任何输入/语音就自动收起。
        # 只做“空闲超时”，不做“失焦立即关”，所以不会刚弹出就消失。
        self._idle_left = 30
        self._idle = QTimer(self)
        self._idle.setInterval(1000)
        self._idle.timeout.connect(self._idle_tick)

        c = _c()
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 16, 26, 18)
        root.setSpacing(8)

        top = QHBoxLayout()
        top.addStretch(1)
        self.close_btn = QPushButton("×", self)
        self.close_btn.setFixedSize(26, 26)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:16px;"
            f"color:{c['sub'].name()};}}"
            "QPushButton:hover{background:rgba(128,128,128,40);border-radius:7px;}")
        self.close_btn.clicked.connect(self.close)
        top.addWidget(self.close_btn)
        root.addLayout(top)

        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("说或打一句：打开大灯 / 关掉插座 / 回家 执行")
        self.edit.setStyleSheet(
            "QLineEdit{background:transparent;border:none;font-size:19px;"
            "padding:2px;color:%s;}"
            "QLineEdit::placeholder{color:%s;}" % (
                c["text"].name(), c["sub"].name()))
        self.edit.textChanged.connect(self._refresh)
        self.edit.returnPressed.connect(self._accept)
        self.edit.installEventFilter(self)
        root.addWidget(self.edit)

        row = QHBoxLayout()
        self.dot = QLabel("●", self)
        self.dot.setFixedWidth(12)
        self.dot.setStyleSheet("background:transparent;color:#EF4444;font-size:11px;")
        self.dot.setToolTip("红灯：未在识别")
        row.addWidget(self.dot)
        self.status = QLabel("可以直接说，也可以打字", self)
        self.status.setStyleSheet(
            f"background:transparent;color:{c['sub'].name()};font-size:11px;")
        if self._auto_voice:
            self._set_listening(True)
            self.status.setText("正在准备麦克风…")
        row.addWidget(self.status, 1)
        self.mic = QPushButton("🎙 再说一次" if auto_voice else "🎙 开始说话", self)
        self.mic.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:11px;"
            f"color:{c['accent'].name()};padding:4px 6px;}}")
        self.mic.clicked.connect(self._start_voice)
        row.addWidget(self.mic)
        self.os_btn = QPushButton("Win+H", self)
        self.os_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.os_btn.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:11px;"
            f"color:{c['sub'].name()};padding:4px 4px;}}"
            "QPushButton:hover{color:#2F6BFF;}")
        self.os_btn.setToolTip("点这里后按 Windows 的 Win+H 用系统语音输入")
        self.os_btn.clicked.connect(self._start_windows_voice)
        row.addWidget(self.os_btn)
        root.addLayout(row)
        self.heard = QLabel("", self)
        self.heard.setStyleSheet(
            f"background:transparent;color:{c['good'].name()};font-size:11px;")
        self.heard.hide()
        root.addWidget(self.heard)

        self.list = QListWidget(self)
        self.list.setStyleSheet(
            f"QListWidget{{background:transparent;border:none;font-size:13.5px;"
            f"color:{c['text'].name()};}}"
            "QListWidget::item{padding:10px 8px;border-radius:9px;}"
            f"QListWidget::item:selected{{background:{c['sel']};"
            f"color:{c['text'].name()};}}")
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(lambda _: self._accept())
        root.addWidget(self.list, 1)

        tip = QLabel("↑↓ 选择    Enter 执行    Esc 关闭    Win+H 系统语音", self)
        tip.setStyleSheet(
            f"background:transparent;color:{c['sub'].name()};font-size:10.5px;")
        root.addWidget(tip)

        self.edit.textChanged.connect(self._on_edit_changed)
        self.edit.textChanged.connect(self._touch)
        self._load()
        self._refresh()
        self.edit.setFocus()
        self._fit_window()
        if self._auto_voice:
            QTimer.singleShot(140, self._start_voice)
        else:
            self.status.setText("按「🎙 开始说话」，或直接输入")

    # ---- 数据 ----
    def _load(self):
        try:
            devs, scenes = self._provider()
            self._devices = list(devs or [])
            self._scenes = list(scenes or [])
        except Exception:
            log.debug("口令窗数据失败", exc_info=True)

    def center_on(self, parent):
        try:
            if parent is not None:
                g = parent.frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.top() + int(g.height() * 0.20))
                return
            from PySide6.QtGui import QCursor
            from PySide6.QtWidgets import QApplication
            screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            g = screen.availableGeometry()
            self.move(g.center().x() - self.width() // 2,
                      g.top() + int(g.height() * 0.20))
        except Exception:
            pass

    # ---- 解析 ----
    def _parse(self, text):
        t = (text or "").strip()
        action = None
        for w, val in _PRE:
            if t.startswith(w):
                return t[len(w):].strip(), val
        for w in _SCENE_WORDS:
            if t.startswith(w):
                return t[len(w):].strip(), "scene"
        for w, val in _SUF:
            if t.endswith(w) and len(t) > len(w):
                return t[:-len(w)].strip(), val
        for w in _SCENE_WORDS:
            if t.endswith(w) and len(t) > len(w):
                return t[:-len(w)].strip(), "scene"
        return t, action

    def _touch(self, *_a):
        self._idle_left = 30
        try:
            self._idle.start()
        except Exception:
            pass

    def _idle_tick(self):
        if not self.isVisible():
            self._idle.stop(); return
        # 正在听/正在识别时不能自动关窗，否则用户刚开口窗就没了
        try:
            if self._voice.busy() or getattr(self, "_voice_busy", False):
                self._idle_left = 30
                return
        except Exception:
            pass
        self._idle_left -= 1
        if self._idle_left <= 0:
            self._idle.stop()
            self.close()

    def _mark_active(self):
        if self.isVisible():
            self._activated = True

    def _fade_close(self):
        if self._closing:
            return
        self._closing = True
        try:
            a = QPropertyAnimation(self, b"windowOpacity", self)
            a.setDuration(150)
            a.setStartValue(float(self.windowOpacity()))
            a.setEndValue(0.0)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.finished.connect(self.close)
            self._close_anim = a
            a.start()
        except Exception:
            self.close()

    def changeEvent(self, e):
        # 不用 WindowDeactivate 关窗：中文输入法候选窗也会让口令台失焦
        if e.type() == QEvent.Type.WindowActivate:
            self._activated = True
        super().changeEvent(e)

    def hideEvent(self, e):
        try:
            QApplication.instance().removeEventFilter(self)
        except Exception:
            pass
        try:
            self._idle.stop()
        except Exception:
            pass
        super().hideEvent(e)

    def show(self):
        # 窗口还可见时再次呼出（旧淡出动画未结束）不会触发 showEvent，
        # 必须在 show() 入口就取消关闭，否则旧动画结束会把新窗口关掉。
        self._cancel_fade_close()
        super().show()

    def _cancel_fade_close(self):
        old = getattr(self, "_close_anim", None)
        if old is not None:
            try:
                old.stop()
            except Exception:
                pass
            self._close_anim = None
        self._closing = False
        try:
            self.setWindowOpacity(1.0)
        except Exception:
            pass

    def showEvent(self, e):
        super().showEvent(e)
        # 上一次淡出还没结束又被呼出：停掉旧动画，否则旧 finished 会把新窗口关掉
        self._cancel_fade_close()
        self._touch()
        self._closing = False
        self._activated = False
        try:
            import api as _A
            self._click_close = bool((_A.load_cfg().get("personalization") or {})
                                     .get("cmd_click_close", True))
        except Exception:
            self._click_close = True
        QTimer.singleShot(260, self._mark_active)
        try:
            QApplication.instance().installEventFilter(self)
        except Exception:
            pass
        self._shown_at = time.monotonic()
        # 全局热键在某些键盘钩子环境下会把 Q 漏进输入框，开窗后多次清掉
        for _d in (80, 180, 320, 600):
            QTimer.singleShot(_d, self._strip_hotkey_letter)
        if not getattr(self, "_chime_played", False):
            self._chime_played = True
            try:
                import api as _A
                _pc = (_A.load_cfg().get("personalization") or {})
                if not bool(_pc.get("voice_chime", True)):
                    return
            except Exception:
                pass
            try:
                import winsound
                _p = os.path.join(os.path.dirname(__file__), "assets", "voice_start.wav")
                winsound.PlaySound(_p, winsound.SND_FILENAME | winsound.SND_ASYNC
                                   | winsound.SND_NODEFAULT)
            except Exception:
                pass

    def _fit_window(self):
        try:
            has = bool(self.edit.text().strip())
            self.list.setVisible(has)
            if not has:
                self.resize(600, 220)
                return
            rows = max(1, min(7, self.list.count()))
            self.resize(600, 210 + rows * 42)
        except Exception:
            pass

    def _refresh(self):
        raw = (self.edit.text() or "").strip()
        q, action = self._parse(raw)
        self.list.clear()
        self._rows = []
        if not raw:
            self._fit_window()
            return
        ql = q.lower()
        _rooms = {str(d.get("room") or "").strip().lower() for d in self._devices
                  if str(d.get("room") or "").strip()}
        room_only = bool(q) and ql in _rooms

        def score(name, room):
            n = name.lower()
            if not ql:
                return 50
            if n == ql:
                return 100
            if n.startswith(ql):
                return 85
            if ql in n:
                return 70 - min(30, len(n) - len(ql))
            if n in ql:
                return 60
            if ql in room.lower():
                return 40
            return 0

        scored = []
        if action != "scene" and not room_only:
            for d in self._devices:
                name = str(d.get("name") or "")
                room = str(d.get("room") or "")
                sc = score(name, room)
                if sc:
                    scored.append((sc, d))
            scored.sort(key=lambda x: -x[0])
        for _sc, d in scored[:8]:
            name = str(d.get("name") or "")
            room = str(d.get("room") or "")
            sub = ("    · " + room) if room else ""
            on_now = _S.as_bool(d.get("on"))
            if action in (True, False):
                if bool(action) == on_now:
                    continue                    # 已经开着的不再列「打开」
                self._add("device", str(d.get("did")), name,
                          "on" if action else "off",
                          ("打开 " if action else "关闭 ") + name + sub)
            else:
                self._add("device", str(d.get("did")), name,
                          "off" if on_now else "on",
                          ("关闭 " if on_now else "打开 ") + name + sub
                          + ("    · 已开" if on_now else ""))
        for sc in self._scenes:
            if action in (True, False):
                break
            name = str(sc.get("name") or "")
            if not ql or ql in name.lower() or action == "scene":
                self._add("scene", str(sc.get("id")), name, "run",
                          "执行 " + name)

        if self.list.count() == 0:
            if room_only:
                msg = "这个房间没有可直接开关的设备，试试设备名，例如「打开大灯」"
            elif action is True:
                msg = "这些设备都已经开启了"
            elif action is False:
                msg = "这些设备都已经关闭了"
            elif action == "scene":
                msg = "没有匹配的场景"
            else:
                msg = "没有匹配的设备或场景"
            it = QListWidgetItem(msg)
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
            if not getattr(self, "_voice_busy", False):
                self.status.setText("没有匹配，换个设备名或说法")
        else:
            self.list.setCurrentRow(0)
        self._fit_window()

    def _add(self, kind, key, name, action, label):
        it = QListWidgetItem(label)
        it.setData(256, (kind, key, action))
        self.list.addItem(it)
        self._rows.append((kind, key, action))

    def _accept(self):
        if getattr(self, "_submitted", False):
            return
        it = self.list.currentItem() or (self.list.item(0) if self.list.count() else None)
        if it is None or not (it.flags() & Qt.ItemFlag.ItemIsEnabled):
            return
        data = it.data(256)
        if not data:
            return
        kind, key, action = data
        self._submitted = True
        self._set_listening(True)
        self.status.setText("已提交，正在执行…")
        try:
            self.list.setEnabled(False)
        except Exception:
            pass
        self.chosen.emit(kind, key, action)
        # 兜底：没有收到结果也不要一直挂着
        self._close_timer = QTimer.singleShot(5000, self.close)

    def finish(self, ok, text):
        try:
            if not getattr(self, "_submitted", False):
                return
            self._submitted = False
            self._set_listening(bool(ok))
            c = _c()
            self.status.setStyleSheet(
                "background:transparent;color:%s;font-size:11px;"
                % (c["good"].name() if ok else "#EF4444"))
            self.status.setText(("✓ " if ok else "✕ ") + str(text))
            QTimer.singleShot(700 if ok else 1800, self.close)
        except Exception:
            pass

    # ---- 语音 ----
    def _phrases(self):
        out, seen = [], set()

        def add(p):
            if p and p not in seen:
                seen.add(p)
                out.append(p)

        _kw = ("大灯", "台灯", "灯带", "吸顶灯", "吊灯", "壁灯", "落地灯",
               "空调", "插座", "开关", "窗帘", "风扇", "加湿器", "净化器",
               "扫地机", "摄像头", "门锁", "传感器", "温湿度计", "电视",
               "音箱", "路由器", "灯")
        groups = []
        for d in self._devices[:60]:
            n = str(d.get("name") or "").strip()
            if not n:
                continue
            base = n.split("（")[0].split("(")[0].replace("· 联动", "").strip()
            variants = [n, base]
            # "主卧的空调" → "空调"
            if "的" in base:
                variants.append(base.split("的")[-1])
            # "卧室大灯（吸顶灯）" → "大灯" / "吸顶灯" / 从品类词开始的短名
            for k in _kw:
                if k in base:
                    variants.append(k)
                    idx = base.find(k)
                    if idx > 0:
                        variants.append(base[idx:])
                    break
            room = str(d.get("room") or "").strip()
            if room and base and not base.startswith(room):
                variants.append(room + base)
            seen_v = []
            for v in variants:
                v = v.strip()
                if v and v not in seen_v:
                    seen_v.append(v)
            g = []
            for v in seen_v:
                for verb in ("打开", "关掉", "关闭"):
                    p = verb + v
                    if p not in seen:
                        seen.add(p); g.append(p)
            if g:
                groups.append(g)
        for sc in self._scenes[:30]:
            n = str(sc.get("name") or "").strip()
            if n:
                p = "执行" + n
                if p not in seen:
                    seen.add(p); groups.append([p])
        # 轮转：每台设备先出第一条，再第二条…，保证 120 条覆盖尽量多设备
        out = []
        idx = 0
        while len(out) < 120 and any(idx < len(g) for g in groups):
            for g in groups:
                if idx < len(g) and len(out) < 120:
                    out.append(g[idx])
            idx += 1
        return out

    def _start_voice(self):
        self._voice_retry = 0
        # 用户已经开始打字时不要抢输入
        if self.edit.text().strip():
            self._set_listening(False)
            self.status.setText("手动输入中")
            return
        self.heard.hide()
        self._start_local_voice()

    def _start_local_voice(self):
        try:
            self._os_voice = False
            self._os_session = False
            self._voice_busy = True
            self._set_listening(True)
            self.status.setText("正在检查麦克风…")
            self._voice.start(self._phrases())
        except Exception:
            self._set_listening(False)
            self.status.setText("本地识别启动失败")

    def _send_win_h(self):
        try:
            import ctypes
            u = ctypes.windll.user32
            u.keybd_event(0x5B, 0, 0, 0)       # Win down
            u.keybd_event(0x48, 0, 0, 0)       # H down
            u.keybd_event(0x48, 0, 2, 0)       # H up
            u.keybd_event(0x5B, 0, 2, 0)       # Win up
            self.status.setText("已唤起系统语音，直接说话…")
        except Exception:
            self.status.setText("请按 Win+H 使用系统语音")

    def _start_windows_voice(self):
        try:
            self._os_voice = True
            self._os_session = True
            self._voice_busy = True
            self.activateWindow(); self.edit.setFocus()
            self._set_listening(True)
            self.status.setText("正在唤起系统语音…")
            QTimer.singleShot(120, self._send_win_h)
        except Exception:
            self.status.setText("请按 Win+H 使用系统语音")

    def _on_edit_changed(self, text):
        if not (text or "").strip():
            return
        if not getattr(self, "_os_session", False):
            return
        self._os_voice = True
        self._set_listening(True)
        self.status.setText("已输入，正在校正…")
        if getattr(self, "_os_timer", None) is None:
            self._os_timer = QTimer(self)
            self._os_timer.setSingleShot(True)
            self._os_timer.timeout.connect(self._correct_os_text)
        self._os_timer.start(1100)

    def _correct_os_text(self):
        raw = self.edit.text().strip()
        if not raw:
            return
        fixed, _score = self._autocorrect(raw)
        self._os_voice = False
        self._os_session = False
        self._voice_busy = False
        self._click_close = True
        self._closing = False
        self._activated = False
        self._set_listening(False)
        if fixed and fixed != raw:
            self.edit.setText(fixed)
            self.edit.setCursorPosition(len(fixed))
            self.edit.selectAll()
            self.status.setText("已自动纠正，按 Enter 执行")
        elif fixed:
            self.status.setText("已输入，按 Enter 执行")
        else:
            # Win+H / 手动输入的内容也不自动清空，用户能看到自己输入了什么
            self.edit.setText(raw)
            self.edit.setCursorPosition(len(raw))
            self.status.setText("已输入：%s（未匹配口令，可修改后回车）" % raw[:40])

    def _set_listening(self, on):
        try:
            self.dot.setStyleSheet(
                "background:transparent;color:%s;font-size:11px;"
                % ("#12B886" if on else "#EF4444"))
            self.dot.setToolTip("绿灯：正在识别" if on else "红灯：未在识别")
        except Exception:
            pass

    def _voice_ready(self):
        self._set_listening(True)
        note = str(getattr(self._voice, "mic_note", "") or "")
        if note:
            self.status.setText(note + "；请说：打开大灯 / 关掉插座")
        else:
            self.status.setText("请说：打开大灯 / 关掉插座 / 执行回家")

    _FIX = (("住我", "主卧"), ("主我", "主卧"), ("副我", "副卧"),
            ("查房", "厨房"), ("科厅", "客厅"), ("卧式", "卧室"))

    @staticmethod
    def _norm(s):
        t = re.sub(r"[\s，。！？、,.!?·]", "", str(s or "")).lower()
        for a, b in CommandWindow._FIX:
            t = t.replace(a, b)
        return t

    def _candidates(self):
        out = []
        for d in self._devices[:80]:
            n = str(d.get("name") or "").replace("· 联动", "").strip()
            if not n:
                continue
            base = n.split("（")[0].split("(")[0].strip()
            vs = [n, base]
            if "的" in base:
                vs.append(base.replace("的", ""))
                vs.append(base.split("的")[-1])
            for v in vs:
                for verb in ("打开", "关闭", "关掉", "开启"):
                    out.append(verb + v)
        for sc in self._scenes[:40]:
            n = str(sc.get("name") or "").strip()
            if n:
                out.append("执行" + n)
        # 去重
        seen, uniq = set(), []
        for x in out:
            if x not in seen:
                seen.add(x); uniq.append(x)
        return uniq

    def _autocorrect(self, raw):
        r = self._norm(raw)
        if not r:
            return None, 0.0
        best, score = None, 0.0
        for c in self._candidates():
            sc = difflib.SequenceMatcher(None, r, self._norm(c)).ratio()
            if sc > score:
                best, score = c, sc
        if score >= 0.60:
            return best, score
        # 只是搜索词，不强行纠正；让列表先给候选
        q, action = self._parse(raw)
        if action is None and any(self._norm(q) in self._norm(str(d.get("name") or ""))
                                  for d in self._devices):
            return raw, 0.75
        return None, score

    def _shake_clear(self):
        try:
            base = self.edit.pos()
            a = QPropertyAnimation(self.edit, b"pos", self)
            a.setDuration(220)
            for i, dx in enumerate((0, -7, 7, -5, 5, 0)):
                a.setKeyValueAt(i / 5.0, base + QPoint(dx, 0))
            a.finished.connect(lambda: (self.edit.setText(""), self.edit.move(base),
                                        self.status.setText("没听懂，请再说一次或直接输入")))
            self._shake = a
            a.start()
        except Exception:
            self.edit.clear()

    def _on_voice_partial(self, text):
        text = (text or "").strip()
        if not text:
            return
        self._voice_busy = True
        self._set_listening(True)
        self.edit.setText(text)
        self.edit.setCursorPosition(len(text))
        self.edit.setFocus()
        self.heard.setText("正在识别：" + text)
        self.heard.show()
        self.status.setText("正在识别…说完自动填入")
        self._touch()

    def _strip_hotkey_letter(self):
        try:
            if (time.monotonic() - getattr(self, "_shown_at", 0)) < 1.0:
                if self.edit.text().strip().lower() == "q":
                    self.edit.clear()
        except Exception:
            pass

    def _on_voice(self, text):
        text = (text or "").strip()
        if not text:
            return
        self._voice_retry = 0
        self._voice_busy = False
        self._set_listening(False)
        # 不管识别成什么，先原样打进输入框，让用户看到
        self.edit.setText(text)
        self.edit.setFocus()
        self.edit.selectAll()
        self.heard.setText("识别到：" + text)
        self.heard.show()
        self._touch()
        fixed, score = self._autocorrect(text)
        if fixed:
            if fixed != text:
                self.heard.setText("识别到：%s  →  纠正：%s" % (text, fixed))
                self.status.setText("已自动纠正，按 Enter 执行")
            else:
                self.status.setText("听到了，按 Enter 执行")
            self.edit.setText(fixed)
            self.edit.setCursorPosition(len(fixed))
            self.edit.selectAll()
        else:
            # 识别到了就保留在输入框，绝不自动清空；用户可能只是测试麦克风，
            # 或者设备名不在当前口令候选里，仍然应该能看到识别结果。
            self.edit.setText(text)
            self.edit.setCursorPosition(len(text))
            self.status.setText("听到：%s（未匹配口令，可修改后回车）" % text[:40])

    def _retry_voice(self):
        try:
            if (not self._auto_voice or not self.isVisible()
                    or self._voice.busy() or self.edit.text().strip()
                    or getattr(self, "_os_voice", False)):
                return
            self._start_local_voice()
        except Exception:
            pass

    def _on_voice_fail(self, msg):
        self._voice_busy = False
        self._set_listening(False)
        if (self._auto_voice and self.isVisible()
                and not self.edit.text().strip()
                and not getattr(self, "_os_voice", False)
                and self._voice_retry < 2):
            self._voice_retry += 1
            self.status.setText("%s · 正在自动重听…" % msg)
            QTimer.singleShot(350, self._retry_voice)
            return
        self.status.setText(msg)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress):
            self._touch()
        if (event.type() == QEvent.Type.MouseButtonPress
                and self.isVisible()
                and getattr(self, "_click_close", True)
                and getattr(self, "_activated", False)
                and not self._closing):
            try:
                gp = event.globalPosition().toPoint()
                if not self.frameGeometry().contains(gp):
                    self._fade_close()
            except Exception:
                pass
        try:
            if obj is self.edit and event.type() == QEvent.Type.KeyPress:
                if self._voice.busy() and event.key() not in (
                        Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape,
                        Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Tab,
                        Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt):
                    self._voice.stop()
                    self._voice_busy = False
                    self._set_listening(False)
                    self.status.setText("已切换为手动输入")
        except Exception:
            pass
        return super().eventFilter(obj, event)

    def event(self, e):
        # 不再失焦自动关：口令台是置顶工具窗，焦点被游戏/其他窗口抢走时
        # 自动关闭会让快捷键看起来「没反应」。由 Esc、× 或执行完成关闭。
        try:
            if e.type() == QEvent.Type.WindowActivate:
                self.activateWindow()
        except Exception:
            pass
        return super().event(e)

    def _hide_if_inactive(self):
        try:
            if getattr(self, "_os_voice", False) or getattr(self, "_os_session", False):
                return
            if not self.isActiveWindow():
                self.close()
        except Exception:
            pass

    def closeEvent(self, e):
        try:
            self._voice.stop()
        except Exception:
            pass
        super().closeEvent(e)

    def keyPressEvent(self, e):
        self._touch()
        if e.key() == Qt.Key.Key_Escape:
            self.close()
            return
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
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, c["bg"]); g.setColorAt(1, c["bg"])
        p.fillPath(path, g)
        p.setPen(QPen(c["line"], 1))
        p.drawPath(path)
        p.end()
