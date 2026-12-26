# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""类型页：按设备类型聚合（灯 / 开关 / 传感器 / 摄像头 …）

点一张类型卡 → 回到设备页并只显示该类型；带滑动/淡入动画。
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, FluentIcon, TitleLabel, isDarkTheme

log = logging.getLogger("jiami.type")

# 分类 → 图标桶（图标桶来自 device_catalog）
from device_catalog import BUCKETS, bucket_label, icon_of
from aurora import AuroraBody


def kind_label(category, bucket):
    return category or bucket_label(bucket)
ORDER = ["light", "ac", "switch", "curtain", "camera", "sensor",
         "router", "watch", "scale", "speaker", "box"]


def _c():
    dark = isDarkTheme()
    return {
        "card": "#26282C" if dark else "#FFFFFF",
        "border": "#34373C" if dark else "#EEF0F3",
        "text": "#E5E7EB" if dark else "#111827",
        "sub": "#9CA3AF" if dark else "#6B7280",
        "accent": "#4C8DFF" if dark else "#2563EB",
        "hover": "#2E3136" if dark else "#FAFBFC",
    }


class TypeCard(QWidget):
    clicked = Signal(str)

    def __init__(self, kind: str, label: str, icon_name: str, count: int, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.label = label
        self.count = count
        self._icon_name = icon_name or "QUESTION"
        self._icon = getattr(FluentIcon, icon_name, FluentIcon.QUESTION)
        self._hover = False
        self._pop = 1.0          # 缩放动画因子（不参与布局，只在绘制时缩放）
        self._alive = True       # 卡片被回收时置 False，防止延迟定时器用到已删除对象
        self.setFixedHeight(104)
        self.setMinimumWidth(220)
        self.setMaximumWidth(420)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip("")

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            e.accept()
            self.clicked.emit(self.kind)
            return
        super().mouseReleaseEvent(e)

    def set_pop(self, v):
        if not getattr(self, "_alive", False):
            return
        self._pop = float(v)
        try:
            self.update()
        except RuntimeError:
            self._alive = False

    def animate_in(self, delay=0):
        """卡片放大出现：0.92 → 1.0（延迟触发，但会检查卡片是否已被回收）"""
        try:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(int(delay), self._animate_start)
        except Exception:
            self._pop = 1.0

    def _animate_start(self):
        if not getattr(self, "_alive", False):
            return
        try:
            from PySide6.QtCore import QVariantAnimation, QEasingCurve
            if self.parent() is None:
                return
            self._pop = 0.92
            a = QVariantAnimation(self)
            a.setDuration(200)
            a.setStartValue(0.92)
            a.setEndValue(1.0)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            def step(v):
                if not getattr(self, "_alive", False):
                    return
                self._pop = float(v)
                self.update()
            a.valueChanged.connect(step)
            self._anim = a
            a.start()
        except Exception:
            # 已删除 / C++ 对象失效：安静跳过
            pass

    def dispose(self):
        """回收前调用：断开延迟动画"""
        self._alive = False

    def paintEvent(self, e):
        c = _c()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if abs(getattr(self, "_pop", 1.0) - 1.0) > 0.001:
            p.translate(self.width() / 2, self.height() / 2)
            p.scale(self._pop, self._pop)
            p.translate(-self.width() / 2, -self.height() / 2)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.fillPath(path, QColor(c["hover"] if self._hover else c["card"]))
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawPath(path)

        # 图标底板
        badge = QRectF(16, 26, 44, 44)
        p.setBrush(QColor(c["accent"].replace("#", "")) if False else QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        bg = QColor(c["accent"])
        bg.setAlpha(28)
        p.setBrush(bg)
        p.drawEllipse(badge)
        try:
            from device_icons import paint as _dip, icon_color as _ic
            _map = {"ac": "AC", "light": "LIGHT", "switch": "SWITCH",
                    "plug": "PLUG", "curtain": "CURTAIN", "sensor": "SENSOR",
                    "camera": "CAMERA", "tv": "TV", "speaker": "SPEAKER",
                    "router": "ROUTER", "vacuum": "VACUUM", "fan": "FAN"}
            _kind = _map.get(str(self.kind))
            if _kind:
                _dip(p, _kind, badge.adjusted(11, 11, -11, -11),
                     _ic(_kind, isDarkTheme()))
            elif str(self._icon_name).startswith("X:"):
                from device_card import _draw_custom_icon
                _draw_custom_icon(p, badge.adjusted(9, 9, -9, -9).toRect(),
                                  self._icon_name[2:])
            else:
                self._icon.icon().paint(p, badge.adjusted(10, 10, -10, -10).toRect())
        except Exception:
            pass

        # 名称
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(c["text"]))
        fm = QFontMetrics(f)
        p.drawText(QRectF(72, 24, self.width() - 88, 24),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(self.label, Qt.TextElideMode.ElideRight, self.width() - 88))
        # 数量
        f2 = QFont("Microsoft YaHei UI")
        f2.setPixelSize(11)
        p.setFont(f2)
        p.setPen(QColor(c["sub"]))
        p.drawText(QRectF(72, 50, self.width() - 88, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "%d 台" % self.count)


class TypePage(QWidget):
    """类型总览页"""

    typeSelected = Signal(str)
    toggleRequested = Signal(str, str, bool)
    openRequested = Signal(str)
    scrollStarted = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pageTypes")
        bg = "#1E1F22" if isDarkTheme() else "#F7F8FA"
        self.setStyleSheet(f"background:{bg};")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(24, 18, 24, 10)
        t = TitleLabel("类型", self)
        t.setStyleSheet("font-size:18px;font-weight:600;background:transparent;"
                        f"color:{'#E5E7EB' if isDarkTheme() else '#111827'};")
        head.addWidget(t)
        head.addStretch(1)
        self.hint = CaptionLabel("点一个类型，只看这一类设备", self)
        self.hint.setStyleSheet("background:transparent;font-size:11px;"
                                f"color:{'#9CA3AF' if isDarkTheme() else '#6B7280'};")
        head.addWidget(self.hint)
        root.addLayout(head)

        from PySide6.QtWidgets import QScrollArea
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        try:
            import api as _A
            _dots = bool((_A.load_cfg().get("personalization") or {}).get("dots", False))
        except Exception:
            _dots = False
        self.body = AuroraBody(self.scroll, bg, "#60A5FA" if isDarkTheme() else "#1D4ED8",
                               fast=False, strong=True, dots=_dots)
        self.body.setStyleSheet("background:transparent;")
        self._bl = QVBoxLayout(self.body)
        self._bl.setContentsMargins(24, 6, 24, 24)
        self._bl.setSpacing(12)
        from PySide6.QtWidgets import QGridLayout
        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(12)
        self._grid.setVerticalSpacing(12)
        for _c in range(3):
            self._grid.setColumnStretch(_c, 1)
        self._bl.addLayout(self._grid)
        from PySide6.QtWidgets import QLabel
        self.empty = QLabel("还没有设备\n在米家 App 添加后，回到设备页刷新", self.body)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet(
            "background:transparent;font-size:13px;"
            f"color:{'#9CA3AF' if isDarkTheme() else '#6B7280'};")
        self.empty.hide()
        self._bl.addWidget(self.empty)
        self._cards = []
        self.scroll.setWidget(self.body)
        self.scroll.viewport().setStyleSheet("background:transparent;")
        root.addWidget(self.scroll, 1)

    def set_devices(self, devices):
        from collections import Counter, OrderedDict
        # 按"分类"聚合（吸顶灯/台灯/灯带 分开），图标取桶
        info = OrderedDict()
        for d in devices:
            cat = d.get("category") or bucket_label(d.get("bucket") or d.get("kind"))
            bkt = d.get("bucket") or d.get("kind") or "other"
            info.setdefault(cat, [bkt, 0])
            info[cat][1] += 1
        kinds = list(info.keys())
        if "其他" in kinds:
            kinds.remove("其他")
            kinds.append("其他")
        # 每 10 秒 _apply_view 都会调用这里。旧逻辑不管设备有没有变都销毁重建
        # 全部 TypeCard，并把滚动条强制拉回顶部。分类计数/主题没变就复用现有卡片。
        _sig = tuple(sorted((str(k), str(info[k][0]), int(info[k][1]))
                            for k in kinds)) + (
            bool(isDarkTheme()), int(len(devices)))
        if getattr(self, "_type_sig", None) == _sig and getattr(self, "_cards", None):
            return

        # 清空旧卡前先停掉动画，避免回调打到已删除控件
        try:
            anim = getattr(self, "_cards_anim", None)
            if anim is not None:
                anim.stop()
        except Exception:
            pass
        for w in self._cards:
            try:
                w.dispose()
            except Exception:
                pass
            try:
                self._grid.removeWidget(w)
                w.deleteLater()
            except Exception:
                pass
        self._cards = []

        try:
            self.empty.setVisible(not kinds)
        except Exception:
            pass
        for idx, kind in enumerate(kinds):
            bucket = info[kind][0]
            label = kind
            icon = icon_of(bucket, label)
            card = TypeCard(kind, label, icon, info[kind][1], self.body)
            card.clicked.connect(self.typeSelected.emit)
            row, col = divmod(idx, 3)
            self._grid.addWidget(card, row, col)
            self._cards.append(card)
        for c in self._cards:
            c.set_pop(1.0)
        # 最后一行不足 3 个时，补空占位保持左对齐
        left = (3 - len(kinds) % 3) % 3
        for k in range(left):
            from PySide6.QtWidgets import QWidget as _W
            ph = _W(self.body)
            ph.setFixedHeight(96)
            self._grid.addWidget(ph, len(kinds) // 3, 3 - left + k)


        self.hint.setText("%d 个分类 · %d 台设备 · 点一个分类筛选" % (len(kinds), len(devices)))
        try:
            self.scroll.verticalScrollBar().setValue(0)
        except Exception:
            pass
        self._type_sig = _sig

    def set_devices_provider(self, fn):
        self._provider = fn

    def show_kind(self, kind):
        """在类型页内部打开该类型设备列表（不跳设备页）"""
        try:
            from PySide6.QtWidgets import QPushButton, QScrollArea, QVBoxLayout as _V
            c = _c()
            label = kind
            if getattr(self, "_detail", None) is None:
                d = QWidget(self.body.parentWidget())
                d.setStyleSheet("background:transparent;")
                lay = _V(d)
                lay.setContentsMargins(24, 6, 24, 24)
                lay.setSpacing(8)
                top = QHBoxLayout()
                back = QPushButton("← 返回全部类型", d)
                back.setFixedHeight(30)
                back.clicked.connect(lambda: self.show_overview())
                top.addWidget(back)
                self._detail_title = CaptionLabel("", d)
                self._detail_title.setStyleSheet(
                    "background:transparent;font-size:12px;"
                    f"color:{c['sub']};")
                top.addWidget(self._detail_title, 1)
                lay.addLayout(top)
                _inner = QWidget(d)
                _inner.setStyleSheet("background:transparent;")
                _sa = QScrollArea(d)
                self._detail_scroll = _sa
                self._detail_list = _V(_inner)
                self._detail_list.setContentsMargins(0, 0, 0, 0)
                self._detail_list.setSpacing(8)
                _sa = _sa
                _sa.setWidgetResizable(True)
                _sa.setFrameShape(QScrollArea.Shape.NoFrame)
                _sa.setStyleSheet("QScrollArea{background:transparent;border:none;}")
                _sa.viewport().setStyleSheet("background:transparent;")
                _sa.setWidget(_inner)
                lay.addWidget(_sa, 1)
                d.setGeometry(self.body.geometry())
                d.hide()
                self._detail = d
            self._detail_switches = {}
            # 清空旧列表
            while self._detail_list.count():
                it = self._detail_list.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.hide()
                    w.deleteLater()
            devs = [d2 for d2 in (self._provider() if getattr(self, "_provider", None)
                                  else []) if (d2.get("category") or d2.get("kind")) == kind]
            import device_spec as _S
            devs.sort(key=lambda x: (not _S.as_bool(x.get("isOnline")),
                                     x.get("name") or ""))
            from PySide6.QtWidgets import QLabel
            from qfluentwidgets import SwitchButton
            from device_card import IconBadge
            for idx, d2 in enumerate(devs):
                did = str(d2.get("did") or "")
                row = QWidget(self._detail)
                row.setFixedHeight(64)
                row.setCursor(Qt.CursorShape.PointingHandCursor)
                row.setStyleSheet(
                    f"background:{c['card']};border-radius:12px;")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(14, 8, 14, 8)
                rl.setSpacing(12)
                badge = IconBadge(row)
                try:
                    _cat, _bkt, _ic = _S.category_of(d2)
                    badge.set_icon(_ic)
                except Exception:
                    pass
                rl.addWidget(badge)
                col = QVBoxLayout()
                col.setContentsMargins(0, 0, 0, 0)
                col.setSpacing(1)
                name = QLabel(d2.get("name") or "未知设备", row)
                name.setStyleSheet(f"background:transparent;color:{c['text']};font-size:13px;")
                col.addWidget(name)
                st = QLabel("在线" if d2.get("isOnline") else "离线", row)
                st.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
                col.addWidget(st)
                rl.addLayout(col, 1)
                try:
                    caps = _S.safe_parse(d2, _S.props_of(did))
                    if caps.has_power and _S.as_bool(d2.get("isOnline")):
                        sw = SwitchButton(row)
                        try:
                            sw.setOnText(""); sw.setOffText(""); sw.setText("")
                            sw.setFixedWidth(46)
                        except Exception:
                            pass
                        _ov = d2.get("__on")
                        if isinstance(_ov, str):
                            _ov = _ov.strip().lower() in ("1", "true", "on", "yes", "open", "opened")
                        elif isinstance(_ov, (int, float)) and not isinstance(_ov, bool):
                            _ov = _ov != 0
                        sw.setChecked(bool(_ov))
                        key = (caps.power_keys[0] if getattr(caps, "power_keys", None)
                               else "on")
                        sw.checkedChanged.connect(
                            lambda on, _d=did, _k=key: self.toggleRequested.emit(_d, str(_k), bool(on)))
                        rl.addWidget(sw)
                        try:
                            self._detail_switches[str(did)] = sw
                        except Exception:
                            pass
                except Exception:
                    pass
                row.mousePressEvent = (lambda ev, _d=did: self.openRequested.emit(_d))
                self._detail_list.addWidget(row)
                # 逐行淡入
                try:
                    eff = QGraphicsOpacityEffect(row)
                    eff.setOpacity(0.0)
                    row.setGraphicsEffect(eff)
                    a = QPropertyAnimation(eff, b"opacity", row)
                    a.setDuration(220)
                    a.setStartValue(0.0)
                    a.setEndValue(1.0)
                    a.setEasingCurve(QEasingCurve.Type.OutCubic)
                    from PySide6.QtCore import QTimer as _T
                    _T.singleShot(idx * 35, a.start)
                except Exception:
                    pass
            self._detail_title.setText("%s · %d 台" % (label, len(devs)))
            # 淡入切换
            try:
                self._detail.setGeometry(self.body.geometry())
            except Exception:
                pass
            self._detail.show()
            self._detail.raise_()
            self.body.setVisible(False)
            try:
                from PySide6.QtWidgets import QGraphicsOpacityEffect
                from PySide6.QtCore import QPropertyAnimation, QEasingCurve
                eff = QGraphicsOpacityEffect(self._detail)
                eff.setOpacity(0.0)
                self._detail.setGraphicsEffect(eff)
                a = QPropertyAnimation(eff, b"opacity", self._detail)
                a.setDuration(200)
                a.setStartValue(0.0)
                a.setEndValue(1.0)
                a.setEasingCurve(QEasingCurve.Type.OutCubic)
                a.finished.connect(lambda: self._detail.setGraphicsEffect(None))
                self._detail_anim = a
                a.start()
            except Exception:
                self._detail.setGraphicsEffect(None)
        except Exception:
            log.exception("类型详情失败")

    def set_device_on(self, did, on):
        """控制结果回来时同步类型页里的开关，避免失败后仍显示已切换。"""
        try:
            sw = (getattr(self, "_detail_switches", None) or {}).get(str(did))
            if sw is not None:
                import device_spec as _S2
                sw.blockSignals(True)
                sw.setChecked(_S2.as_bool(on))
                sw.blockSignals(False)
        except Exception:
            pass

    def show_overview(self):
        try:
            if getattr(self, "_detail", None) is not None:
                self._detail.hide()
            self.body.setVisible(True)
        except Exception:
            pass

    def fade_in(self):
        """切换进来时的淡入"""
        try:
            eff = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", self)
            anim.setDuration(220)
            anim.setStartValue(0.4)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda: self.setGraphicsEffect(None))
            self._fade = anim
            anim.start()
        except Exception:
            try:
                self.setGraphicsEffect(None)
            except Exception:
                pass
