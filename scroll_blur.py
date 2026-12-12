# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""滚动区上下边缘毛玻璃（常驻）：用降采样再放大的软模糊，避免 QLabel/特效闪烁"""
from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget


def _soft(img):
    try:
        w = max(1, img.width() // 7)
        h = max(1, img.height() // 2)
        return img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.SmoothTransformation) \
                  .scaled(img.width(), img.height(),
                          Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    except Exception:
        return img


class _Strip(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self._pm = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_image(self, img):
        self._pm = QPixmap.fromImage(img)
        self.update()

    def paintEvent(self, e):
        if self._pm is None or self._pm.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawPixmap(self.rect(), self._pm)
        p.end()


class EdgeBlur(QObject):
    H = 22

    def __init__(self, scroll, prepare=None):
        super().__init__(scroll)
        self.scroll = scroll
        self.prepare = prepare
        self.vp = scroll.viewport()
        self.top = _Strip(scroll)
        self.bottom = _Strip(scroll)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._refresh)
        try:
            scroll.verticalScrollBar().valueChanged.connect(self.schedule)
            scroll.verticalScrollBar().rangeChanged.connect(lambda *_: self.schedule())
        except Exception:
            pass
        self.vp.installEventFilter(self)
        self.schedule()

    def eventFilter(self, obj, ev):
        try:
            if obj is self.vp and ev.type() in (QEvent.Type.Resize, QEvent.Type.Show):
                self.schedule()
        except Exception:
            pass
        return False

    def schedule(self):
        try:
            self._timer.start()
        except Exception:
            pass

    def _refresh(self):
        try:
            if not self.vp.isVisible() or self.vp.width() < 20:
                return
            if self.prepare is not None:
                try:
                    self.prepare()
                except Exception:
                    pass
            pm = self.vp.grab()
            w, h = self.vp.width(), self.vp.height()
            if pm.isNull() or h < self.H * 2:
                return
            img = pm.toImage()
            top = _soft(img.copy(0, 0, w, self.H))
            bot = _soft(img.copy(0, h - self.H, w, self.H))
            self.top.set_image(top)
            self.bottom.set_image(bot)
            fw = self.scroll.width()
            self.top.setGeometry(0, 0, fw, self.H)
            self.bottom.setGeometry(0, self.scroll.height() - self.H, fw, self.H)
            self.top.show(); self.bottom.show()
            self.top.raise_(); self.bottom.raise_()
        except Exception:
            pass
