# -*- coding: utf-8 -*-
"""独立单设备桌面卡：空调、灯、窗帘各一张卡，直接调。

这是“桌面挂件”的另一种形态：不是设备列表小条，而是一张常驻卡片。
所有控制都通过 App 的 widget 命令入口，继续走在线/能力/只读/二次确认检查。
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPushButton,
                               QVBoxLayout, QWidget)
from qfluentwidgets import isDarkTheme


def _font(size, weight=QFont.Weight.Normal):
    f = QFont("Microsoft YaHei UI")
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


def _num(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return float(default)


class DeviceFloatCard(QWidget):
    powerRequested = Signal(bool)
    valueRequested = Signal(str, object)
    openRequested = Signal()
    moved = Signal()
    removed = Signal()

    W, H = 320, 196

    def __init__(self, item, parent=None):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.Tool
                            | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.W, self.H)
        self.setMouseTracking(True)
        self.item = dict(item or {})
        self._drag = None
        self._moved = False
        self._close = QRectF(self.W - 34, 12, 22, 22)
        self._power = QRectF(self.W - 94, self.H - 42, 78, 26)
        self._minus = QRectF(20, self.H - 44, 30, 28)
        self._plus = QRectF(142, self.H - 44, 30, 28)
        self._hover = None
        self._accent_key = "blue"
        self.setToolTip("拖动移动 · 卡片内直接控制 · 右键移除")

    # ---------- 数据 ----------
    def set_item(self, item):
        self.item = dict(item or {})
        self.update()

    def set_accent(self, name):
        """跟随桌面挂件的外观主题色。"""
        try:
            from desktop_widget import WIDGET_ACCENTS
            self._accent_key = str(name) if str(name) in WIDGET_ACCENTS else "blue"
        except Exception:
            self._accent_key = "blue"
        self.update()

    def _prop(self):
        r = self.item.get("ranges") or {}
        props = self.item.get("props") or {}
        if r.get("temp") or "target-temperature" in props:
            return "target-temperature", "temp", "°C", 0.5
        if r.get("brightness"):
            return "brightness", "brightness", "%", 5
        if r.get("position"):
            return "target-position", "position", "%", 10
        return "", "", "", 0

    def _value(self):
        prop, key, unit, step = self._prop()
        if not prop:
            return None
        props = self.item.get("props") or {}
        aliases = {
            "target-temperature": ("target-temperature", "target_temperature", "target-temp", "temp"),
            "brightness": ("brightness", "brightness-level", "brightness_level"),
            "target-position": ("target-position", "target_position", "position"),
        }
        v = None
        for _k in aliases.get(prop, (prop,)):
            v = props.get(_k)
            if v is not None:
                break
        if v is None:
            rng = (self.item.get("ranges") or {}).get(key) or []
            if len(rng) >= 2:
                try:
                    v = (float(rng[0]) + float(rng[1])) / 2
                except Exception:
                    v = 0
        return _num(v, 0)

    def _range(self):
        _p, key, _u, _s = self._prop()
        r = (self.item.get("ranges") or {}).get(key) or []
        if len(r) >= 2:
            try:
                return float(r[0]), float(r[1]), (float(r[2]) if len(r) > 2 else 0)
            except Exception:
                pass
        return 0.0, 100.0, 0.0

    def _online(self):
        v = self.item.get("online", True)
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "on", "yes")
        return bool(v)

    # ---------- 绘制 ----------
    def paintEvent(self, e):
        dark = isDarkTheme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(1, 1, self.W - 2, self.H - 2), 18, 18)
        bg = QColor("#0B1220" if dark else "#FFFFFF")
        p.fillPath(path, bg)
        p.setPen(QPen(QColor(255, 255, 255, 36) if dark
                      else QColor(15, 23, 42, 22), 1))
        p.drawPath(path)

        try:
            from desktop_widget import widget_accent
            accent = widget_accent(getattr(self, "_accent_key", "blue"), dark)
        except Exception:
            accent = QColor("#6EA8FE" if dark else "#2563EB")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(20, 20, 3, 18), 1.5, 1.5)

        name = str(self.item.get("name") or "设备")
        p.setPen(QColor("#F4F7FC" if dark else "#111827"))
        p.setFont(_font(15, QFont.Weight.DemiBold))
        p.drawText(QRectF(31, 16, self.W - 72, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   name)
        online = bool(self.item.get("online", True))
        sub = str(self.item.get("sub") or ("在线" if online else "离线"))
        p.setPen(QColor("#6EE7B7" if online else "#FCA5A5"))
        p.setFont(_font(9.5, QFont.Weight.Medium))
        p.drawText(QRectF(31, 42, self.W - 56, 16),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   ("● 在线 · " if online else "● 离线 · ") + sub)

        # 关闭
        p.setPen(QPen(QColor(255, 255, 255, 90) if dark
                      else QColor(15, 23, 42, 100), 1.2))
        p.drawLine(QPointF(self._close.left() + 7, self._close.top() + 7),
                   QPointF(self._close.right() - 7, self._close.bottom() - 7))
        p.drawLine(QPointF(self._close.right() - 7, self._close.top() + 7),
                   QPointF(self._close.left() + 7, self._close.bottom() - 7))

        prop, key, unit, step = self._prop()
        v = self._value()
        if v is not None:
            p.setPen(QColor("#F4F7FC" if dark else "#111827"))
            p.setFont(_font(38, QFont.Weight.Light))
            txt = ("%.0f" % v) if key in ("brightness", "position") else ("%.1f" % v)
            p.drawText(QRectF(20, 65, 210, 54),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       txt)
            p.setPen(QColor("#8FA0B8" if dark else "#667085"))
            p.setFont(_font(13, QFont.Weight.Medium))
            p.drawText(QRectF(20, 112, 220, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       ("目标温度" if key == "temp" else
                        ("亮度" if key == "brightness" else "开合")) + "  " + unit)
        else:
            p.setPen(QColor("#8FA0B8" if dark else "#667085"))
            p.setFont(_font(12))
            p.drawText(QRectF(20, 80, 260, 40),
                       Qt.TextFlag.TextWordWrap,
                       ("设备离线，控制已锁定" if not self._online()
                        else "使用电源按钮控制"))

        # 减 / 加
        if prop:
            for rect, txt in ((self._minus, "−"), (self._plus, "+")):
                p.setBrush(QColor(255, 255, 255, 14) if dark
                           else QColor(15, 23, 42, 8))
                p.setPen(QPen(QColor(255, 255, 255, 26) if dark
                              else QColor(15, 23, 42, 20), 1))
                p.drawRoundedRect(rect, 8, 8)
                p.setPen(QColor("#DCE7FF" if dark else "#111827"))
                p.setFont(_font(18, QFont.Weight.Medium))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, txt)

        # 开关 pill
        on = bool(self.item.get("on", False))
        _online_now = self._online()
        if not _online_now:
            _pc = QColor(255, 255, 255, 14) if dark else QColor(15, 23, 42, 8)
        else:
            _pc = QColor(accent if on else QColor(255, 255, 255, 20))
        p.setBrush(_pc)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(self._power, 13, 13)
        p.setPen(QColor("#8FA0B8" if not _online_now else
                        ("#FFFFFF" if on else ("#B4BCC8" if dark else "#475569"))))
        p.setFont(_font(10.5, QFont.Weight.Medium))
        p.drawText(self._power, Qt.AlignmentFlag.AlignCenter,
                   "离线" if not self._online() else ("关闭" if on else "打开"))

        # 强调线
        p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 180))
        p.drawRoundedRect(QRectF(20, self.H - 14, 42, 2), 1, 1)
        p.end()

    # ---------- 交互 ----------
    def _step_value(self, delta):
        prop, key, unit, step = self._prop()
        if not prop:
            return
        v = self._value()
        if v is None:
            return
        lo, hi, st = self._range()
        target = v + (delta * (st or step))
        target = max(lo, min(hi, target))
        if key == "temp":
            target = round(target * 2) / 2
        elif key in ("brightness", "position"):
            target = int(round(target))
        self.item.setdefault("props", {})[prop] = target
        # App 的命令入口用 temp/position/brightness 三个语义名。
        _emit = "position" if key == "position" else (
            "brightness" if key == "brightness" else "temp")
        self.valueRequested.emit(_emit, target)
        self.update()

    def mousePressEvent(self, e):
        pos = e.position()
        if e.button() == Qt.MouseButton.LeftButton:
            if self._close.contains(pos):
                self.removed.emit()
                self.close()
                return
            if self._power.contains(pos):
                if not self._online():
                    return
                on = not bool(self.item.get("on", False))
                self.item["on"] = on
                self.powerRequested.emit(on)
                self.update()
                return
            if self._minus.contains(pos):
                if self._online():
                    self._step_value(-1)
                return
            if self._plus.contains(pos):
                if self._online():
                    self._step_value(1)
                return
            self._drag = (e.globalPosition().toPoint(), self.pos())
            self._moved = False
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            gp = e.globalPosition().toPoint()
            if (gp - self._drag[0]).manhattanLength() > 4:
                self._moved = True
                self.move(self._drag[1] + (gp - self._drag[0]))
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            if self._moved:
                self.moved.emit()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        # 单设备卡不跳主窗/详情窗，所有控制都在卡内完成。
        e.accept()

    def contextMenuEvent(self, e):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.addAction("移除这张卡", lambda: (self.removed.emit(), self.close()))
        menu.exec(e.globalPos())


class DeviceCardPicker(QDialog):
    """选择一台可控设备生成单设备卡。"""

    def __init__(self, devices, parent=None):
        super().__init__(parent)
        self.setWindowTitle("添加设备悬浮卡")
        self.resize(520, 560)
        self._devices = [d for d in (devices or []) if isinstance(d, dict)]
        self._selected = None
        c = {
            "bg": "#0B1220" if isDarkTheme() else "#FFFFFF",
            "card": "#111A2E" if isDarkTheme() else "#F7F9FC",
            "line": "rgba(255,255,255,0.10)" if isDarkTheme() else "#E3E9F2",
            "text": "#F4F7FC" if isDarkTheme() else "#111827",
            "sub": "#8FA0B8" if isDarkTheme() else "#667085",
            "accent": "#6EA8FE" if isDarkTheme() else "#2563EB",
        }
        self.setStyleSheet(f"QDialog{{background:{c['bg']};}}")
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(10)
        title = QLabel("添加设备悬浮卡", self)
        title.setStyleSheet(f"color:{c['text']};font-size:22px;font-weight:700;")
        v.addWidget(title)
        tip = QLabel("选择一台空调/灯/窗帘，会在桌面生成一张常驻控制卡；双击可打开详情。", self)
        tip.setWordWrap(True)
        tip.setStyleSheet(f"color:{c['sub']};font-size:11.5px;")
        v.addWidget(tip)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText("搜索设备名或房间…")
        self.search.setStyleSheet(
            f"QLineEdit{{background:{c['card']};border:1px solid {c['line']};"
            f"border-radius:9px;padding:8px 10px;color:{c['text']};}}")
        v.addWidget(self.search)
        self.list = QListWidget(self)
        self.list.setStyleSheet(
            f"QListWidget{{background:{c['card']};border:1px solid {c['line']};"
            f"border-radius:10px;color:{c['text']};padding:4px;}}"
            f"QListWidget::item{{padding:9px 8px;border-radius:7px;}}"
            f"QListWidget::item:selected{{background:{c['accent']};color:#FFFFFF;}}")
        v.addWidget(self.list, 1)
        for d in self._devices:
            name = str(d.get("name") or d.get("key") or "设备")
            room = str(d.get("room") or d.get("sub") or "未分房间")
            it = QListWidgetItem("%s    ·    %s" % (name, room))
            it.setData(Qt.ItemDataRole.UserRole, d)
            self.list.addItem(it)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        self.search.textChanged.connect(self._filter)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("取消", self); cancel.clicked.connect(self.reject)
        ok = QPushButton("添加", self)
        ok.setStyleSheet(
            f"QPushButton{{background:{c['accent']};color:#fff;border:none;"
            "border-radius:8px;padding:8px 20px;font-weight:600;}")
        ok.clicked.connect(self.accept)
        row.addWidget(cancel); row.addWidget(ok)
        v.addLayout(row)

    def _filter(self, text):
        q = (text or "").strip().lower()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(bool(q and q not in it.text().lower()))

    def accept(self):
        it = self.list.currentItem()
        if it is not None:
            self._selected = it.data(Qt.ItemDataRole.UserRole)
        super().accept()

    def selected_item(self):
        return self._selected
