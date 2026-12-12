# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""右下角空档里的小游戏：石头剪刀布（两只手 + 动画 + 烟花/哭脸）

- 自适应尺寸：塞进网格里最大的那块空白（长条也行），尺寸随空档变化
- 左=你，右=对手；点「开始」→ 双手快速变换 → 选一个手势 → 定格判定
- 赢：小烟花；输：哭脸；平：平局；约 1.6 秒后自动回到初始状态
"""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import PushButton, isDarkTheme

SHAPES = ("石头", "剪刀", "布")
BEAT = {0: 1, 1: 2, 2: 0}          # 石头(0)赢剪刀(1)、剪刀(1)赢布(2)、布(2)赢石头(0)


def _theme():
    dark = isDarkTheme()
    return {
        "card": "#26282C" if dark else "#FFFFFF",
        "text": "#E5E7EB" if dark else "#111827",
        "sub": "#9CA3AF" if dark else "#6B7280",
        "border": "#34373C" if dark else "#EEF0F3",
        "accent": "#4C8DFF" if dark else "#2563EB",
        "ok": "#34D399" if dark else "#16A34A",
        "danger": "#F87171" if dark else "#DC2626",
    }


GLYPHS = ("✊", "✌", "✋")          # 石头 / 剪刀 / 布（系统字体里的真手）


def draw_hand(p: QPainter, kind: int, rect: QRectF, color: QColor, flip=False):
    """直接画系统字体里的手形字符 —— 比任何手写简笔都像手"""
    try:
        f = QFont("Segoe UI Emoji")
        f.setPixelSize(max(16, int(rect.height() * 0.96)))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, GLYPHS[kind % 3])
        p.restore()
    except Exception:
        pass


class RpsStage(QWidget):
    """自适应空档的猜拳舞台"""

    played = Signal()
    IDLE, SHUFFLE, RESULT = 0, 1, 2

    def __init__(self, parent=None, variant="game"):
        super().__init__(parent)
        self.setMinimumHeight(64)
        self._state = self.IDLE
        self._mine = None
        self._theirs = None
        self._result = ""
        self._score = [0, 0]
        self._t = 0
        self._parts = []
        self._cry = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self._build()

    def resizeEvent(self, e):
        """窄了就把按钮缩小/隐藏，文字让位，绝不叠在手上"""
        super().resizeEvent(e)
        w = self.width()
        compact = w < 430
        try:
            for b in self._btns:
                b.setVisible(not compact)
            self.start_btn.setVisible(not compact if self._state == self.IDLE else False)
            self.compact_btn.setVisible(compact and self._state == self.IDLE)
            self._compact = compact
            # 按钮靠右，左边留给两只手；宽度不够时自动压缩左边距，避免按钮被切
            left = max(8, min(200, self.width() - 300))
            self.layout().setContentsMargins(left, 10, 10, 10)
        except Exception:
            pass
        self.update()

    def _build(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(200, 10, 14, 10)
        lay.setSpacing(6)
        lay.addStretch(1)
        self._btns = []
        for i, name in enumerate(SHAPES):
            b = PushButton(name, self)
            b.setFixedSize(54, 26)
            b.setEnabled(False)
            b.clicked.connect(lambda _=False, k=i: self.choose(k))
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
            self._btns.append(b)
        self.start_btn = PushButton("开始", self)
        self.start_btn.setFixedSize(58, 26)
        self.start_btn.clicked.connect(self.start)
        lay.addWidget(self.start_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        # 窄卡片用的单按钮：点一下自动帮你选
        self.compact_btn = PushButton("玩", self)
        self.compact_btn.setFixedSize(44, 26)
        self.compact_btn.clicked.connect(self._compact_play)
        self.compact_btn.hide()
        lay.addWidget(self.compact_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    # ---------- 流程 ----------
    def _compact_play(self):
        """窄卡片：一键开始 + 随机出手"""
        self.start()
        QTimer.singleShot(700, lambda: self.choose(random.randrange(3)))

    def start(self):
        self._state = self.SHUFFLE
        self._t = 0
        self._mine = self._theirs = None
        self._result = ""
        self._parts.clear()
        self._cry = 0.0
        self.start_btn.setVisible(False)
        for b in self._btns:
            b.setEnabled(True)
        self._timer.start()
        self.update()

    def choose(self, kind):
        if self._state != self.SHUFFLE:
            return
        self._mine = kind
        self._theirs = random.randrange(3)
        self._t = 0
        self._state = self.RESULT
        for b in self._btns:
            b.setEnabled(False)
        self.update()

    def _tick(self):
        self._t += 1
        if self._state == self.SHUFFLE:
            self.update()
            return
        if self._state == self.RESULT:
            if self._t == 9:
                if self._theirs == self._mine:
                    self._result = "平局"
                elif BEAT[self._mine] == self._theirs:
                    self._result = "你赢了"
                    self._score[0] += 1
                    self._spawn_fireworks()
                else:
                    self._result = "你输了"
                    self._score[1] += 1
                    self._cry = 1.0
                self.played.emit()
            for pt in self._parts:
                pt["vx"] *= 0.985
                pt["vy"] = pt["vy"] * 0.985 + 0.05
                pt["x"] += pt["vx"]
                pt["y"] += pt["vy"]
                pt["life"] -= 1
            self._parts = [p for p in self._parts if p["life"] > 0]
            if self._cry > 0:
                self._cry = max(0.0, self._cry - 0.014)
            if self._t > 42:
                self._reset()
                return
            self.update()

    def _reset(self):
        self._timer.stop()
        self._state = self.IDLE
        self._mine = self._theirs = None
        self._result = ""
        self._parts.clear()
        self._cry = 0.0
        self.start_btn.setVisible(True)
        for b in self._btns:
            b.setEnabled(False)
        self.update()

    def _spawn_fireworks(self):
        for _ in range(28):
            ang = random.uniform(0, math.tau)
            sp = random.uniform(0.8, 2.6)
            self._parts.append({
                "x": 0.0, "y": 0.0,
                "vx": math.cos(ang) * sp, "vy": math.sin(ang) * sp,
                "life": random.randint(16, 30),
                "hue": random.choice(("#F59E0B", "#34D399", "#60A5FA", "#F472B6")),
            })

    # ---------- 绘制 ----------
    def paintEvent(self, e):
        c = _theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(c["card"]))
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawPath(path)

        compact = getattr(self, "_compact", False)
        box = min(self.height() - 16, 52 if compact else 60)
        cy = (self.height() - box) / 2
        left = QRectF(14, cy, box, box)
        right = QRectF(14 + box + 12, cy, box, box)

        if self._state == self.IDLE:
            draw_hand(p, 0, left, QColor(c["accent"]))
            draw_hand(p, 2, right, QColor(c["sub"]), flip=True)
        elif self._state == self.SHUFFLE:
            draw_hand(p, random.randrange(3), left, QColor(c["accent"]))
            draw_hand(p, random.randrange(3), right, QColor(c["sub"]), flip=True)
        else:
            mine = self._mine if self._t > 8 else random.randrange(3)
            theirs = self._theirs if self._t > 8 else random.randrange(3)
            draw_hand(p, mine, left, QColor(c["accent"]))
            draw_hand(p, theirs, right, QColor(c["sub"]), flip=True)

        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        hands_w = box * 2 + 40
        content_w = max(0, self.width() - hands_w - (10 if compact else 210))
        # 中间：比分 + 状态（填掉空白，不空一块）
        if content_w > 90 and not compact:
            mf = QFont("Microsoft YaHei UI")
            mf.setPixelSize(10)
            p.setFont(mf)
            p.setPen(QColor(c["sub"]))
            mid_x = hands_w + 4
            p.drawText(QRectF(mid_x, self.height() / 2 - 14, content_w, 14),
                       Qt.AlignmentFlag.AlignHCenter,
                       "%d : %d" % (self._score[0], self._score[1]))
            if self._state == self.IDLE:
                p.drawText(QRectF(mid_x, self.height() / 2 + 1, content_w, 14),
                           Qt.AlignmentFlag.AlignHCenter, "点开始")
        if self._result and not compact:
            col = (c["ok"] if self._result == "你赢了"
                   else (c["danger"] if self._result == "你输了" else c["sub"]))
            p.setPen(QColor(col))
            tw = max(90, hands_w + content_w)
            p.drawText(QRectF(4, self.height() - 16, tw, 14),
                       Qt.AlignmentFlag.AlignHCenter, self._result)
        elif self._state == self.SHUFFLE:
            p.setPen(QColor(c["sub"]))
            p.drawText(QRectF(12, self.height() - 20, box * 2 + 14, 16),
                       Qt.AlignmentFlag.AlignHCenter, "选一个手势")

        if self._parts:
            cx = max(90.0, (self.width() - 240) / 2.0)
            cyy = self.height() * 0.42
            p.setPen(Qt.PenStyle.NoPen)
            for pt in self._parts:
                col = QColor(pt["hue"])
                col.setAlphaF(max(0.0, pt["life"] / 30.0))
                p.setBrush(col)
                p.drawEllipse(QPointF(cx + pt["x"] * 22, cyy + pt["y"] * 22), 3.2, 3.2)

        if self._cry > 0:
            col = QColor(c["danger"])
            col.setAlphaF(min(1.0, self._cry))
            p.setPen(QPen(col, 2.5))
            cx = box + 14
            cyy = self.height() * 0.45
            p.drawEllipse(QPointF(cx, cyy), 14, 14)
            p.drawArc(QRectF(cx - 8, cyy + 2, 16, 10), 20 * 16, 140 * 16)
            p.drawLine(QPointF(cx - 8, cyy - 4), QPointF(cx - 3, cyy - 1))
            p.drawLine(QPointF(cx + 8, cyy - 4), QPointF(cx + 3, cyy - 1))
            p.drawLine(QPointF(cx - 5, cyy + 7), QPointF(cx - 7, cyy + 15))
            p.drawLine(QPointF(cx + 5, cyy + 7), QPointF(cx + 7, cyy + 15))


QUOTES = (
    "慢慢来，比较快。",
    "把灯关掉，也是一件正经事。",
    "设备会离线，人别离线。",
    "今天也把房间收拾得像个家。",
    "先按开始，再想输赢。",
    "别忘了给绿植浇水。",
    "状态刷新了，心情也刷刷。",
    "会关机的人，才懂得开机。",
    "所有的自动化，都是为了多睡十分钟。",
    "灯亮着的时候，就好好干活。",
    "窗帘拉开，太阳负责叫醒你。",
    "晚点再关灯也没关系。",
    "家里安静下来的那一刻最舒服。",
    "能一键解决的事，就别跑两趟。",
    "插座关了，脑子也静一静。",
    "今天的电量，要留给喜欢的人和事。",
    "温度调对了，人就顺了。",
    "别忘了自己也需要充电。",
    "房间整理好了，事情就顺了一半。",
    "别急，设备重启也要几秒。",
    "灯光明亮，日子也明亮。",
    "慢一点没关系，方向对就行。",
    "把窗帘开到最大，让阳光进来。",
    "今天的你，已经比昨天更好。",
    "该关的关，该留的留。",
    "家电不懂浪漫，但它听你的。",
    "好好吃饭，比什么都重要。",
    "多喝水，少熬夜。",
    "一切都会好起来，包括这个 Wi-Fi。",
    "休息不是浪费时间，是续电。",
    "记得给自己也设个勿扰模式。",
    "窗外天气不错，出去走走。",
)


class QuoteCard(QWidget):
    """时钟 + 一句励志话：和时间轮播，纯本地"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._quote = random.choice(QUOTES)
        self._alpha = 1.0
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.update)
        self._timer.start()
        self._q_timer = QTimer(self)
        self._q_timer.setInterval(10000)
        self._q_timer.timeout.connect(self._next_quote)
        self._q_timer.start()

    def _next_quote(self):
        self._quote = random.choice(QUOTES)
        self.update()

    def paintEvent(self, e):
        c = _theme()
        from PySide6.QtCore import QTime, QDate
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(c["card"]))
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawPath(path)

        now = QTime.currentTime()
        d = QDate.currentDate()
        week = "周" + "一二三四五六日"[max(0, min(6, d.dayOfWeek() - 1))]
        W, H = self.width(), self.height()
        # 左：大号时间 + 日期；右：大字文案；中间细分隔线
        left_w = min(230, max(140, int(W * 0.34)))
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(max(20, min(42, int(H * 0.44))))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(c["text"]))
        p.drawText(QRectF(18, 2, left_w, H * 0.62),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   now.toString("HH:mm"))
        f2 = QFont("Microsoft YaHei UI")
        f2.setPixelSize(11)
        p.setFont(f2)
        p.setPen(QColor(c["sub"]))
        p.drawText(QRectF(20, H * 0.60, left_w, 16),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "%d月%d日 %s" % (d.month(), d.day(), week))
        # 分隔线
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawLine(QPointF(left_w + 12, H * 0.22), QPointF(left_w + 12, H * 0.78))
        # 右侧大字文案：按剩余宽度自动缩字号 + 省略，绝不出框
        qw = W - left_w - 40
        if qw > 60:
            size = max(11, min(20, int(H * 0.26)))
            while size > 11:
                f3 = QFont("Microsoft YaHei UI")
                f3.setPixelSize(size)
                fm = QFontMetrics(f3)
                if fm.horizontalAdvance(self._quote) <= qw:
                    break
                size -= 1
            f3 = QFont("Microsoft YaHei UI")
            f3.setPixelSize(size)
            p.setFont(f3)
            fm = QFontMetrics(f3)
            text = fm.elidedText(self._quote, Qt.TextElideMode.ElideRight, qw)
            p.setPen(QColor(c["accent"]))
            p.drawText(QRectF(left_w + 26, 4, qw, H - 8),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       text)


class DiceCard(QWidget):
    """掷骰子：大骰子 + 连投记录，点一下就摇"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._v = 6
        self._rolling = False
        self._t = 0
        self._history = []
        self._timer = QTimer(self)
        self._timer.setInterval(55)
        self._timer.timeout.connect(self._tick)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, e):
        e.accept()
        self.roll()

    def roll(self):
        if self._rolling:
            return
        self._rolling = True
        self._t = 0
        self._timer.start()

    def _tick(self):
        self._t += 1
        self._v = random.randint(1, 6)
        self.update()
        if self._t > 14:
            self._timer.stop()
            self._rolling = False
            self._history.append(self._v)
            self._history = self._history[-8:]
            self.update()

    def paintEvent(self, e):
        c = _theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(c["card"]))
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawPath(path)

        # 大骰子：占满高度；宽卡片时整体居中
        size = min(self.height() - 14, 86)
        content_w = size + 18 + 210
        offset = max(14, (self.width() - content_w) / 2)
        die = QRectF(offset, (self.height() - size) / 2, size, size)
        p.setPen(QPen(QColor(c["accent"]), 2.5))
        p.setBrush(QColor(0, 0, 0, 0))
        p.drawRoundedRect(die, 14, 14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["accent"]))
        dot = max(3.0, size * 0.085)
        pts = {
            1: [(0.5, 0.5)],
            2: [(0.28, 0.28), (0.72, 0.72)],
            3: [(0.26, 0.26), (0.5, 0.5), (0.74, 0.74)],
            4: [(0.28, 0.28), (0.72, 0.28), (0.28, 0.72), (0.72, 0.72)],
            5: [(0.28, 0.28), (0.72, 0.28), (0.5, 0.5), (0.28, 0.72), (0.72, 0.72)],
            6: [(0.28, 0.24), (0.72, 0.24), (0.28, 0.5), (0.72, 0.5), (0.28, 0.76), (0.72, 0.76)],
        }[max(1, min(6, self._v))]
        for fx, fy in pts:
            p.drawEllipse(QPointF(die.left() + die.width() * fx,
                                  die.top() + die.height() * fy), dot, dot)

        x = die.right() + 18
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(c["text"]))
        p.drawText(QRectF(x, 8, self.width() - x - 10, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "掷出 %d 点" % self._v if not self._rolling else "滚动中…")
        f2 = QFont("Microsoft YaHei UI")
        f2.setPixelSize(11)
        p.setFont(f2)
        p.setPen(QColor(c["sub"]))
        if len(self._history) >= 3 and len(set(self._history[-3:])) == 1:
            hist = "豹子！" + " ".join(str(v) for v in self._history[-8:])
        else:
            hist = " ".join(str(v) for v in self._history[-8:]) or "点一下摇骰子"
        p.drawText(QRectF(x, self.height() - 26, self.width() - x - 10, 16),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hist)


class FillerBox(QWidget):
    """空档里的轮播容器：猜拳 ↔ 时钟/励志语，每 18 秒滑动切换"""

    def __init__(self, parent=None, variant="game"):
        super().__init__(parent)
        self.rps = RpsStage(self)
        self.quote = QuoteCard(self)
        self.dice = DiceCard(self)
        # 三页先全部隐藏，只显示当前页；否则会叠在一起
        for _w in (self.rps, self.quote, self.dice):
            _w.hide()
        if variant == "clock":
            self._pages = [self.quote]
        else:
            self._pages = [self.rps, self.dice]
        self._pages[0].show()
        self._idx = 0
        self._timer = QTimer(self)
        self._timer.setInterval(30000)
        self._timer.timeout.connect(self._toggle)
        self._timer.start()

    def paintEvent(self, e):
        """空档里的卡片自己要有底，否则像把页面横着切了一刀"""
        from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
        from PySide6.QtCore import QRectF, Qt
        from qfluentwidgets import isDarkTheme
        dark = isDarkTheme()
        bg = QColor("#26282C") if dark else QColor("#FFFFFF")
        border = QColor("#34373C") if dark else QColor("#EEF0F3")
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.fillPath(path, bg)
        p.setPen(QPen(border, 1))
        p.drawPath(path)
        p.end()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for w in self._pages:
            w.setGeometry(0, 0, self.width(), self.height())

    def _toggle(self):
        try:
            from PySide6.QtCore import QPropertyAnimation, QEasingCurve
            cur = self._pages[self._idx]
            nxt = self._pages[(self._idx + 1) % len(self._pages)]
            w = self.width()
            nxt.setGeometry(w, 0, w, self.height())
            nxt.show()
            nxt.raise_()
            a1 = QPropertyAnimation(cur, b"geometry", self)
            a1.setDuration(260)
            a1.setEasingCurve(QEasingCurve.Type.OutCubic)
            a1.setStartValue(cur.geometry())
            a1.setEndValue(cur.geometry().translated(-w, 0))
            a2 = QPropertyAnimation(nxt, b"geometry", self)
            a2.setDuration(260)
            a2.setEasingCurve(QEasingCurve.Type.OutCubic)
            a2.setStartValue(nxt.geometry())
            a2.setEndValue(nxt.geometry().translated(-w, 0))
            def _done(c=cur, n=nxt, w=w):
                c.hide()
                c.setGeometry(0, 0, w, self.height())
                n.setGeometry(0, 0, w, self.height())
            a1.finished.connect(_done)
            self._a1, self._a2 = a1, a2
            a1.start(); a2.start()
            self._idx = (self._idx + 1) % len(self._pages)
        except Exception:
            for i, w in enumerate(self._pages):
                w.setVisible(i == self._idx)
