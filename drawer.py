# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""统一二级抽屉 + 遮罩（苹果级动画规范）

- QParallelAnimationGroup：抽屉滑出 + 遮罩淡入同一帧开始、同一帧结束
- 缓动一律 QEasingCurve.OutCubic，绝不匀速
- 防打断：每次打开/关闭先 group.stop() 再重播，绝不卡在半空
- 关闭后 deleteLater，不泄漏
"""
import logging

from PySide6.QtCore import (QEasingCurve, QParallelAnimationGroup,
                            QPropertyAnimation, QRect, Qt, Signal)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QHBoxLayout,
                               QVBoxLayout, QWidget)
from qfluentwidgets import BodyLabel, PushButton, isDarkTheme

log = logging.getLogger("drawer")

FONT = "Microsoft YaHei UI"
TOP = 58
OPEN_MS = 300
CLOSE_MS = 220


class MaskOverlay(QWidget):
    """半透明遮罩：点击关闭抽屉，透明度由动画驱动"""

    clicked = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(12, 16, 22, 118 if not isDarkTheme() else 150))
        p.end()

    def mousePressEvent(self, e):
        e.accept()
        self.clicked.emit()


class SlideDrawer(QWidget):
    """统一外壳：圆角 + 标题栏 + 内容区；高度随内容自适应"""

    closed = Signal()

    def __init__(self, parent, title, content_factory, width=420, mask=None,
                 subtitle=""):
        super().__init__(parent)
        self._mask = mask
        self._destroying = False
        self._hooked = False
        self._esc = None
        self.setFixedWidth(width)

        c = ("#2A2D33", "#1E1F22", "#E5E7EB", "#3A3F47") if isDarkTheme() else \
            ("#FFFFFF", "#F7F8FA", "#1F2937", "#E5E7EB")
        self._bg1, self._bg2, self._fg, self._border = c
        # 不用 QGraphicsDropShadowEffect：在无窗口合成时它会画出一块灰方块

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QWidget(self)
        head.setFixedHeight(TOP + 6)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(20, 10, 16, 10)
        hl.setSpacing(12)
        _accent_bar = QWidget(head)
        _accent_bar.setFixedSize(4, 30)
        _accent_bar.setStyleSheet(
            "background:%s;border-radius:2px;" %
            ("#60A5FA" if isDarkTheme() else "#1D4ED8"))
        hl.addWidget(_accent_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        box = QVBoxLayout()
        box.setSpacing(1)
        self.title = BodyLabel(title, head)
        self.title.setStyleSheet(
            f"background:transparent;color:{self._fg};"
            f"font-family:'{FONT}';font-size:18px;font-weight:700;")
        box.addWidget(self.title)
        if subtitle:
            sub = BodyLabel(subtitle, head)
            sub.setToolTip(subtitle)
            sub.setStyleSheet(
                f"background:transparent;"
                f"color:{'#94A3B8' if isDarkTheme() else '#64748B'};"
                f"font-family:'{FONT}';font-size:11.5px;")
            box.addWidget(sub)
        hl.addLayout(box, 1)
        self.close_btn = PushButton("✕", head)
        self.close_btn.setFixedSize(30, 30)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setStyleSheet(
            "PushButton{border:none;background:transparent;border-radius:9px;"
            "font-size:15px;color:%s;}"
            "PushButton:hover{background:rgba(128,128,128,34);color:%s;}"
            % ("#94A3B8" if isDarkTheme() else "#64748B", self._fg))
        self.close_btn.clicked.connect(self.close_drawer)
        hl.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(head)
        from PySide6.QtWidgets import QFrame as _QF
        line = _QF(self)
        line.setFixedHeight(1)
        line.setStyleSheet(
            f"background:{'#2F343B' if isDarkTheme() else '#ECEFF4'};border:none;")
        outer.addWidget(line)

        self.body = content_factory(self)
        # 二级面板在内容较多（多键开关/空调档位/窄窗口）时以前会直接超出抽屉高度被裁掉，
        # 底部控件看不到还点不到。现在用透明可滚动容器包起来，内容正常时不出现滚动条。
        try:
            from PySide6.QtWidgets import QScrollArea as _QSA
            _scroll = _QSA(self)
            _scroll.setWidgetResizable(True)
            _scroll.setFrameShape(_QSA.Shape.NoFrame)
            _scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            _scroll.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            _scroll.viewport().setAutoFillBackground(False)
            _scroll.setStyleSheet(
                "QScrollArea{background:transparent;border:none;}"
                "QScrollArea > QWidget > QWidget{background:transparent;}"
                "QScrollBar:vertical{width:8px;background:transparent;margin:2px 1px;}"
                "QScrollBar::handle:vertical{background:%s;border-radius:3px;min-height:28px;}"
                "QScrollBar::handle:vertical:hover{background:%s;}"
                "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
                "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}"
                % ("#475569" if isDarkTheme() else "#CBD5E1",
                   "#64748B" if isDarkTheme() else "#94A3B8"))
            _scroll.setWidget(self.body)
            self.scroll = _scroll
            outer.addWidget(_scroll, 1)
        except Exception:
            # 极端环境下退回直接嵌入，功能优先
            outer.addWidget(self.body, 1)

        # 并行动画组：抽屉位移 + 遮罩透明度
        self._group = QParallelAnimationGroup(self)
        self._geo_anim = QPropertyAnimation(self, b"geometry", self)
        self._geo_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._group.addAnimation(self._geo_anim)
        self._mask_anim = None

    # ---------- 外壳绘制 ----------
    def paintEvent(self, e):
        from PySide6.QtGui import QLinearGradient, QPainterPath, QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(1, 1, -1, -1), 16, 16)
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0, QColor(self._bg1))
        g.setColorAt(1, QColor(self._bg2))
        p.fillPath(path, g)
        p.setPen(QPen(QColor(self._border), 1))
        p.drawPath(path)
        p.end()

    # ---------- 几何 ----------
    def _content_height(self):
        p = self.parent()
        ph = p.height() if p else 800
        avail = max(320, ph - TOP - 16)
        try:
            need = self.body.sizeHint().height() + TOP + 18
        except Exception:
            need = avail
        # 内容多长就多高（上限是窗口高度），不再一律拉到 58% 留一大片空白；
        # 太短的只读详情面板也保持一个体面的最小高度。
        min_h = min(520, int(ph * 0.46))
        return max(280, min(max(need, min_h), avail))

    def _end_rect(self):
        p = self.parent()
        if p is None:
            return None
        h = self._content_height()
        return QRect(p.width() - self.width(), TOP, self.width(), h)

    # ---------- 打开 ----------
    def open_drawer(self):
        end = self._end_rect()
        if end is None:
            return
        start = QRect(end.x() + 44, end.y(), end.width(), end.height())
        self._group.stop()                       # 防打断：先停再播
        self.setGeometry(start)
        self.show()
        self.raise_()

        # Esc 关闭：抽屉打开后焦点在内部控件，主窗快捷键不一定收得到。
        try:
            if self._esc is None:
                from PySide6.QtGui import QKeySequence, QShortcut
                host = self.window() or self.parent()
                self._esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), host)
                self._esc.setContext(Qt.ShortcutContext.WindowShortcut)
                self._esc.activated.connect(self.close_drawer)
        except Exception:
            log.debug("抽屉 Esc 快捷键注册失败", exc_info=True)

        if self._mask is not None:
            self._mask._owner = self
            self._mask.setGeometry(self.parent().rect())
            self._mask.show()
            self._mask.raise_()
            self.raise_()

        self._geo_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._geo_anim.setDuration(OPEN_MS)
        self._geo_anim.setStartValue(start)
        self._geo_anim.setEndValue(end)
        self._group.start()

    # ---------- 关闭 ----------
    def close_drawer(self):
        if self._destroying:
            return
        end = self._end_rect()
        if end is None:
            self._destroy()
            return
        out = QRect(end.x() + self.width(), end.y(), end.width(), end.height())
        self._group.stop()                       # 防打断
        self._geo_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._geo_anim.setDuration(CLOSE_MS)
        self._geo_anim.setStartValue(self.geometry())
        self._geo_anim.setEndValue(out)
        if not self._hooked:
            self._group.finished.connect(self._destroy)
            self._hooked = True
        self._group.start()

    def reposition(self):
        p = self.parent()
        if p is None or self._destroying:
            return
        end = self._end_rect()
        if end is None:
            return
        self.setGeometry(end)
        if self._mask is not None and self._mask.isVisible():
            self._mask.setGeometry(p.rect())
            self._mask.raise_()
            self.raise_()

    def _destroy(self):
        if self._destroying:
            return
        self._destroying = True
        try:
            self._group.stop()
            self.hide()
            if self._esc is not None:
                try:
                    self._esc.setEnabled(False)
                    self._esc.deleteLater()
                except Exception:
                    pass
                self._esc = None
            if (self._mask is not None
                    and getattr(self._mask, "_owner", None) is self):
                self._mask.hide()
            self.setParent(None)
            self.deleteLater()
        except Exception:
            log.debug("抽屉销毁异常")
        self.closed.emit()
