# -*- coding: utf-8 -*-
"""功能演示：小部件收起、同步、应用锁；只播放动画，不改任何设置。"""
from __future__ import annotations

import math
import os
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (QColor, QFont, QLinearGradient, QMovie, QPainter,
                           QPainterPath, QPen)
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QStackedWidget, QVBoxLayout, QWidget)
try:
    from PySide6.QtMultimedia import QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
except Exception:
    QMediaPlayer = None
    QVideoWidget = None
from qfluentwidgets import PushButton, isDarkTheme


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#1B1E24" if dark else "#FFFFFF",
        "line": "#30353F" if dark else "#E9EDF3",
        "text": "#F2F5FA" if dark else "#0B0F17",
        "sub": "#B4BCC8" if dark else "#5F6B7A",
        "muted": "#8D97A6" if dark else "#8A93A3",
        "field": "#14171D" if dark else "#F5F8FD",
        "accent": "#7BA7FF" if dark else "#2F6BFF",
        "good": "#5FE0B7" if dark else "#12B886",
        "bad": "#FFB4A8" if dark else "#E8590C",
    }


def _ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


class DemoCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "widget"
        self._t0 = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self.update)
        self._timer.start()
        self.setMinimumHeight(330)

    def set_mode(self, mode):
        self.mode = mode
        self._t0 = time.monotonic()
        self.update()

    def replay(self):
        self._t0 = time.monotonic()
        self.update()

    def paintEvent(self, e):
        c = _c()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["field"]))
        p.drawRoundedRect(QRectF(r).adjusted(0, 0, 0, 0), 16, 16)
        t = (time.monotonic() - self._t0) % 5.0
        if self.mode == "widget":
            self._paint_widget(p, c, t)
        elif self.mode == "add":
            self._paint_add(p, c, t)
        elif self.mode == "command":
            self._paint_command(p, c, t)
        elif self.mode == "record":
            self._paint_record(p, c, t)
        elif self.mode == "diagnose":
            self._paint_diagnose(p, c, t)
        elif self.mode == "personal":
            self._paint_personal(p, c, t)
        elif self.mode == "sync":
            self._paint_sync(p, c, t)
        elif self.mode == "observe":
            self._paint_observe(p, c, t)
        elif self.mode == "game":
            self._paint_game(p, c, t)
        elif self.mode == "dnd":
            self._paint_dnd(p, c, t)
        elif self.mode == "hidden":
            self._paint_hidden(p, c, t)
        else:
            self._paint_lock(p, c, t)
        p.end()

    def _paint_observe(self, p, c, t):
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("#050B08"))
        p.drawRoundedRect(QRectF(12, 12, w - 24, h - 24), 12, 12)
        cx, cy = w * 0.47, h * 0.5
        rad = min(w, h) * 0.28
        p.setPen(QPen(QColor(90, 200, 140, 90), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), rad, rad)
        p.drawEllipse(QPointF(cx, cy), rad * 1.18, rad * 1.18)
        for i in range(36):
            a = t * 0.5 + i * math.pi / 18
            rr = rad * (0.55 + 0.4 * math.sin(i * 1.7))
            x = cx + math.cos(a) * rr
            y = cy + math.sin(a) * rr * 0.55
            p.setBrush(QColor(120, 240, 170, 160)); p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(x, y), 1.6, 1.6)
        p.setPen(QPen(QColor(90, 200, 140, 120), 1)); p.setBrush(QColor(8, 18, 12))
        p.drawRoundedRect(QRectF(w - 250, 32, 220, h - 64), 8, 8)
        p.setPen(QPen(QColor("#8FE0B0"))); p.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
        p.drawText(QPointF(w - 236, 54), "SCENE / GROUP / ROOM")
        p.setPen(QPen(QColor("#D8F5E4"))); p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(w - 236, 80), "离家      ARMED")
        p.drawText(QPointF(w - 236, 100), "示例      SAMPLE")
        p.setPen(QPen(QColor("#8FE0B0"))); p.setFont(QFont("Consolas", 8))
        p.drawText(QPointF(w - 236, h - 46), "SPACE   ENERGY   CLIMATE")
        p.setPen(QPen(QColor("#B8CCC1"))); p.setFont(QFont("Microsoft YaHei UI", 10))
        p.drawText(QPointF(30, 40), "拖拽旋转 · 滚轮缩放 · 点击行只读")
        p.setPen(QPen(QColor("#8FA89A"))); p.setFont(QFont("Microsoft YaHei UI", 9))
        p.drawText(QPointF(30, h - 24), "ESC / 右上角退出，带 180ms 淡出")

    def _paint_game(self, p, c, t):
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(c["field"]))
        p.drawRoundedRect(QRectF(12, 12, w - 24, h - 24), 12, 12)
        p.setBrush(QColor("#12161F"))
        p.drawRoundedRect(QRectF(24, 24, w - 48, h - 48), 8, 8)
        p.setPen(QPen(QColor("#7BA7FF"))); p.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
        p.drawText(QPointF(w // 2 - 40, h // 2), "FULLSCREEN GAME")
        alpha = int(210 * max(0.0, 1.0 - (t % 4.0) / 1.6))
        p.setPen(QPen(QColor(255, 255, 255, alpha))); p.setFont(QFont("Microsoft YaHei UI", 10))
        p.drawText(QPointF(40, h - 40), "挂件自动收起 · 刷新降频 · 不抢前台")
        p.setPen(QPen(QColor(c["sub"]))); p.setFont(QFont("Microsoft YaHei UI", 9))
        p.drawText(QPointF(40, 48), "检测：全屏游戏 / 全屏视频 / 无边框最大化媒体")

    def _paint_dnd(self, p, c, t):
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("#161B2A"))
        p.drawRoundedRect(QRectF(w * 0.28, 30, w * 0.44, h - 60), 16, 16)
        p.setBrush(QColor("#232C42"))
        p.drawEllipse(QPointF(w // 2, h * 0.42), 42, 42)
        p.setBrush(QColor("#A9C0FF"))
        p.drawEllipse(QPointF(w // 2 + 8, h * 0.42), 34, 34)
        p.setBrush(QColor("#161B2A"))
        p.drawEllipse(QPointF(w // 2 + 18, h * 0.42 - 8), 30, 30)
        p.setPen(QPen(QColor("#DCE6FF"))); p.setFont(QFont("Consolas", 22, QFont.Weight.Bold))
        p.drawText(QRectF(0, h * 0.58, w, 40), Qt.AlignmentFlag.AlignCenter, "22:00 – 07:00")
        p.setPen(QPen(QColor(c["sub"]))); p.setFont(QFont("Microsoft YaHei UI", 9))
        p.drawText(QRectF(0, h * 0.68, w, 30), Qt.AlignmentFlag.AlignCenter,
                   "免打扰：只静音成功提示，失败/告警仍然显示")
        p.setPen(QPen(QColor(c["muted"]))); p.setFont(QFont("Microsoft YaHei UI", 8))
        p.drawText(QRectF(0, h - 38, w, 20), Qt.AlignmentFlag.AlignCenter,
                   "托盘可临时开启 30 分钟")

    def _paint_hidden(self, p, c, t):
        w, h = self.width(), self.height()
        rows = (("已隐藏设备", "3 台 · 点「已隐藏 3」恢复"),
                ("应用锁", "退出/关窗时输入，忘记可重扫码"),
                ("只读模式", "JIAMI_READONLY=1，所有下发被拦截"),
                ("特殊入口", "离线诊断 · 赞助支持 · 关于 · 观测快捷键"))
        y = 40
        for i, (a, b) in enumerate(rows):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["accent"] if i == 0 else c["field"]))
            p.drawRoundedRect(QRectF(34, y, w - 68, 56), 10, 10)
            p.setPen(QPen(QColor("#FFFFFF") if i == 0 else QColor(c["text"])))
            p.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Bold))
            p.drawText(QPointF(50, y + 24), a)
            p.setPen(QPen(QColor(255, 255, 255, 220) if i == 0 else QColor(c["sub"])))
            p.setFont(QFont("Microsoft YaHei UI", 8.5))
            p.drawText(QPointF(50, y + 43), b)
            y += 66

    def _paint_widget(self, p, c, t):
        w, h = self.width(), self.height()
        # 0-1.0 展开 | 1.0-1.6 收起 | 1.6-2.2 球 | 2.2-3.2 展开 | 其余停
        if t < 1.0:
            k = 0.0
        elif t < 1.6:
            k = _ease((t - 1.0) / 0.6)
        elif t < 2.2:
            k = 1.0
        elif t < 3.2:
            k = 1.0 - _ease((t - 2.2) / 1.0)
        else:
            k = 0.0
        bw = 330 - 270 * k
        bh = 80 - 16 * k
        box = QRectF(w / 2 - bw / 2, h / 2 - bh / 2 - 10, bw, bh)
        path = QPainterPath(); path.addRoundedRect(box, bh / 2, bh / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["accent"]))
        p.drawPath(path)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawPath(path)
        if bw > 150:
            labels = (("客厅灯", "开"), ("空调", "26°"), ("插座", "关"))
            inner = box.adjusted(14, 10, -14, -10)
            cw = (inner.width() - 16) / 3
            for i, (nm, val) in enumerate(labels):
                rr = QRectF(inner.left() + i * (cw + 8), inner.top(), cw, inner.height())
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 36))
                p.drawRoundedRect(rr, 12, 12)
                p.setPen(QColor("#FFFFFF"))
                f = QFont("Microsoft YaHei UI"); f.setPixelSize(11); f.setWeight(QFont.Weight.DemiBold)
                p.setFont(f)
                p.drawText(rr.adjusted(10, 6, -6, -18), Qt.AlignmentFlag.AlignLeft, nm)
                f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(15); f2.setWeight(QFont.Weight.Bold)
                p.setFont(f2)
                p.drawText(rr.adjusted(10, 24, -6, -4), Qt.AlignmentFlag.AlignLeft, val)
        else:
            p.setPen(QColor("#FFFFFF"))
            f = QFont("Microsoft YaHei UI"); f.setPixelSize(22); f.setWeight(QFont.Weight.Bold)
            p.setFont(f)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, "3")
        p.setPen(QColor(c["sub"]))
        f = QFont("Microsoft YaHei UI"); f.setPixelSize(12); p.setFont(f)
        p.drawText(QRectF(0, h - 42, w, 22), Qt.AlignmentFlag.AlignCenter,
                   "鼠标移开自动收起，移上去展开")

    def _paint_add(self, p, c, t):
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2 - 16
        # 工具页卡片
        card = QRectF(cx - 220, cy - 104, 440, 74)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(c["bg"]))
        p.drawRoundedRect(card, 14, 14)
        p.setPen(QColor(c["text"])); f = QFont("Microsoft YaHei UI"); f.setPixelSize(13); f.setWeight(QFont.Weight.DemiBold); p.setFont(f)
        p.drawText(card.adjusted(16, 12, -90, -38), Qt.AlignmentFlag.AlignLeft, "桌面挂件")
        p.setPen(QColor(c["muted"])); f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(10); p.setFont(f2)
        p.drawText(card.adjusted(16, 36, -90, -10), Qt.AlignmentFlag.AlignLeft, "悬浮卡片 / 小部件")
        btn = QRectF(cx + 104, cy - 88, 98, 30)
        pulse = 0.5 + 0.5 * math.sin(t * 4)
        p.setBrush(QColor(c["accent"])); p.drawRoundedRect(btn, 9, 9)
        p.setPen(QColor("#FFFFFF")); f3 = QFont("Microsoft YaHei UI"); f3.setPixelSize(10); p.setFont(f3)
        p.drawText(btn, Qt.AlignmentFlag.AlignCenter, "＋ 添加小部件")
        # 下拉菜单
        if t % 5 > 1.2:
            menu = QRectF(cx + 90, cy - 48, 180, 122)
            p.setPen(QPen(QColor(c["line"]), 1)); p.setBrush(QColor(c["bg"]))
            p.drawRoundedRect(menu, 10, 10)
            p.setPen(QColor(c["text"])); p.setFont(f2)
            for i, txt in enumerate(("设备概览", "电子时钟", "便签", "猜拳 / 骰子")):
                p.drawText(QRectF(menu.left()+12, menu.top()+8+i*27, menu.width()-24, 24),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt)
        # 新卡片掉落
        k = max(0.0, min(1.0, (t % 5 - 2.0) / 0.8))
        if k > 0:
            cc = QRectF(cx - 130, cy + 52 - 20 * (1 - k), 260, 78)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(c["accent"]))
            p.drawRoundedRect(cc, 15, 15)
            p.setPen(QColor("#FFFFFF")); p.setFont(f)
            p.drawText(cc.adjusted(16, 10, -16, -40), Qt.AlignmentFlag.AlignLeft, "设备概览")
            p.setFont(f2)
            p.drawText(cc.adjusted(16, 38, -16, -10), Qt.AlignmentFlag.AlignLeft, "总设备 39 · 在线 21")
        p.setPen(QColor(c["sub"])); p.setFont(f2)
        p.drawText(QRectF(0, h - 42, w, 22), Qt.AlignmentFlag.AlignCenter,
                   "点「添加小部件」或右键，可随时固定 / 删除 / 清空")

    def _paint_command(self, p, c, t):
        w, h = self.width(), self.height()
        box = QRectF(w/2 - 235, h/2 - 92, 470, 190)
        p.setPen(QPen(QColor(c["line"]), 1)); p.setBrush(QColor(c["bg"]))
        p.drawRoundedRect(box, 16, 16)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(c["field"]))
        p.drawRoundedRect(box.adjusted(16, 16, -16, -134), 9, 9)
        p.setPen(QColor(c["text"])); f = QFont("Microsoft YaHei UI"); f.setPixelSize(14); p.setFont(f)
        shown = "打开客厅大灯" if t % 5 > 1.0 else "打开客厅"
        p.drawText(box.adjusted(30, 16, -30, -134), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)
        p.setPen(QColor(c["muted"])); f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(10); p.setFont(f2)
        p.drawText(box.adjusted(30, 46, -30, -104), Qt.AlignmentFlag.AlignLeft, "口令快捷键唤出 · 说或打字")
        rows = ("打开 客厅大灯", "关闭 客厅大灯", "打开 主卧空调")
        for i, txt in enumerate(rows):
            rr = QRectF(box.left()+16, box.top()+82+i*30, box.width()-32, 26)
            if i == 0 and t % 5 > 1.8:
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(47, 107, 255, 28))
                p.drawRoundedRect(rr, 7, 7)
            p.setPen(QColor(c["text"] if i == 0 else c["sub"])); p.setFont(f2)
            p.drawText(rr.adjusted(8, 0, -8, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt)
        if t % 5 > 3.2:
            p.setPen(QColor(c["good"])); p.setFont(f)
            p.drawText(QRectF(box.left(), box.bottom()-30, box.width(), 24),
                       Qt.AlignmentFlag.AlignCenter, "✓ 已执行")

    def _paint_record(self, p, c, t):
        w, h = self.width(), self.height()
        box = QRectF(w/2 - 235, h/2 - 100, 470, 210)
        p.setPen(QPen(QColor(c["line"]), 1)); p.setBrush(QColor(c["bg"]))
        p.drawRoundedRect(box, 16, 16)
        p.setPen(QColor(c["text"])); f = QFont("Microsoft YaHei UI"); f.setPixelSize(16); f.setWeight(QFont.Weight.DemiBold); p.setFont(f)
        p.drawText(box.adjusted(18, 12, -18, -172), Qt.AlignmentFlag.AlignLeft, "记录")
        rows = (("客厅大灯", "开启", c["good"]), ("主卧空调", "关闭", c["accent"]),
                ("回家", "场景执行", c["bad"]))
        for i, (name, act, color) in enumerate(rows):
            rr = QRectF(box.left()+16, box.top()+58+i*44, box.width()-32, 36)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(c["field"]))
            p.drawRoundedRect(rr, 8, 8)
            p.setBrush(QColor(color)); p.drawEllipse(QPointF(rr.left()+14, rr.center().y()), 3.5, 3.5)
            p.setPen(QColor(c["text"])); f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(11); p.setFont(f2)
            p.drawText(rr.adjusted(26, 0, -70, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)
            p.setPen(QColor(c["sub"])); p.drawText(rr.adjusted(0, 0, -12, 0),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, act)
        p.setPen(QColor(c["muted"])); p.setFont(f2)
        p.drawText(QRectF(0, h-42, w, 20), Qt.AlignmentFlag.AlignCenter,
                   "设备、场景、同步、异常都在本机记录里")

    def _paint_diagnose(self, p, c, t):
        w, h = self.width(), self.height()
        box = QRectF(w/2 - 240, h/2 - 100, 480, 210)
        p.setPen(QPen(QColor(c["line"]), 1)); p.setBrush(QColor(c["bg"]))
        p.drawRoundedRect(box, 16, 16)
        p.setPen(QColor(c["text"])); f = QFont("Microsoft YaHei UI"); f.setPixelSize(16); f.setWeight(QFont.Weight.DemiBold); p.setFont(f)
        p.drawText(box.adjusted(18, 12, -18, -172), Qt.AlignmentFlag.AlignLeft, "离线诊断")
        p.setPen(QColor(c["good"])); f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(10); p.setFont(f2)
        p.drawText(box.adjusted(18, 42, -18, -142), Qt.AlignmentFlag.AlignLeft,
                   "米家云：连接正常 · 88ms")
        rr = QRectF(box.left()+16, box.top()+72, box.width()-32, 84)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(c["field"])); p.drawRoundedRect(rr, 10, 10)
        p.setBrush(QColor(c["bad"])); p.drawEllipse(QPointF(rr.left()+14, rr.top()+20), 3.5, 3.5)
        p.setPen(QColor(c["text"])); p.setFont(f2)
        p.drawText(rr.adjusted(26, 8, -12, -58), Qt.AlignmentFlag.AlignLeft, "路由器插座")
        p.setPen(QColor(c["sub"]))
        p.drawText(rr.adjusted(26, 30, -12, -20), Qt.AlignmentFlag.AlignLeft,
                   "副卧 · 最后在线 2 小时前")
        p.setPen(QColor(c["accent"])); p.drawText(rr.adjusted(12, 54, -16, 0),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, "复制报告")
        p.setPen(QColor(c["muted"]))
        # 演示画面不写功能说明

    def _paint_personal(self, p, c, t):
        w, h = self.width(), self.height()
        center = QPointF(w/2 - 80, h/2 - 6)
        colors = ("#2F6BFF", "#12B886", "#7C5CFF", "#F59E0B", "#EC4899")
        col = QColor(colors[int(t / 1.2) % len(colors)])
        rr = 46 + 10 * math.sin(t * 2.0)
        p.setPen(Qt.PenStyle.NoPen)
        for a, rad in ((18, rr*2.0), (30, rr*1.4), (70, rr)):
            cc = QColor(col); cc.setAlpha(a)
            p.setBrush(cc); p.drawEllipse(center, rad, rad)
        p.setBrush(QColor(col)); p.drawEllipse(center, 20, 20)
        p.setPen(QColor(c["text"])); f = QFont("Microsoft YaHei UI"); f.setPixelSize(14); f.setWeight(QFont.Weight.DemiBold); p.setFont(f)
        p.drawText(QRectF(w/2+20, h/2-70, 230, 24), Qt.AlignmentFlag.AlignLeft, "个性化 · 实时预览")
        p.setPen(QColor(c["sub"])); f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(10); p.setFont(f2)
        labels = ("颜色 / 大小 / 亮度", "呼吸速度 / 幅度", "背景氛围 / 数值动画")
        for i, txt in enumerate(labels):
            p.drawText(QRectF(w/2+20, h/2-32+i*26, 250, 22),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt)
        p.setPen(QColor(c["muted"]))
        # 演示画面不写设置说明

    def _paint_sync(self, p, c, t):
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2 - 20
        # 云
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["accent"]))
        p.drawEllipse(QPointF(cx - 24, cy - 18), 24, 20)
        p.drawEllipse(QPointF(cx + 10, cy - 24), 28, 24)
        p.drawEllipse(QPointF(cx + 34, cy - 10), 20, 18)
        p.drawRoundedRect(QRectF(cx - 44, cy - 12, 82, 34), 14, 14)
        # 下方手机
        phone = QRectF(cx - 34, cy + 46, 68, 96)
        p.setBrush(QColor(c["bg"]))
        p.setPen(QPen(QColor(c["line"]), 2))
        p.drawRoundedRect(phone, 14, 14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["accent"]))
        p.drawRoundedRect(phone.adjusted(10, 22, -10, -16), 6, 6)
        # 传输点
        for i in range(3):
            ph = (t * 0.7 + i / 3.0) % 1.0
            y = cy + 24 + ph * 100
            a = int(200 * (1 - abs(ph - 0.5) * 2))
            p.setBrush(QColor(c["accent"].red() if hasattr(c["accent"], "red") else 47,
                              107, 255, max(0, a)))
            p.drawEllipse(QPointF(cx, y), 4, 4)
        p.setPen(QColor(c["text"]))
        f = QFont("Microsoft YaHei UI"); f.setPixelSize(14); f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(QRectF(0, h - 64, w, 22), Qt.AlignmentFlag.AlignCenter, "设备已同步 · 39 台")
        p.setPen(QColor(c["muted"]))
        f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(11); p.setFont(f2)
        p.drawText(QRectF(0, h - 42, w, 20), Qt.AlignmentFlag.AlignCenter,
                   "云端增删约 10 秒内自动同步")

    def _paint_lock(self, p, c, t):
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2 - 20
        unlocked = t % 5 > 2.4
        body = QRectF(cx - 54, cy - 12, 108, 82)
        p.setPen(QPen(QColor(c["accent"]), 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if unlocked:
            p.drawArc(QRectF(cx - 30, cy - 64, 60, 70), 0, 180 * 16)
        else:
            p.drawArc(QRectF(cx - 30, cy - 58, 60, 66), 0, 180 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["accent"]))
        p.drawRoundedRect(body, 16, 16)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(cx, cy + 22), 7, 7)
        p.drawRoundedRect(QRectF(cx - 3, cy + 22, 6, 18), 3, 3)
        p.setPen(QColor(c["text"]))
        f = QFont("Microsoft YaHei UI"); f.setPixelSize(15); f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(QRectF(0, h - 70, w, 24), Qt.AlignmentFlag.AlignCenter,
                   "应用锁 · 解锁成功" if unlocked else "应用锁 · 需要密码")


class DemoDialog(QDialog):
    MODES = (("guide", "真实界面"), ("widget", "小部件收起"), ("add", "新增小部件"),
             ("command", "口令台"), ("record", "记录"),
             ("diagnose", "离线诊断"), ("personal", "个性化"),
             ("sync", "同步"), ("lock", "应用锁"),
             ("observe", "观测模式"), ("game", "游戏/全屏"),
             ("dnd", "免打扰"), ("hidden", "隐藏/特殊"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.resize(920, 680)
        c = _c()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        card = QFrame(self)
        card.setObjectName("demoCard")
        card.setStyleSheet(
            f"#demoCard{{background:{c['bg']};border:1px solid {c['line']};"
            "border-radius:20px;}")
        root.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        left = QVBoxLayout(); left.setSpacing(2)
        title = QLabel("功能演示", card)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:22px;font-weight:700;")
        sub = QLabel("真实界面与交互演示", card)
        sub.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11.5px;")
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

        modes = QGridLayout()
        modes.setHorizontalSpacing(6)
        modes.setVerticalSpacing(6)
        self._btns = {}
        for i, (key, label) in enumerate(self.MODES):
            b = PushButton(label, card)
            b.setFixedHeight(28)
            b.clicked.connect(lambda _=False, k=key: self._set_mode(k))
            modes.addWidget(b, i // 5, i % 5)
            self._btns[key] = b
        lay.addLayout(modes)

        self.view = QStackedWidget(card)
        self.canvas = DemoCanvas(self.view)
        self.movie_label = QLabel(self.view)
        self.movie_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.movie_label.setStyleSheet("background:transparent;")
        self.movie = None
        self.player = None
        self.video_widget = None
        _mp4 = os.path.join(os.path.dirname(__file__), "assets", "guide_demo.mp4")
        self.video_page = None
        if QMediaPlayer is not None and os.path.exists(_mp4):
            try:
                self.video_page = QWidget(self.view)
                self.video_page.setStyleSheet("background:#F5F8FD;border-radius:12px;")
                vl = QVBoxLayout(self.video_page)
                vl.setContentsMargins(0, 0, 0, 0)
                vl.addStretch(1)
                self.video_widget = QVideoWidget(self.video_page)
                self.video_widget.setFixedSize(780, 439)
                self.video_widget.setStyleSheet("background:#F5F8FD;border-radius:12px;")
                vl.addWidget(self.video_widget, 0, Qt.AlignmentFlag.AlignCenter)
                vl.addStretch(1)
                self.player = QMediaPlayer(self)
                self.player.setVideoOutput(self.video_widget)
                self.player.setSource(QUrl.fromLocalFile(_mp4))
                self.player.mediaStatusChanged.connect(self._video_status)
                self.view.addWidget(self.video_page)
            except Exception:
                self.player = None
        if self.player is None:
            _gif = os.path.join(os.path.dirname(__file__), "assets", "guide_demo.gif")
            try:
                if os.path.exists(_gif):
                    self.movie = QMovie(_gif)
                    self.movie.setScaledSize(QSize(760, 484))
                    self.movie_label.setMovie(self.movie)
                else:
                    self.movie_label.setText("真实界面演示缺失")
            except Exception:
                self.movie = None
            self.view.addWidget(self.movie_label)
        self.view.addWidget(self.canvas)
        lay.addWidget(self.view, 1)

        foot = QHBoxLayout()
        replay = PushButton("重播", card)
        replay.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:11px;"
            f"color:{c['sub']};}}"
            f"QPushButton:hover{{color:{c['accent']};}}")
        def _replay():
            if self.canvas.mode == "guide":
                self._set_mode("guide")
            else:
                self.canvas.replay()
        replay.clicked.connect(_replay)
        foot.addWidget(replay)
        foot.addStretch(1)
        # 只保留右上角关闭，避免两个关闭按钮
        lay.addLayout(foot)
        self._set_mode("guide")

    def _set_mode(self, key):
        if key == "guide":
            self.canvas.mode = "guide"
            if self.player is not None and self.video_page is not None:
                self.view.setCurrentWidget(self.video_page)
                try:
                    self.player.setPosition(0); self.player.play()
                except Exception:
                    pass
            else:
                self.view.setCurrentWidget(self.movie_label)
                try:
                    if self.movie is not None:
                        self.movie.stop(); self.movie.start()
                except Exception:
                    pass
        else:
            try:
                if self.movie is not None:
                    self.movie.stop()
                if self.player is not None:
                    self.player.pause()
            except Exception:
                pass
            self.view.setCurrentWidget(self.canvas)
            self.canvas.set_mode(key)
        c = _c()
        for k, b in self._btns.items():
            if k == key:
                b.setStyleSheet(
                    f"QPushButton{{background:{c['accent']};color:#FFFFFF;"
                    "border:none;border-radius:8px;padding:0 8px;font-size:10.5px;}")
            else:
                b.setStyleSheet(
                    "QPushButton{background:transparent;border:1px solid "
                    f"{c['line']};border-radius:8px;padding:0 8px;font-size:10.5px;"
                    f"color:{c['sub']};}}")

    def _video_status(self, status):
        try:
            if status == QMediaPlayer.MediaStatus.EndOfMedia:
                self.player.setPosition(0)
                self.player.play()
        except Exception:
            pass

    def closeEvent(self, e):
        try:
            if self.player is not None:
                self.player.stop()
        except Exception:
            pass
        super().closeEvent(e)

    def show_centered(self):
        try:
            if self.parent() is not None:
                g = self.parent().frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
        except Exception:
            pass
        return self.exec()
