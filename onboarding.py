# -*- coding: utf-8 -*-
"""首次进入的四步引导：半透明遮罩 + 导航高亮 + 卡片说明。"""
from __future__ import annotations

from PySide6.QtCore import (QEasingCurve, QPoint, QPropertyAnimation, QRectF,
                             Qt, QTimer, QVariantAnimation)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, isDarkTheme

VERSION = 2

NAV_LABELS = ["总览", "设备", "房间", "智能", "类型", "工具"]

STEPS = [
    ("先看总览", "温度、湿度、功率按你家里实际设备显示。", 0, "page_dashboard"),
    ("设备都在这里", "点卡片控制，右键可以重命名、置顶、隐藏，或者设置控制关系。", 1, "page_devices"),
    ("房间栏会记住你", "左键切换房间，右键把房间加入快捷栏；更多里还有没铺出来的房间。", 2, "page_devices"),
    ("场景可以一键执行", "回家、离家不用逐个点；场景卡还能绑定全局热键。", 3, "page_smart"),
    ("按类型快速找设备", "灯、插座、传感器、摄像头分开看，点类型只显示这一类。", 4, "page_types"),
    ("工具页收好细节", "桌面挂件、定时任务、口令台；用口令快捷键唤出口令窗；功能演示可看小部件、同步、应用锁。", 5, "page_tools"),
    ("小部件也能收回来", "悬浮小部件右键可取消固定或删除；列表空白处右键或挂件管理可清空全部。", 5, "page_tools"),
    ("锁与同步", "应用锁可选退出或关窗时输入；云端设备增删约 10 秒内同步。", 5, "page_tools"),
]


class OnboardingOverlay(QWidget):
    def __init__(self, win):
        super().__init__(win)
        self._win = win
        self._i = 0
        self.setObjectName("onboardingOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setGeometry(win.rect())
        self.setCursor(Qt.CursorShape.ArrowCursor)

        self._card = QFrame(self)
        self._card.setObjectName("onboardingCard")
        self._card.setFixedWidth(620)
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(10)
        self._step = QLabel("", self._card)
        self._step.setStyleSheet("background:transparent;font-size:11px;font-weight:600;")
        self._title = QLabel("", self._card)
        self._title.setStyleSheet("background:transparent;font-size:23px;font-weight:600;")
        self._desc = QLabel("", self._card)
        self._desc.setWordWrap(True)
        self._desc.setStyleSheet("background:transparent;font-size:12.5px;")
        self._dots = QLabel("", self._card)
        self._dots.setStyleSheet("background:transparent;font-size:16px;letter-spacing:7px;")
        row = QHBoxLayout()
        self._skip = PushButton("跳过", self._card)
        self._skip.clicked.connect(self._finish)
        self._next = PushButton("下一步", self._card)
        self._next.clicked.connect(self._advance)
        row.addWidget(self._skip)
        row.addStretch(1)
        row.addWidget(self._next)
        lay.addWidget(self._step)
        lay.addWidget(self._title)
        lay.addWidget(self._desc)
        lay.addSpacing(4)
        lay.addLayout(row)
        lay.addWidget(self._dots, 0, Qt.AlignmentFlag.AlignHCenter)
        self._spot = QRectF()
        self._spot_from = QRectF()
        self._spot_to = QRectF()
        self._spot_anim = QVariantAnimation(self)
        self._spot_anim.setDuration(380)
        self._spot_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._spot_anim.valueChanged.connect(self._on_spot_value)
        self._apply_theme()
        self._render()
        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(0.0)
        self.setGraphicsEffect(self._fx)
        self._op = QPropertyAnimation(self._fx, b"opacity", self)
        self._op.setDuration(260)
        self._op.setStartValue(0.0)
        self._op.setEndValue(1.0)
        self._op.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._op.start()
        QTimer.singleShot(320, self._switch_page)

    def _apply_theme(self):
        dark = isDarkTheme()
        text = "#F2F5FA" if dark else "#111827"
        sub = "#B9C4D6" if dark else "#5F6B7A"
        card = "rgba(22,26,34,246)" if dark else "rgba(255,255,255,248)"
        border = "rgba(255,255,255,30)" if dark else "rgba(15,23,42,18)"
        self._card.setStyleSheet(
            f"QFrame#onboardingCard{{background:{card};border:1px solid {border};border-radius:20px;}}")
        self._step.setStyleSheet(f"background:transparent;color:#2F6BFF;font-size:11px;font-weight:600;")
        self._title.setStyleSheet(f"background:transparent;color:{text};font-size:23px;font-weight:600;")
        self._desc.setStyleSheet(f"background:transparent;color:{sub};font-size:12.5px;")
        self._dots.setStyleSheet(f"background:transparent;color:{sub};font-size:16px;letter-spacing:7px;")
        self._skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip.setStyleSheet(
            f"QPushButton{{background:transparent;border:none;color:{sub};"
            "font-size:12px;padding:6px 8px;}"
            "QPushButton:hover{color:#2F6BFF;}")
        self._next.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next.setStyleSheet(
            "QPushButton{background:#2F6BFF;color:#FFFFFF;border:none;"
            "border-radius:9px;padding:7px 20px;font-size:12px;font-weight:600;}"
            "QPushButton:hover{background:#1D4ED8;}"
            "QPushButton:pressed{background:#1E40AF;}")

    def _target_rect(self, idx):
        idx = int(idx)
        # 第三步直接框房间栏，而不是框导航里的「房间」
        if idx == 2:
            try:
                rs = self._win.page_devices.room_scroll
                p = self.mapFromGlobal(rs.mapToGlobal(QPoint(0, 0)))
                return QRectF(p.x() - 4, p.y() - 4, rs.width() + 8, rs.height() + 8)
            except Exception:
                pass
        try:
            nav = self._win.navigationInterface
            label = NAV_LABELS[idx] if 0 <= idx < len(NAV_LABELS) else "总览"
            for w in nav.findChildren(QWidget):
                try:
                    if str(w.text()) == label and w.isVisible():
                        p = self.mapFromGlobal(w.mapToGlobal(QPoint(0, 0)))
                        return QRectF(p.x() - 5, p.y() - 5, w.width() + 10, w.height() + 10)
                except Exception:
                    continue
        except Exception:
            pass
        return QRectF(6, 92, 210, 36)

    def _render(self):
        if self._i >= len(STEPS):
            self._finish(); return
        title, desc, nav_idx, page = STEPS[self._i]
        self._step.setText(f"第 {self._i + 1} 步 / {len(STEPS)}  ·  {page.replace('page_', '').upper()}")
        self._title.setText(title)
        self._desc.setText(desc)
        self._dots.setText("●" * (self._i + 1) + "○" * (len(STEPS) - self._i - 1))
        self._next.setText("完成" if self._i == len(STEPS) - 1 else "下一步")
        self._nav_idx = nav_idx
        self._card.adjustSize()
        x = (self.width() - self._card.width()) // 2
        y = self.height() - self._card.height() - 56
        self._card.move(max(20, x), max(20, y))
        self._animate_spot(self._target_rect(nav_idx))
        self.update()

    def _on_spot_value(self, v):
        try:
            t = float(v)
            self._spot = QRectF(
                self._spot_from.x() + (self._spot_to.x() - self._spot_from.x()) * t,
                self._spot_from.y() + (self._spot_to.y() - self._spot_from.y()) * t,
                self._spot_from.width() + (self._spot_to.width() - self._spot_from.width()) * t,
                self._spot_from.height() + (self._spot_to.height() - self._spot_from.height()) * t)
            self.update()
        except Exception:
            pass

    def _animate_spot(self, target):
        try:
            target = QRectF(target)
            if self._spot.isNull():
                self._spot = target
                self.update()
                return
            self._spot_anim.stop()
            self._spot_from = QRectF(self._spot)
            self._spot_to = target
            self._spot_anim.setStartValue(0.0)
            self._spot_anim.setEndValue(1.0)
            self._spot_anim.start()
        except Exception:
            pass

    def _switch_page(self):
        try:
            page = getattr(self._win, STEPS[self._i][3], None)
            if page is not None:
                self._win.switchTo(page)
                self.raise_()
                QTimer.singleShot(120, self.raise_)
        except Exception:
            pass

    def _advance(self):
        self._i += 1
        if self._i >= len(STEPS):
            self._finish(); return
        self._render()
        QTimer.singleShot(80, self._switch_page)

    def _finish(self):
        if getattr(self, "_done", False):
            return
        self._done = True
        try:
            import api as A
            cfg = A.load_cfg()
            cfg["onboarding_version"] = VERSION
            A.save_cfg(cfg)
        except Exception:
            pass
        try:
            fx = QGraphicsOpacityEffect(self)
            fx.setOpacity(1.0)
            self.setGraphicsEffect(fx)
            self._fade = QPropertyAnimation(fx, b"opacity", self)
            self._fade.setDuration(180)
            self._fade.setStartValue(1.0)
            self._fade.setEndValue(0.0)
            self._fade.finished.connect(self.deleteLater)
            self._fade.start()
        except Exception:
            self.deleteLater()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        dark = isDarkTheme()
        p.fillRect(self.rect(), QColor(6, 10, 18, 150 if dark else 92))
        tr = QRectF(self._spot) if not self._spot.isNull() else self._target_rect(
            getattr(self, "_nav_idx", 0))
        tr = tr.adjusted(-8, -8, 8, 8)
        g = QColor(47, 107, 255, 48)
        p.setPen(QPen(QColor(47, 107, 255, 220), 3.0))
        p.setBrush(g)
        p.drawRoundedRect(tr, 17, 17)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(47, 107, 255, 28))
        p.drawRoundedRect(tr.adjusted(-7, -7, 7, 7), 22, 22)
        p.end()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.setGeometry(self._win.rect())
        if hasattr(self, "_spot") and not self._spot.isNull():
            self._spot = self._target_rect(getattr(self, "_nav_idx", 0))
        self._card.adjustSize()
        x = (self.width() - self._card.width()) // 2
        y = self.height() - self._card.height() - 56
        self._card.move(max(20, x), max(20, y))
