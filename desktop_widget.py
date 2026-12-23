# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""桌面挂件（原创形态，不照搬别人的顶部条）

设计点：
1. 一枚可收起的悬浮胶囊：鼠标移开自动缩成小圆球，移上去展开，不挡桌面
2. 每格不是"设备开关"，而是「实时读数 + 开关」：功率/温度/开合度直接显示
3. 支持设备、场景、联动组三种条目；联动组一格控制整组
4. 位置、方向、是否自动收起都存在本地配置里
"""
from __future__ import annotations

import device_spec as _S
import logging
import math
import sys

from PySide6.QtCore import (QEasingCurve, QEvent, QPoint, QPointF, QPropertyAnimation,
                            Property, QRect, QRectF, QSize, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics,
                           QGuiApplication, QLinearGradient, QPainter,
                           QPainterPath, QPen, QShortcut)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog,
                               QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu,
                               QPushButton, QListWidget, QListWidgetItem,
                               QRadioButton, QSlider, QTabWidget, QVBoxLayout,
                               QWidget)
from qfluentwidgets import (CheckBox, ComboBox, LineEdit, PrimaryPushButton,
                            PushButton, RadioButton, isDarkTheme)

log = logging.getLogger("jiami.widget")


def _win32_topmost(widget):
    """Qt 的 StaysOnTop 在部分窗口组合下会掉层；用 HWND_TOPMOST 再压一次。"""
    try:
        if sys.platform != "win32":
            return
        import ctypes
        hwnd = int(widget.winId())
        if not hwnd:
            return
        ctypes.windll.user32.SetWindowPos(
            hwnd, -1, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)
    except Exception:
        pass


class _AutoHideMenu(QMenu):
    """右键菜单：鼠标离开后淡出关闭，不抢挂件的自动收起逻辑。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._leave = QTimer(self)
        self._leave.setSingleShot(True)
        self._leave.setInterval(280)
        self._leave.timeout.connect(self._fade_close)
        self._closing = False

    def enterEvent(self, e):
        self._leave.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._leave.start()
        super().leaveEvent(e)

    def _fade_close(self):
        if self._closing or self.underMouse():
            return
        self._closing = True
        a = QPropertyAnimation(self, b"windowOpacity", self)
        a.setDuration(120)
        a.setStartValue(float(self.windowOpacity()))
        a.setEndValue(0.0)
        a.finished.connect(self.close)
        a.start()
        self._fade = a
import device_props as _DP


def _palette():
    dark = isDarkTheme()
    if dark:
        return {"bg1": QColor(30, 33, 40, 235), "bg2": QColor(20, 22, 28, 242),
                "stroke": QColor(255, 255, 255, 38), "text": QColor("#F2F5FA"),
                "sub": QColor(210, 218, 230, 160), "muted": QColor(200, 210, 226, 110),
                "chip": QColor(255, 255, 255, 14), "accent": QColor("#7BA7FF"),
                "good": QColor("#5FE0B7"), "bad": QColor("#FFB4A8"),
                "card": "#171A20", "line": "#2A2E36", "tile": "#1E2228"}
    return {"bg1": QColor(255, 255, 255, 238), "bg2": QColor(244, 247, 252, 242),
            "stroke": QColor(255, 255, 255, 220), "text": QColor("#0B0F17"),
            "sub": QColor(61, 71, 87, 210), "muted": QColor(122, 132, 150),
            "chip": QColor(15, 23, 42, 10), "accent": QColor("#2F6BFF"),
            "good": QColor("#12B886"), "bad": QColor("#E8590C"),
            "card": "#FFFFFF", "line": "#EEF0F3", "tile": "#F6F8FC"}


def _font(size, weight=QFont.Weight.Medium):
    f = QFont("Microsoft YaHei UI")
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


# 与个性化里的光球/氛围同一套色名，避免两个设置面板各叫各的。
# value = (浅色模式主色, 深色模式主色)
WIDGET_ACCENTS = {
    "blue": ("#2F6BFF", "#7BA7FF"),
    "mint": ("#0D9488", "#5EEAD4"),
    "violet": ("#7C3AED", "#C4B5FD"),
    "amber": ("#C2710C", "#FCD34D"),
    "rose": ("#DB2777", "#F9A8D4"),
}


def widget_accent(name, dark=None):
    """挂件主题色；无效值回退雾蓝。"""
    try:
        pair = WIDGET_ACCENTS.get(str(name or "blue"), WIDGET_ACCENTS["blue"])
        if dark is None:
            dark = isDarkTheme()
        return QColor(pair[1] if dark else pair[0])
    except Exception:
        return QColor("#2F6BFF")


class WidgetDetails(QDialog):
    """挂件属性小窗：传感器/不可控设备显示实时读数，窗帘直接给滑杆。"""

    positionSet = Signal(int)
    powerSet = Signal(bool)
    brightnessSet = Signal(int)
    fanSet = Signal(int)
    tempSet = Signal(float)
    colorTempSet = Signal(int)
    moreRequested = Signal()
    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(286)
        self._item = None
        self._accent_key = "blue"
        self._temp_min, self._temp_max = 16.0, 30.0
        self._temp_step = 0.5
        self._bright_min, self._bright_max = 1, 100
        self._bright_step = 1
        self._fan_min, self._fan_max = 0, 8
        self._fan_step = 1
        self._bright_choices = []
        self._fan_choices = []
        self._ct_min, self._ct_max = 2700, 6500
        self._ct_step = 100
        self._pos_min, self._pos_max = 0, 100
        self._pos_step = 1
        self._activated = False
        self._fading_out = False
        self._anim_enabled = True
        self._slide_anim = None
        self.setMouseTracking(True)
        self._leave_timer = QTimer(self)
        self._leave_timer.setSingleShot(True)
        self._leave_timer.setInterval(320)
        self._leave_timer.timeout.connect(self._fade_close)
        self._topmost_timer = QTimer(self)
        self._topmost_timer.setInterval(2200)
        self._topmost_timer.timeout.connect(lambda: _win32_topmost(self))
        self._card = QFrame(self)
        self._card.setObjectName("wdCard")
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self._card)
        self._lay = QVBoxLayout(self._card)
        self._lay.setContentsMargins(18, 14, 18, 14); self._lay.setSpacing(7)
        self._title = QLabel("", self._card)
        self._title.setStyleSheet("background:transparent;font-size:16px;font-weight:700;")
        self._sub = QLabel("", self._card)
        self._sub.setStyleSheet("background:transparent;font-size:11px;")
        head = QHBoxLayout()
        self._badge = QLabel("", self._card)
        self._badge.setFixedSize(28, 28)
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(self._badge)
        head.addWidget(self._title, 1)
        close = QPushButton("×", self._card)
        close.setFixedSize(22, 22)
        close.setStyleSheet("QPushButton{background:transparent;border:none;font-size:14px;}"
                            "QPushButton:hover{background:rgba(128,128,128,36);border-radius:6px;}")
        close.clicked.connect(self.close)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        self._lay.addLayout(head); self._lay.addWidget(self._sub)
        self._rows = QVBoxLayout(); self._rows.setSpacing(5)
        self._lay.addLayout(self._rows)
        self._pos_box = QFrame(self._card)
        self._pos_box.setStyleSheet("background:transparent;")
        _pl = QVBoxLayout(self._pos_box)
        _pl.setContentsMargins(0, 4, 0, 0); _pl.setSpacing(4)
        _prow = QHBoxLayout()
        self._pos_lbl = QLabel("开合 0%", self._pos_box)
        self._pos_lbl.setStyleSheet("background:transparent;font-size:11.5px;")
        _prow.addWidget(self._pos_lbl); _prow.addStretch(1)
        _pl.addLayout(_prow)
        self._pos_slider = QSlider(Qt.Orientation.Horizontal, self._pos_box)
        self._pos_slider.setRange(0, 100)
        self._pos_slider.setStyleSheet(
            "QSlider::groove:horizontal{height:6px;border-radius:3px;background:rgba(140,150,170,70);}"
            "QSlider::sub-page:horizontal{background:#2F6BFF;border-radius:3px;}"
            "QSlider::handle:horizontal{width:16px;height:16px;margin:-5px 0;"
            "border-radius:8px;background:#FFFFFF;border:1px solid #C9D0DB;}"
            "QSlider::sub-page:horizontal:disabled{background:#AEB8C8;}"
            "QSlider::handle:horizontal:disabled{background:#E4E8EF;"
            "border:1px solid #AEB8C8;}")
        self._pos_slider.valueChanged.connect(
            lambda v: self._pos_lbl.setText("开合 %d%%" % int(v)))
        self._pos_slider.sliderReleased.connect(
            lambda: self.positionSet.emit(int(self._pos_slider.value())))
        self._pos_slider.valueChanged.connect(
            lambda v: self._slider_commit(self._pos_slider, v, "position"))
        _pl.addWidget(self._pos_slider)
        _prow2 = QHBoxLayout(); _prow2.setSpacing(6)
        _open = PushButton("打开", self._pos_box)
        _stop = PushButton("关闭", self._pos_box)
        _open.setFixedHeight(28); _stop.setFixedHeight(28)
        _open.clicked.connect(lambda: self._goto_position(100))
        _stop.clicked.connect(lambda: self._goto_position(0))
        _prow2.addWidget(_open); _prow2.addWidget(_stop)
        _prow2.addStretch(1)
        _pl.addLayout(_prow2)
        self._lay.addWidget(self._pos_box)
        self._pos_box.hide()
        self._ctl_box = QFrame(self._card)
        self._ctl_box.setStyleSheet("background:transparent;")
        _cl = QVBoxLayout(self._ctl_box)
        _cl.setContentsMargins(0, 4, 0, 0); _cl.setSpacing(5)
        self._power_btn = PushButton("开", self._ctl_box)
        self._power_btn.setFixedHeight(30)
        self._power_btn.clicked.connect(self._toggle_power)
        _cl.addWidget(self._power_btn)
        self._bright_row = QWidget(self._ctl_box)
        _br = QVBoxLayout(self._bright_row)
        _br.setContentsMargins(0, 0, 0, 0); _br.setSpacing(2)
        self._bright_lbl = QLabel("亮度 0%", self._bright_row)
        self._bright_lbl.setStyleSheet("background:transparent;font-size:11.5px;")
        _br.addWidget(self._bright_lbl)
        self._bright = QSlider(Qt.Orientation.Horizontal, self._bright_row)
        self._bright.setRange(1, 100)
        self._bright.valueChanged.connect(
            lambda v: self._bright_lbl.setText(self._bright_text(v)))
        self._bright.sliderReleased.connect(
            lambda: self.brightnessSet.emit(int(self._bright_actual(self._bright.value()))))
        self._bright.valueChanged.connect(
            lambda v: self._slider_commit(self._bright, v, "brightness"))
        _br.addWidget(self._bright)
        _cl.addWidget(self._bright_row)
        # 风速：空调等有 fan 能力的设备用这个滑杆，不能拿“亮度”冒充风速。
        self._fan_row = QWidget(self._ctl_box)
        _fr = QVBoxLayout(self._fan_row)
        _fr.setContentsMargins(0, 0, 0, 0); _fr.setSpacing(2)
        self._fan_lbl = QLabel("风速 --", self._fan_row)
        self._fan_lbl.setStyleSheet("background:transparent;font-size:11.5px;")
        _fr.addWidget(self._fan_lbl)
        self._fan = QSlider(Qt.Orientation.Horizontal, self._fan_row)
        self._fan.setRange(0, 8)
        self._fan.valueChanged.connect(
            lambda v: self._fan_lbl.setText(self._fan_text(v)))
        self._fan.sliderReleased.connect(
            lambda: self.fanSet.emit(int(self._fan_actual(self._fan.value()))))
        self._fan.valueChanged.connect(
            lambda v: self._slider_commit(self._fan, v, "fan"))
        _fr.addWidget(self._fan)
        _cl.addWidget(self._fan_row)
        self._fan_row.hide()
        # 色温滑杆：只在设备真实支持 color-temperature 时显示。
        self._ct_row = QWidget(self._ctl_box)
        _cr = QVBoxLayout(self._ct_row)
        _cr.setContentsMargins(0, 0, 0, 0); _cr.setSpacing(2)
        self._ct_lbl = QLabel("色温 --K", self._ct_row)
        self._ct_lbl.setStyleSheet("background:transparent;font-size:11.5px;")
        _cr.addWidget(self._ct_lbl)
        self._ct_slider = QSlider(Qt.Orientation.Horizontal, self._ct_row)
        self._ct_slider.setRange(2700, 6500)
        self._ct_slider.setSingleStep(100)
        self._ct_slider.valueChanged.connect(
            lambda v: self._ct_lbl.setText("色温 %dK" % int(v)))
        self._ct_slider.sliderReleased.connect(
            lambda: self.colorTempSet.emit(int(self._ct_slider.value())))
        self._ct_slider.valueChanged.connect(
            lambda v: self._slider_commit(self._ct_slider, v, "color_temp"))
        _cr.addWidget(self._ct_slider)
        _cl.addWidget(self._ct_row)
        self._ct_row.hide()
        self._temp_row = QWidget(self._ctl_box)
        _tr = QHBoxLayout(self._temp_row)
        _tr.setContentsMargins(0, 0, 0, 0); _tr.setSpacing(6)
        _minus = PushButton("−", self._temp_row); _minus.setFixedSize(32, 30)
        _plus = PushButton("+", self._temp_row); _plus.setFixedSize(32, 30)
        self._temp_lbl = QLabel("--", self._temp_row)
        self._temp_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._temp_lbl.setStyleSheet("background:transparent;font-size:16px;font-weight:700;")
        _minus.clicked.connect(lambda: self._step_temp(-1))
        _plus.clicked.connect(lambda: self._step_temp(1))
        _tr.addWidget(_minus); _tr.addWidget(self._temp_lbl, 1); _tr.addWidget(_plus)
        _cl.addWidget(self._temp_row)
        self._lay.addWidget(self._ctl_box)
        self._ctl_box.hide()
        self._more_btn = PushButton("打开完整控制面板…", self._card)
        self._more_btn.setFixedHeight(28)
        self._more_btn.clicked.connect(self._request_more)
        self._lay.addWidget(self._more_btn)
        self._refresh_slider_styles()
        c = _palette()
        self._card.setStyleSheet(
            f"#wdCard{{background:{c['card']};border:1px solid {c['line']};border-radius:16px;}}")
        self._title.setStyleSheet(f"background:transparent;color:{c['text'].name()};font-size:16px;font-weight:700;")
        self._more_btn.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:11px;"
            f"color:{c['sub'].name()};padding:2px 0;}}"
            f"QPushButton:hover{{color:{c['accent'].name()};}}")
        self._sub.setStyleSheet(f"background:transparent;color:{c['sub'].name()};font-size:11px;")

    def _accent(self):
        return widget_accent(getattr(self, "_accent_key", "blue"))

    def _bright_actual(self, index):
        """滑杆的枚举选项索引 → 设备真实值；普通亮度仍是 1–100 百分比。"""
        try:
            index = int(index)
        except Exception:
            index = 0
        if self._bright_choices and 0 <= index < len(self._bright_choices):
            try:
                return int(self._bright_choices[index][0])
            except Exception:
                pass
        return index

    def _bright_text(self, value):
        try:
            index = int(value)
        except Exception:
            index = 0
        if self._bright_choices and 0 <= index < len(self._bright_choices):
            _lab = str(self._bright_choices[index][1] or "")
            return "亮度：%s" % (_lab or str(self._bright_choices[index][0]))
        return "亮度 %d%%" % index

    def _fan_actual(self, index):
        """风速选项索引 → 设备真实档位值（如 0 自动 / 1 一档 …）。"""
        try:
            index = int(index)
        except Exception:
            index = 0
        if self._fan_choices and 0 <= index < len(self._fan_choices):
            try:
                return int(self._fan_choices[index][0])
            except Exception:
                pass
        return index

    def _fan_text(self, value):
        try:
            index = int(value)
        except Exception:
            index = 0
        if self._fan_choices and 0 <= index < len(self._fan_choices):
            _lab = str(self._fan_choices[index][1] or "")
            return "风速：%s" % (_lab or str(self._fan_choices[index][0]))
        return "风速 %d" % index

    def set_accent(self, name):
        self._accent_key = (str(name) if str(name) in WIDGET_ACCENTS else "blue")
        try:
            ac = self._accent()
            self._badge.setStyleSheet(
                f"background:rgba({ac.red()},{ac.green()},{ac.blue()},28);"
                f"color:{ac.name()};border-radius:8px;font-size:11px;font-weight:700;")
            self._refresh_slider_styles()
            if self._item is not None:
                self.set_item(self._item)
        except Exception:
            pass

    def _slider_qss(self):
        ac = self._accent().name()
        return (
            "QSlider::groove:horizontal{height:6px;border-radius:3px;"
            "background:rgba(140,150,170,70);}"
            f"QSlider::sub-page:horizontal{{background:{ac};border-radius:3px;}}"
            "QSlider::handle:horizontal{width:16px;height:16px;margin:-5px 0;"
            "border-radius:8px;background:#FFFFFF;border:1px solid #C9D0DB;}"
            "QSlider::sub-page:horizontal:disabled{background:#AEB8C8;}"
            "QSlider::handle:horizontal:disabled{background:#E4E8EF;"
            "border:1px solid #AEB8C8;}")

    def _refresh_slider_styles(self):
        try:
            qss = self._slider_qss()
            for _s in (getattr(self, "_pos_slider", None),
                       getattr(self, "_bright", None),
                       getattr(self, "_fan", None),
                       getattr(self, "_ct_slider", None)):
                if _s is not None:
                    _s.setStyleSheet(qss)
        except Exception:
            pass

    def set_item(self, it, pos=None):
        # 鼠标离开启动的淡出可能还没结束；先停掉，否则它会在新内容显示后 close()
        try:
            _fade = getattr(self, "_fade", None)
            if _fade is not None:
                _fade.stop()
            _slide = getattr(self, "_slide_anim", None)
            if _slide is not None:
                _slide.stop()
        except Exception:
            pass
        try:
            self.setWindowOpacity(1.0)
        except Exception:
            pass
        self._item = dict(it or {})
        c = _palette()
        _name = str(it.get("name") or "设备")
        _fm = QFontMetrics(_font(15, QFont.Weight.Bold))
        self._title.setText(_fm.elidedText(_name, Qt.TextElideMode.ElideRight, 178))
        self._title.setToolTip(_name)
        self._badge.setText(str(it.get("badge") or (it.get("name") or "设")[:1]))
        _ac = self._accent()
        self._badge.setStyleSheet(
            f"background:rgba({_ac.red()},{_ac.green()},{_ac.blue()},28);"
            f"color:{_ac.name()};border-radius:8px;font-size:11px;font-weight:700;")
        _onl_raw = it.get("online")
        try:
            _online = True if _onl_raw is None else _S.as_bool(_onl_raw)
        except Exception:
            _online = True
        _ctl = str(it.get("control") or "")
        if not _online:
            self._sub.setText("离线 · 控制不可用")
        elif _ctl == "none":
            self._sub.setText("只读设备 · 暂不支持控制")
        else:
            self._sub.setText("设备属性")
        while self._rows.count():
            w = self._rows.takeAt(0).widget()
            if w is not None:
                # deleteLater 要等事件循环，旧值会和新值叠在一起；
                # 先隐藏并脱离布局，再销毁，避免实时刷新时文字重影。
                w.hide()
                w.setParent(None)
                w.deleteLater()
        props = dict(it.get("props") or {})
        # 行内也按真实枚举显示（模式 2 → 制冷，风速 1 → 一档，空调亮度 1 → 中亮）。
        _choice_map = it.get("choices") or {}
        _disp_props = dict(props)
        try:
            for _ck, _clist in _choice_map.items():
                _cval = props.get(_ck)
                if _cval is None:
                    continue
                try:
                    _cf = float(_cval)
                except Exception:
                    continue
                for _c in (_clist or []):
                    try:
                        if abs(float(_c[0]) - _cf) < 1e-9:
                            _disp_props[_ck] = str(_c[1] or _c[0])
                            break
                    except Exception:
                        continue
        except Exception:
            _disp_props = dict(props)
        # 挂件属性窗只放「有用的当前读数」。设备原始属性里有 on-2 / on-6
        # 这类多路开关内部字段、以及亮度/色温/开合/目标温度这些下面控件
        # 已经承载的项，绝不能把整个 props 原样铺成文字列表。
        _caps0 = dict(it.get("caps") or {})
        _summary_allow = {
            "cur-temp", "current-temp", "temperature", "temperature-value",
            "hum", "humidity", "pm25", "pm10", "co2", "tvoc",
            "illuminance", "lux", "watt", "power", "electric-power",
            "energy", "power-consumption", "voltage", "current",
            "battery", "battery-level", "water-level", "remaining",
            "filter-life", "air-quality", "heart-rate", "steps", "distance",
            "lock-state", "door-state", "contact", "smoke", "motion",
            "mode", "speed", "rpm",
        }
        if not _caps0.get("target_temp"):
            _summary_allow.add("temp")
        _summary_props = {}
        for _k, _v in _disp_props.items():
            _kn = str(_k).replace("_", "-").lower()
            if _kn == "on" or _kn.startswith("on-"):
                continue
            if _kn in ("brightness", "brightness-level", "color-temp",
                       "color-temperature", "color_temperature",
                       "position", "target-position", "target_position",
                       "target-temp", "target-temperature"):
                continue
            if _kn in _summary_allow:
                _summary_props[_k] = _v
        rows = _DP.rows(_summary_props)
        for label, value in rows:
            self._row(label, value)
        if not rows:
            if _onl_raw is not None:
                self._row("状态", "在线" if _online else "离线")
            else:
                self._row("状态", str(it.get("sub") or "暂无实时读数"))
        if _ctl == "none":
            self._row("控制", "暂不支持")
        _control = str(it.get("control") or "")
        self._pos_box.setEnabled(_online)
        # 每次换设备先复位，别把上一台的范围带到下一台
        self._temp_min, self._temp_max = 16.0, 30.0
        self._temp_step = 0.5
        self._bright_min, self._bright_max = 1, 100
        self._bright_step = 1
        self._ct_min, self._ct_max = 2700, 6500
        self._ct_step = 100
        self._pos_min, self._pos_max = 0, 100
        self._pos_step = 1
        _ranges = dict(it.get("ranges") or {})
        self._bright_choices = []
        try:
            _bch = []
            for _c in ((it.get("choices") or {}).get("brightness") or []):
                _bch.append([int(_c[0]), str(_c[1] or "")])
            if 2 <= len(_bch) <= 12:
                self._bright_choices = _bch
        except Exception:
            self._bright_choices = []
        self._fan_choices = []
        try:
            _fch = []
            for _c in ((it.get("choices") or {}).get("fan") or []):
                _fch.append([int(_c[0]), str(_c[1] or "")])
            if 2 <= len(_fch) <= 32:
                self._fan_choices = _fch
        except Exception:
            self._fan_choices = []
        try:
            if "temp" in _ranges:
                self._temp_min = float(_ranges["temp"][0])
                self._temp_max = float(_ranges["temp"][1])
                if len(_ranges["temp"]) >= 3:
                    _ts = float(_ranges["temp"][2])
                    if _ts > 0:
                        self._temp_step = _ts
            if "brightness" in _ranges:
                self._bright_min = int(float(_ranges["brightness"][0]))
                self._bright_max = int(float(_ranges["brightness"][1]))
                if len(_ranges["brightness"]) >= 3:
                    self._bright_step = max(1, int(float(
                        _ranges["brightness"][2])))
            if "fan" in _ranges:
                self._fan_min = int(float(_ranges["fan"][0]))
                self._fan_max = int(float(_ranges["fan"][1]))
                if len(_ranges["fan"]) >= 3:
                    self._fan_step = max(1, int(float(
                        _ranges["fan"][2])))
            if "position" in _ranges:
                self._pos_min = int(float(_ranges["position"][0]))
                self._pos_max = int(float(_ranges["position"][1]))
                if len(_ranges["position"]) >= 3:
                    self._pos_step = max(1, int(float(
                        _ranges["position"][2])))
            if "color_temp" in _ranges:
                self._ct_min = int(float(_ranges["color_temp"][0]))
                self._ct_max = int(float(_ranges["color_temp"][1]))
                if len(_ranges["color_temp"]) >= 3:
                    self._ct_step = max(1, int(float(
                        _ranges["color_temp"][2])))
        except Exception:
            pass
        if _control == "position":
            try:
                _pv = int(float(props.get("position", 0) or 0))
            except Exception:
                _pv = 0
            if not self._pos_slider.isSliderDown():
                # setRange 也会触发 valueChanged（Qt 会钳位旧值）；
                # 程序回填必须先静音，否则打开属性窗就会误发控制命令。
                self._pos_slider.blockSignals(True)
                self._pos_slider.setRange(self._pos_min, self._pos_max)
                self._pos_slider.setSingleStep(self._pos_step)
                self._pos_slider.blockSignals(True)
                self._pos_slider.setValue(max(self._pos_min, min(self._pos_max, _pv)))
                self._pos_slider.blockSignals(False)
                self._pos_lbl.setText("开合 %d%%" % max(
                    self._pos_min, min(self._pos_max, _pv)))
            self._pos_box.show()
        else:
            self._pos_box.hide()
        if _control == "power":
            self._on_state = bool(it.get("on"))
            self._power_btn.setText("关闭设备" if self._on_state else "打开设备")
            self._power_btn.setStyleSheet(
                "QPushButton{background:%s;color:#FFFFFF;border:none;border-radius:8px;"
                "font-size:12px;font-weight:600;}"
                "QPushButton:disabled{background:#AEB8C8;color:#FFFFFF;}"
                % ("#E8590C" if self._on_state else self._accent().name()))
            _caps = dict(it.get("caps") or {})
            self._power_btn.setVisible(bool(_caps.get("has_power", True)))
            _bk = next((k for k in ("brightness", "brightness-level",
                                    "brightness_level")
                        if props.get(k) is not None), None)
            if "brightness" in _caps:
                _has_bright = bool(_caps.get("brightness")) and _bk is not None
            else:
                _has_bright = _bk is not None
            # 空调的“亮度”不是风速。空调挂件直接隐藏亮度条，用下面的
            # 真实 fan-level 控制；其他设备有亮度功能仍保留亮度条。
            _is_ac = str(_caps.get("bucket") or "") == "ac"
            self._bright_row.setVisible(_has_bright and not _is_ac)
            if _has_bright:
                try:
                    _bv = int(float(props.get(_bk) or 1))
                except Exception:
                    _bv = 1
                if not self._bright.isSliderDown():
                    if self._bright_choices:
                        # 空调的“亮度”是 自动/中亮/高亮 的枚举，不是 1–100%。
                        self._bright.blockSignals(True)
                        self._bright.setRange(0, len(self._bright_choices) - 1)
                        self._bright.setSingleStep(1)
                        _bi = min(range(len(self._bright_choices)),
                                  key=lambda i: abs(
                                      float(self._bright_choices[i][0]) - float(_bv)))
                        self._bright.blockSignals(True)
                        self._bright.setValue(_bi)
                        self._bright.blockSignals(False)
                        self._bright_lbl.setText(self._bright_text(_bi))
                    else:
                        self._bright.blockSignals(True)
                        self._bright.setRange(self._bright_min, self._bright_max)
                        self._bright.setSingleStep(self._bright_step)
                        self._bright.blockSignals(True); self._bright.setValue(
                            max(self._bright_min, min(self._bright_max, _bv)))
                        self._bright.blockSignals(False)
                        self._bright_lbl.setText("亮度 %d%%" % max(
                            self._bright_min, min(self._bright_max, _bv)))
            _fk = next((k for k in ("fan", "fan-level", "fan_level",
                                    "fan-speed", "fan_speed")
                        if props.get(k) is not None), None)
            _has_fan = bool(_caps.get("fan")) and _fk is not None
            self._fan_row.setVisible(_has_fan)
            if _has_fan:
                try:
                    _fv = int(float(props.get(_fk) or 0))
                except Exception:
                    _fv = 0
                if not self._fan.isSliderDown():
                    if self._fan_choices:
                        self._fan.blockSignals(True)
                        self._fan.setRange(0, len(self._fan_choices) - 1)
                        self._fan.setSingleStep(1)
                        _fi = min(range(len(self._fan_choices)),
                                  key=lambda i: abs(
                                      float(self._fan_choices[i][0]) - float(_fv)))
                        self._fan.blockSignals(True)
                        self._fan.setValue(_fi)
                        self._fan.blockSignals(False)
                        self._fan_lbl.setText(self._fan_text(_fi))
                    else:
                        if self._fan_max <= self._fan_min:
                            self._fan_min, self._fan_max = 0, 8
                        self._fan.blockSignals(True)
                        self._fan.setRange(self._fan_min, self._fan_max)
                        self._fan.setSingleStep(self._fan_step)
                        self._fan.blockSignals(True)
                        self._fan.setValue(max(self._fan_min, min(self._fan_max, _fv)))
                        self._fan.blockSignals(False)
                        self._fan_lbl.setText("风速 %d" % max(
                            self._fan_min, min(self._fan_max, _fv)))
            _ck = next((k for k in ("color_temperature", "color-temperature",
                                    "color_temp", "color-temp")
                        if props.get(k) is not None), None)
            if "color_temp" in _caps:
                _has_ct = bool(_caps.get("color_temp")) and _ck is not None
            else:
                _has_ct = _ck is not None
            self._ct_row.setVisible(_has_ct)
            if _has_ct:
                try:
                    _cv = int(float(props.get(_ck) or self._ct_min))
                except Exception:
                    _cv = self._ct_min
                self._ct_min, self._ct_max = int(self._ct_min), int(self._ct_max)
                if self._ct_max <= self._ct_min:
                    self._ct_min, self._ct_max = 2700, 6500
                if not self._ct_slider.isSliderDown():
                    self._ct_slider.blockSignals(True)
                    self._ct_slider.setRange(self._ct_min, self._ct_max)
                    self._ct_slider.setSingleStep(self._ct_step)
                    self._ct_slider.blockSignals(True)
                    self._ct_slider.setValue(max(self._ct_min, min(
                        self._ct_max, _cv)))
                    self._ct_slider.blockSignals(False)
                    self._ct_lbl.setText("色温 %dK" % max(
                        self._ct_min, min(self._ct_max, _cv)))
            _tk = next((k for k in ("target_temperature", "target-temperature",
                                    "temperature", "temp")
                        if props.get(k) is not None), None)
            if "target_temp" in _caps:
                _has_temp = bool(_caps.get("target_temp")) and _tk is not None
            else:
                _has_temp = _tk is not None
            self._temp_row.setVisible(_has_temp)
            if _has_temp:
                try:
                    self._temp_state = max(self._temp_min, min(
                        self._temp_max, float(props.get(_tk))))
                except Exception:
                    self._temp_state = (self._temp_min + self._temp_max) / 2.0
                self._temp_lbl.setText("%.1f°C" % self._temp_state)
            self._ctl_box.setEnabled(_online)
            self._ctl_box.setVisible(bool(
                _caps.get("has_power", True) or _has_bright or _has_temp
                or _has_fan))
        else:
            self._ctl_box.hide()
        self.adjustSize()
        if pos is not None:
            _scr = QGuiApplication.screenAt(pos)
            if _scr is None:
                _scr = self.screen()
            scr = _scr.availableGeometry() if _scr else None
            x, y = pos.x() + 12, pos.y() + 12
            if scr is not None:
                x = max(scr.left(), min(x, scr.right() - self.width() + 1))
                y = max(scr.top(), min(y, scr.bottom() - self.height() + 1))
            self.move(x, y)
        was = self.isVisible()
        if not was:
            _final_pos = QPoint(self.pos())
            _animate = bool(getattr(self, "_anim_enabled", True))
            if _animate:
                _start_y = _final_pos.y() + 8
                try:
                    _av = self.screen().availableGeometry()
                    if _start_y + self.height() - 1 > _av.bottom():
                        _start_y = max(_av.top(), _final_pos.y() - 8)
                except Exception:
                    _start_y = _final_pos.y() + 8
                self.setWindowOpacity(0.0)
                self.move(_final_pos.x(), _start_y)
            else:
                self.setWindowOpacity(1.0)
            self.show(); self.raise_(); self.activateWindow()
            _win32_topmost(self)
            QTimer.singleShot(320, self._mark_activated)
            if _animate:
                try:
                    a = QPropertyAnimation(self, b"windowOpacity", self)
                    a.setDuration(180); a.setStartValue(0.0); a.setEndValue(1.0)
                    a.setEasingCurve(QEasingCurve.Type.OutCubic); a.start()
                    self._fade = a
                    s = QPropertyAnimation(self, b"pos", self)
                    s.setDuration(190)
                    s.setStartValue(QPoint(_final_pos.x(), _start_y))
                    s.setEndValue(_final_pos)
                    s.setEasingCurve(QEasingCurve.Type.OutCubic)
                    s.start()
                    self._slide_anim = s
                except Exception:
                    self.setWindowOpacity(1.0)
                    self.move(_final_pos)
            else:
                self.move(_final_pos)
        else:
            # 实时刷新只更新内容，不重新 activate，否则每 4 秒抢一次焦点
            _win32_topmost(self)
            self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._topmost_timer.start()
        QTimer.singleShot(0, lambda: _win32_topmost(self))

    def hideEvent(self, e):
        self._topmost_timer.stop()
        super().hideEvent(e)

    def closeEvent(self, e):
        try:
            self._topmost_timer.stop()
            self._leave_timer.stop()
            self._fade.stop()
            if self._slide_anim is not None:
                self._slide_anim.stop()
        except Exception:
            pass
        self._fading_out = False
        try:
            self.setWindowOpacity(0.0)
        except Exception:
            pass
        super().closeEvent(e)

    def enterEvent(self, e):
        self._leave_timer.stop()
        try:
            if getattr(self, "_fading_out", False):
                _f = getattr(self, "_fade", None)
                if _f is not None:
                    _f.stop()
                self._fading_out = False
                self.setWindowOpacity(1.0)
        except Exception:
            pass
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._leave_timer.start()
        super().leaveEvent(e)

    def _fade_close(self):
        if self.underMouse():
            return
        try:
            a = QPropertyAnimation(self, b"windowOpacity", self)
            a.setDuration(120); a.setStartValue(float(self.windowOpacity()))
            a.setEndValue(0.0); a.finished.connect(self.close)
            a.start(); self._fade = a
        except Exception:
            self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close(); return
        super().keyPressEvent(e)

    def _mark_activated(self):
        self._activated = True

    def event(self, e):
        if e.type() == QEvent.Type.WindowActivate:
            self._activated = True
        elif e.type() == QEvent.Type.WindowDeactivate and self._activated:
            QTimer.singleShot(180, self._close_if_inactive)
        return super().event(e)

    def _close_if_inactive(self):
        try:
            if self._activated and not self.isActiveWindow():
                self._fade_close()
        except Exception:
            pass

    def _slider_commit(self, slider, value, kind):
        if slider.isSliderDown():
            return
        if kind == "position":
            self.positionSet.emit(int(value))
        elif kind == "color_temp":
            self.colorTempSet.emit(int(value))
        elif kind == "brightness":
            self.brightnessSet.emit(int(self._bright_actual(value)))
        elif kind == "fan":
            self.fanSet.emit(int(self._fan_actual(value)))
        else:
            self.brightnessSet.emit(int(value))

    def _goto_position(self, value):
        value = max(self._pos_min, min(self._pos_max, int(value)))
        self._pos_slider.blockSignals(True)
        self._pos_slider.setValue(value)
        self._pos_slider.blockSignals(False)
        self._pos_lbl.setText("开合 %d%%" % value)
        self.positionSet.emit(value)

    def _toggle_power(self):
        self._on_state = not bool(getattr(self, "_on_state", False))
        self._power_btn.setText("关闭设备" if self._on_state else "打开设备")
        self._power_btn.setStyleSheet(
            "QPushButton{background:%s;color:#FFFFFF;border:none;border-radius:8px;"
            "font-size:12px;font-weight:600;}"
            "QPushButton:disabled{background:#AEB8C8;color:#FFFFFF;}"
            % ("#E8590C" if self._on_state else self._accent().name()))
        self.powerSet.emit(self._on_state)

    def _request_more(self):
        try:
            self.moreRequested.emit()
        finally:
            self.close()

    def _step_temp(self, delta):
        try:
            _cur = float(getattr(self, "_temp_state", 24.0))
            _step = float(getattr(self, "_temp_step", 0.5) or 0.5)
            _d = float(delta)
            if abs(abs(_d) - 1.0) < 1e-9:
                _target = _cur + (1.0 if _d > 0 else -1.0) * _step
            else:
                _target = _cur + _d
            if _step > 0:
                _target = math.floor(_target / _step + 0.5) * _step
            self._temp_state = max(self._temp_min,
                                   min(self._temp_max, _target))
        except Exception:
            self._temp_state = 24.0
        self._temp_lbl.setText("%.1f°C" % self._temp_state)
        self.tempSet.emit(self._temp_state)

    def _row(self, label, value):
        c = _palette()
        row = QWidget(self._card); row.setStyleSheet("background:transparent;")
        h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8)
        a = QLabel(label, row); a.setStyleSheet(f"background:transparent;color:{c['sub'].name()};font-size:11.5px;")
        b = QLabel(value, row); b.setStyleSheet(f"background:transparent;color:{c['text'].name()};font-size:12.5px;font-weight:600;")
        b.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(a, 1); h.addWidget(b, 0)
        self._rows.addWidget(row)


class DesktopWidget(QWidget):
    itemClicked = Signal(str, str, str, bool)   # kind, key, name, target_on
    itemPosition = Signal(str, str, int)        # 窗帘等位置控制
    itemCommand = Signal(str, str, str, object) # 二级菜单里的亮度/温度/开关
    itemOpen = Signal(str, str, str)            # 打开设备控制面板
    manageRequested = Signal()
    hideRequested = Signal()
    exitRequested = Signal()
    moved = Signal(int, int)
    orientationChanged = Signal(bool)

    TILE_W = 168
    BAR_H = 84
    ORB = 54
    PAGE = 5
    EDGE_SNAP = 36          # 离屏幕可用边缘多近就吸附成条
    EDGE_BAR_LONG = 70
    EDGE_BAR_THICK = 22
    EDGE_IDLE_MS = 5000     # 小球 5 秒没被点击就自动变成边缘条

    def __init__(self, items=None, parent=None):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        # 实例级尺寸，允许“紧凑 / 标准 / 宽敞”三种密度；类常量保持默认值兼容旧代码。
        self.TILE_W = type(self).TILE_W
        self.BAR_H = type(self).BAR_H
        self.PAGE = type(self).PAGE
        self._items = []
        self._hover = -1
        self._expand = 1.0
        self._normal_opacity = 1.0
        self._vertical = False
        self._autohide = True
        self._hover_expand = True
        self._click_expand = False
        self._collapsed = True
        self._anchor_pos = None
        self._expanding = False
        self._expand_dx = 0
        self._expand_dy = 0
        self._hover_entered = False
        self._hover_was_inside = False
        self._hover_ready = False
        self._drag_from = None
        self._press_pos = None
        self._locked = False
        self._drag_cancelled = False
        self._anim = None
        self._details_closed_key = ""
        self._details_closed_ts = 0.0
        self._system_moving = False
        self._move_save_timer = QTimer(self)
        self._move_save_timer.setSingleShot(True)
        self._move_save_timer.setInterval(220)
        self._move_save_timer.timeout.connect(self._finish_system_move)
        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.setInterval(120)
        self._collapse_timer.timeout.connect(self._maybe_collapse)
        self._topmost_timer = QTimer(self)
        self._topmost_timer.setInterval(2200)
        self._topmost_timer.timeout.connect(self._keep_topmost)
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(160)
        self._hover_timer.timeout.connect(self._hover_expand_now)
        self._edge_bar = False
        self._edge_side = None
        self._edge_hover = False
        self._edge_snap_enabled = True
        self._detail_anim = True
        self._edge_idle_ms = int(self.EDGE_IDLE_MS)
        self._edge_idle_timer = QTimer(self)
        self._edge_idle_timer.setSingleShot(True)
        self._edge_idle_timer.setInterval(self._edge_idle_ms)
        self._edge_idle_timer.timeout.connect(self._edge_idle_to_bar)
        # Windows 下个别时机 leaveEvent 可能没送到；展开时用低频兜底检查
        # 光标是否已在窗口外，避免"移开鼠标还挂着不收"。
        self._cursor_watch_timer = QTimer(self)
        self._cursor_watch_timer.setInterval(200)
        self._cursor_watch_timer.timeout.connect(self._check_cursor_outside)
        self._accent_key = "blue"
        self._glow = True
        self._density = "standard"
        self._details = None
        self._details_open = False
        self._page = 0
        self._page_offset = 0.0
        self._page_anim = None
        self.setToolTip("滚轮翻页 · 拖动移动 · 点正文打开控制面板")
        self.set_items(items or [])

    # ---------- 数据 ----------
    def set_items(self, items):
        self._items = list(items or [])
        pages = max(1, (len(self._items) + self.PAGE - 1) // self.PAGE)
        self._page = min(getattr(self, "_page", 0), pages - 1)
        self._page_offset = 0.0
        self._resize_to_items()
        self.update()
        if (self._details is not None and self._details.isVisible()
                and not getattr(self._details, "_fading_out", False)):
            key = str((self._details._item or {}).get("key") or "")
            cur = next((x for x in self._items if str(x.get("key")) == key), None)
            if cur is not None:
                self._details.set_item(cur)
            else:
                self._details.close()

    def _show_details(self, it, pos=None):
        import time as _time
        _new_key = str(it.get("key") or "")
        if (_new_key and _new_key == getattr(self, "_details_closed_key", "")
                and _time.monotonic() - getattr(self, "_details_closed_ts", 0.0) < 0.45):
            return
        if self._details is not None and self._details.isVisible():
            _old_key = str((getattr(self._details, "_item", None) or {}).get("key") or "")
            self._details.close()
            self._details._fading_out = False
            self._details_closed_key = _new_key
            self._details_closed_ts = _time.monotonic()
            if _old_key and _old_key == _new_key:
                return
        if self._details is None:
            self._details = WidgetDetails()
            try:
                self._details.set_accent(getattr(self, "_accent_key", "blue"))
            except Exception:
                pass
            try:
                self._details._anim_enabled = bool(
                    getattr(self, "_detail_anim", True))
            except Exception:
                pass
            try:
                self._details.positionSet.connect(self._pos_from_details)
                self._details.powerSet.connect(
                    lambda v: self._emit_command("on", bool(v)))
                self._details.brightnessSet.connect(
                    lambda v: self._emit_command("brightness", int(v)))
                self._details.fanSet.connect(
                    lambda v: self._emit_command("fan", int(v)))
                self._details.colorTempSet.connect(
                    lambda v: self._emit_command("color_temp", int(v)))
                self._details.tempSet.connect(
                    lambda v: self._emit_command("temp", float(v)))
                self._details.moreRequested.connect(self._details_more)
                self._details.finished.connect(lambda *_: self._details_closed())
            except Exception:
                pass
        self._details_open = True
        self._details.set_item(it, pos)

    def _emit_command(self, prop, value):
        it = dict(getattr(self._details, "_item", None) or {})
        self.itemCommand.emit(str(it.get("kind") or "device"),
                              str(it.get("key") or ""), str(prop), value)

    def _pos_from_details(self, value):
        it = dict(getattr(self._details, "_item", None) or {})
        self.itemPosition.emit(str(it.get("kind") or "device"),
                               str(it.get("key") or ""), int(value))

    def _details_more(self):
        it = dict(getattr(self._details, "_item", None) or {})
        if not it:
            return
        self.itemOpen.emit(str(it.get("kind") or "device"),
                           str(it.get("key") or ""),
                           str(it.get("name") or ""))

    def _slot_count(self):
        return max(1, min(self.PAGE, len(self._items)))

    def _vertical_height(self, n=None):
        """竖向展开高度；多页时给底部页码提示留出 14px，避免压住最后一格。"""
        if n is None:
            n = max(1, min(len(self._items), self.PAGE))
        extra = 14 if self._page_count > 1 else 0
        return 12 + int(n) * 58 + extra

    def set_locked(self, on):
        self._locked = bool(on)
        self.update()

    def set_behavior_opts(self, edge_snap=None, edge_idle_sec=None,
                          detail_anim=None):
        """个性化：贴边吸附/自动成条等待/二级菜单动画。"""
        if edge_idle_sec is not None:
            try:
                self._edge_idle_ms = max(2, min(60, int(edge_idle_sec))) * 1000
                self._edge_idle_timer.setInterval(self._edge_idle_ms)
            except Exception:
                pass
        if detail_anim is not None:
            self._detail_anim = bool(detail_anim)
            try:
                if self._details is not None:
                    self._details._anim_enabled = self._detail_anim
            except Exception:
                pass
        if edge_snap is not None:
            self._edge_snap_enabled = bool(edge_snap)
            if not self._edge_snap_enabled:
                self._edge_idle_timer.stop()
                if self._edge_bar:
                    self._ball_from_edge(True)
            elif self._collapsed and self.isVisible() and not self._edge_bar:
                self._after_collapse_edge()

    def set_layout_opts(self, vertical=False, autohide=True,
                        hover_expand=True, click_expand=True):
        self._vertical = bool(vertical)
        self._autohide = bool(autohide)
        self._hover_expand = bool(hover_expand)
        self._click_expand = bool(click_expand)
        # 两种展开方式互斥，旧配置两个都为 True 时以悬停为准
        if self._hover_expand and self._click_expand:
            self._click_expand = False
        self._resize_to_items()
        self.update()

    def set_visual_opts(self, accent="blue", glow=True, density="standard"):
        """主题色、柔光描边与密度（紧凑/标准/宽敞）。"""
        self._accent_key = (str(accent or "blue")
                            if str(accent or "blue") in WIDGET_ACCENTS else "blue")
        self._glow = bool(glow)
        try:
            if self._details is not None:
                self._details.set_accent(self._accent_key)
        except Exception:
            pass
        _d = str(density or "standard")
        if _d not in ("compact", "standard", "spacious"):
            _d = "standard"
        self._density = _d
        self.TILE_W = {"compact": 148, "standard": 168,
                       "spacious": 208}.get(_d, 168)
        self.BAR_H = {"compact": 76, "standard": 84,
                      "spacious": 96}.get(_d, 84)
        self.PAGE = {"compact": 6, "standard": 5,
                     "spacious": 4}.get(_d, 5)
        try:
            self._page = min(int(getattr(self, "_page", 0)),
                             max(0, (len(self._items) + self.PAGE - 1) // self.PAGE - 1))
        except Exception:
            pass
        self._resize_to_items()
        self.update()

    @property
    def _page_count(self):
        return max(1, (len(self._items) + self.PAGE - 1) // self.PAGE)

    def _page_items(self):
        p = max(0, min(self._page, self._page_count - 1))
        return self._items[p * self.PAGE:(p + 1) * self.PAGE]

    def _get_page_offset(self):
        return float(getattr(self, "_page_offset", 0.0))

    def _set_page_offset(self, v):
        self._page_offset = float(v)
        self.update()

    pageOffset = Property(float, _get_page_offset, _set_page_offset)

    def _switch_page(self, delta):
        new = max(0, min(self._page + int(delta), self._page_count - 1))
        if new == self._page:
            return
        old = self._page
        self._page = new
        start = self.width() if new > old else -self.width()
        self._page_offset = start
        a = QVariantAnimation(self)
        a.setDuration(190)
        a.setStartValue(float(start)); a.setEndValue(0.0)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.valueChanged.connect(lambda v: self._set_page_offset(v))
        a.start()
        self._page_anim = a
        self.update()

    def wheelEvent(self, e):
        if self._page_count > 1:
            self._switch_page(-1 if e.angleDelta().y() > 0 else 1)
            if not self._collapsed and self._autohide and not self._popup_open():
                self._start_edge_idle()
            e.accept(); return
        super().wheelEvent(e)

    # ---------- 贴边胶囊条 ----------
    def _avail_rect(self):
        try:
            _scr = self.screen() or QApplication.primaryScreen()
            return _scr.availableGeometry() if _scr is not None else QRect()
        except Exception:
            return QRect()

    def _edge_bar_size(self):
        if self._edge_side in ("top", "bottom"):
            return QSize(self.EDGE_BAR_LONG, self.EDGE_BAR_THICK)
        return QSize(self.EDGE_BAR_THICK, self.EDGE_BAR_LONG)

    def _near_edge_side(self, threshold=None, any_side=False, rect=None):
        """返回离小球最近的可用屏幕边缘；any_side=False 时只在阈值内吸附。"""
        av = self._avail_rect()
        if av.isEmpty():
            return None
        g = rect if rect is not None else self.geometry()
        dist = {
            "left": g.left() - av.left(),
            "right": av.right() - g.right(),
            "top": g.top() - av.top(),
            "bottom": av.bottom() - g.bottom(),
        }
        side = min(dist, key=lambda k: abs(dist[k]))
        if any_side or abs(dist[side]) <= (self.EDGE_SNAP if threshold is None
                                            else threshold):
            return side
        return None

    def _edge_bar_rect(self, side, center=None):
        av = self._avail_rect()
        w, h = self._edge_bar_size().width(), self._edge_bar_size().height()
        if side in ("top", "bottom"):
            w, h = self.EDGE_BAR_LONG, self.EDGE_BAR_THICK
        else:
            w, h = self.EDGE_BAR_THICK, self.EDGE_BAR_LONG
        if center is not None:
            _cx, _cy = center.x(), center.y()
        else:
            _cx, _cy = (self.x() + self.width() // 2,
                        self.y() + self.height() // 2)
        if side == "left":
            x, y = av.left(), _cy - h // 2
        elif side == "right":
            x, y = av.right() - w + 1, _cy - h // 2
        elif side == "top":
            x, y = _cx - w // 2, av.top()
        else:
            x, y = _cx - w // 2, av.bottom() - h + 1
        x = max(av.left(), min(int(x), av.right() - w + 1))
        y = max(av.top(), min(int(y), av.bottom() - h + 1))
        return QRect(x, y, w, h)

    def _snap_edge_bar(self, side=None, animate=True):
        """小球贴到屏幕边缘后，收成一条明显可见的胶囊条。"""
        if not self._collapsed or not getattr(self, "_edge_snap_enabled", True):
            return
        if side is None:
            side = self._near_edge_side()
        if side not in ("left", "right", "top", "bottom"):
            return
        self._edge_idle_timer.stop()
        self._edge_bar = True
        self._edge_side = side
        self._edge_hover = False
        target = self._edge_bar_rect(side)
        av = self._avail_rect()
        # 记得把小球状态对应的锚点留在条的中心附近，点开成球时不会瞬移。
        ax = target.center().x() - self.ORB // 2
        ay = target.center().y() - self.ORB // 2
        ax = max(av.left(), min(ax, av.right() - self.ORB + 1))
        ay = max(av.top(), min(ay, av.bottom() - self.ORB + 1))
        self._anchor_pos = QPoint(ax, ay)
        self.update()
        if animate and self.isVisible():
            _old = getattr(self, "_anim", None)
            if _old is not None:
                try:
                    _old.stop()
                except Exception:
                    pass
            a = QPropertyAnimation(self, b"geometry", self)
            a.setDuration(220)
            a.setStartValue(self.geometry())
            a.setEndValue(target)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.finished.connect(self._finish_edge_snap)
            self._anim = a
            a.start()
        else:
            self.setGeometry(target)
            self._finish_edge_snap()

    def _finish_edge_snap(self):
        self._expanding = False
        self.update()
        if self._anchor_pos is not None:
            self.moved.emit(self._anchor_pos.x(), self._anchor_pos.y())

    def _ball_from_edge(self, animate=True):
        """点一下边缘条：先变回可拖动的小球；5 秒没再点才回条。"""
        if not self._collapsed or not self._edge_bar:
            return
        self._edge_idle_timer.stop()
        av = self._avail_rect()
        g = self.geometry()
        x = g.center().x() - self.ORB // 2
        y = g.center().y() - self.ORB // 2
        x = max(av.left(), min(x, av.right() - self.ORB + 1))
        y = max(av.top(), min(y, av.bottom() - self.ORB + 1))
        target = QRect(x, y, self.ORB, self.ORB)
        self._anchor_pos = QPoint(x, y)
        self._edge_bar = False
        self._edge_side = None
        self._edge_hover = False
        self.update()
        if animate and self.isVisible():
            _old = getattr(self, "_anim", None)
            if _old is not None:
                try:
                    _old.stop()
                except Exception:
                    pass
            a = QPropertyAnimation(self, b"geometry", self)
            a.setDuration(200)
            a.setStartValue(self.geometry())
            a.setEndValue(target)
            a.setEasingCurve(QEasingCurve.Type.OutBack)
            a.finished.connect(self._finish_ball_from_edge)
            self._anim = a
            a.start()
        else:
            self.setGeometry(target)
            self._finish_ball_from_edge()

    def _finish_ball_from_edge(self):
        self._expanding = False
        self.update()
        if self._anchor_pos is not None:
            self.moved.emit(self._anchor_pos.x(), self._anchor_pos.y())
        self._start_edge_idle()
        # 本来就是「悬停展开」模式时，点条变球后鼠标还在球上：
        # 短暂停留就继续展开，不用再多做一次“移出再移入”。
        try:
            if (getattr(self, "_hover_expand", False) and self.isVisible()
                    and self._collapsed and not self._edge_bar
                    and self._cursor_inside() and not self._popup_open()):
                self._hover_timer.start(260)
        except Exception:
            pass

    def _start_edge_idle(self):
        self._edge_idle_timer.stop()
        if (getattr(self, "_edge_snap_enabled", True)
                and self.isVisible() and not self._edge_bar):
            self._edge_idle_timer.start(self._edge_idle_ms)
        if not self._collapsed and self._autohide:
            self._cursor_watch_timer.start()

    def _check_cursor_outside(self):
        if self._collapsed or not self._autohide or self._popup_open():
            return
        if not self._cursor_inside():
            self._cursor_watch_timer.stop()
            self._collapse_timer.start()

    def _edge_idle_to_bar(self):
        if (not getattr(self, "_edge_snap_enabled", True)
                or not self.isVisible() or self._edge_bar):
            return
        if self._popup_open():
            self._start_edge_idle()
            return
        if not self._collapsed:
            # 二级菜单关掉、鼠标还停在挂件上时，5 秒无操作也应直接收起成条。
            self._expand_to(True)
            return
        side = self._near_edge_side() or self._near_edge_side(any_side=True)
        if side:
            self._snap_edge_bar(side)

    def _after_collapse_edge(self):
        if not self._collapsed or self._edge_bar:
            return
        if not getattr(self, "_edge_snap_enabled", True):
            self._edge_idle_timer.stop()
            return
        side = self._near_edge_side()
        if side:
            self._snap_edge_bar(side)
        else:
            self._start_edge_idle()

    def _resize_to_items(self):
        n = self._slot_count()
        if self._collapsed:
            if getattr(self, "_edge_bar", False):
                self.resize(self._edge_bar_size())
            else:
                self.resize(self.ORB, self.ORB)
            return
        if self._vertical:
            self.resize(176, self._vertical_height(n))
        else:
            self.resize(12 + n * self.TILE_W + (n - 1) * 8, self.BAR_H)

    # ---------- 几何 ----------
    def tile_rects(self):
        rects = []
        n = max(1, min(len(self._page_items()), self.PAGE))
        if self._vertical:
            x, y = 8, 8
            for i in range(n):
                rects.append(QRectF(x, y + i * 58, self.width() - 16, 52))
        else:
            x, y = 8, 10
            for i in range(n):
                rects.append(QRectF(x + i * (self.TILE_W + 8), y, self.TILE_W,
                                    self.BAR_H - 28))
        return rects

    def _idx_at(self, pos):
        for i, r in enumerate(self.tile_rects()):
            if r.contains(pos):
                return i
        return -1

    # ---------- 收起/展开 ----------
    def showEvent(self, e):
        super().showEvent(e)
        # 启动后的默认小球：先别让“窗口刚好出现在鼠标下”把它立刻撑开
        self._hover_ready = False
        self._hover_entered = False
        try:
            self._hover_was_inside = bool(
                self.underMouse()
                or self.frameGeometry().contains(QCursor.pos()))
        except Exception:
            self._hover_was_inside = False
        QTimer.singleShot(700, self._arm_hover)
        self._topmost_timer.start()
        QTimer.singleShot(0, lambda: _win32_topmost(self))
        QTimer.singleShot(0, self._after_collapse_edge)

    def _keep_topmost(self):
        _win32_topmost(self)
        try:
            if self._details is not None and self._details.isVisible():
                _win32_topmost(self._details)
        except Exception:
            pass

    def set_base_opacity(self, value):
        try:
            self._normal_opacity = max(0.0, min(1.0, float(value)))
        except Exception:
            self._normal_opacity = 1.0
        try:
            self.setWindowOpacity(self._normal_opacity)
        except Exception:
            pass

    def show_faded(self):
        try:
            self._fade_in_anim.stop()
        except Exception:
            pass
        try:
            target = float(self.windowOpacity())
        except Exception:
            target = 1.0
        if target <= 0.01:
            target = float(getattr(self, "_normal_opacity", 1.0) or 1.0)
        if target <= 0.01:
            target = 1.0
        try:
            self._fade_out_anim.stop()
        except Exception:
            pass
        try:
            self.setWindowOpacity(0.0)
        except Exception:
            pass
        self.show()
        self.raise_()
        _win32_topmost(self)
        try:
            self._topmost_timer.start()
        except Exception:
            pass
        try:
            a = QPropertyAnimation(self, b"windowOpacity", self)
            a.setDuration(180)
            a.setStartValue(0.0)
            a.setEndValue(target)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.finished.connect(lambda: self.setWindowOpacity(target))
            self._fade_in_anim = a
            a.start()
        except Exception:
            try:
                self.setWindowOpacity(1.0)
            except Exception:
                pass

    def hide_faded(self):
        """全屏守卫用：先淡出再 hide，不要瞬间消失。"""
        try:
            self._topmost_timer.stop()
            self._hover_timer.stop()
            self._collapse_timer.stop()
        except Exception:
            pass
        try:
            self._fade_in_anim.stop()
        except Exception:
            pass
        try:
            self._fade_out_anim.stop()
        except Exception:
            pass
        try:
            _cur = float(self.windowOpacity())
        except Exception:
            _cur = 1.0
        if _cur <= 0.01:
            self.hide()
            return
        try:
            a = QPropertyAnimation(self, b"windowOpacity", self)
            a.setDuration(140)
            a.setStartValue(_cur)
            a.setEndValue(0.0)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.finished.connect(self.hide)
            self._fade_out_anim = a
            a.start()
        except Exception:
            try:
                self.setWindowOpacity(1.0)
            except Exception:
                pass
            self.hide()

    def _arm_hover(self):
        self._hover_ready = True
        if (getattr(self, "_hover_expand", True)
                and getattr(self, "_hover_entered", False) and self._collapsed
                and not getattr(self, "_edge_bar", False)
                and self._cursor_inside() and not self._popup_open()):
            self._hover_entered = False
            self._hover_expand_now()

    def _hover_expand_now(self):
        if (getattr(self, "_hover_expand", True) and self._collapsed
                and not getattr(self, "_edge_bar", False)
                and self._cursor_inside() and not self._popup_open()):
            self._expand_to(False)

    def enterEvent(self, e):
        self._collapse_timer.stop()
        if getattr(self, "_edge_bar", False):
            # 条只高亮，不悬停展开；点一下才变回球。
            self._hover_timer.stop()
            self._edge_hover = True
            self.update()
            super().enterEvent(e)
            return
        if not getattr(self, "_hover_ready", True):
            if not getattr(self, "_hover_was_inside", False):
                self._hover_entered = True
            super().enterEvent(e)
            return
        if self._collapsed and getattr(self, "_hover_expand", True):
            # 延迟展开：点击可以取消，避免点击落到刚展开的设备卡上
            self._hover_timer.start()
        super().enterEvent(e)

    def hideEvent(self, e):
        try:
            self._hover_timer.stop()
            self._collapse_timer.stop()
            self._topmost_timer.stop()
            self._move_save_timer.stop()
            self._edge_idle_timer.stop()
            self._cursor_watch_timer.stop()
            self._system_moving = False
            self._hover_entered = False
        except Exception:
            pass
        try:
            if getattr(self, "_menu", None) is not None:
                self._menu.close()
                self._menu = None
            self._menu_open = False
        except Exception:
            pass
        if self._details is not None:
            try:
                self._details.close()
            except Exception:
                pass
        super().hideEvent(e)

    def _popup_open(self):
        return bool(getattr(self, "_menu_open", False)
                    or getattr(self, "_details_open", False)
                    or (getattr(self, "_details", None) is not None
                        and self._details.isVisible()))

    def leaveEvent(self, e):
        try:
            self._hover_timer.stop()
        except Exception:
            pass
        if getattr(self, "_edge_bar", False):
            self._edge_hover = False
            self.update()
            super().leaveEvent(e)
            return
        if getattr(self, "_expanding", False) and not self._collapsed:
            super().leaveEvent(e)
            return
        if self._popup_open():
            super().leaveEvent(e)
            return
        if self._autohide and not self._collapsed:
            self._collapse_timer.start()
        super().leaveEvent(e)

    def _cursor_inside(self):
        try:
            return self.frameGeometry().contains(QCursor.pos())
        except Exception:
            return self.underMouse()

    def _maybe_collapse(self):
        if getattr(self, "_expanding", False):
            return
        if self._collapsed:
            return
        if self._popup_open():
            return
        if self._autohide and not self._cursor_inside():
            # 鼠标移开是"像最开始一样收成小球"；5 秒空闲计时到点才收成边缘条。
            self._expand_to(True, to_ball=True)

    def _expand_to(self, collapse, to_ball=False):
        _was_bar = bool(getattr(self, "_edge_bar", False))
        self._edge_idle_timer.stop()
        self._cursor_watch_timer.stop()
        self._edge_bar = False
        self._edge_side = None
        self._edge_hover = False
        if not collapse and self._collapsed and not _was_bar:
            self._anchor_pos = self.pos()
        self._collapsed = collapse
        if not collapse:
            # 上次浏览留下的页码不要带到下一次展开：每次从小球/条展开都从第1页开始，
            # 避免"这次打开只有3个、下次4个"的尾页差异。
            self._page = 0
            self._page_offset = 0.0
            try:
                log.info("挂件展开 items=%d page=%d PAGE=%d tiles=%d",
                         len(self._items), self._page, self.PAGE,
                         len(self._page_items()))
            except Exception:
                pass
        pn = self._slot_count()
        target = QSize(self.ORB, self.ORB) if collapse else QSize(
            12 + pn * self.TILE_W + (pn - 1) * 8, self.BAR_H)
        if self._vertical and not collapse:
            target = QSize(176, self._vertical_height())
        _old = getattr(self, "_anim", None)
        if _old is not None:
            try:
                _old.stop()
            except Exception:
                pass
        start_rect = self.geometry()
        _tp = self.pos()
        try:
            scr = self.screen().availableGeometry() if self.screen() else None
        except Exception:
            scr = None
        if collapse:
            self._expanding = False
            self._keep_ball_after_collapse = bool(to_ball)
            if self._anchor_pos is not None:
                _tp = QPoint(self._anchor_pos)
                if scr is not None:
                    _tp = QPoint(
                        max(scr.left(), min(_tp.x(),
                                            scr.right() - target.width() + 1)),
                        max(scr.top(), min(_tp.y(),
                                           scr.bottom() - target.height() + 1)))
            # 收成小球（鼠标移开）时不要立刻吸回条；只在 5 秒空闲到点后成条。
            # 其它收起（右键收起、空闲计时）仍可直接以“条”为目标。
            _side = (self._near_edge_side(rect=QRect(_tp, QSize(self.ORB,
                                                                 self.ORB)))
                     if (getattr(self, "_edge_snap_enabled", True)
                         and not to_ball) else None)
            if _side and not to_ball:
                self._edge_bar = True
                self._edge_side = _side
                self._anchor_pos = QPoint(_tp)
                _ctr = QPoint(_tp.x() + self.ORB // 2,
                              _tp.y() + self.ORB // 2)
                target_rect = self._edge_bar_rect(_side, center=_ctr)
            else:
                target_rect = QRect(_tp, target)
        else:
            self._expanding = True
            self._keep_ball_after_collapse = False
            if scr is not None:
                if _tp.x() + target.width() - 1 > scr.right():
                    _tp.setX(max(scr.left(),
                                 scr.right() - target.width() + 1))
                if _tp.y() + target.height() - 1 > scr.bottom():
                    _tp.setY(max(scr.top(),
                                 scr.bottom() - target.height() + 1))
            if self._anchor_pos is not None:
                self._expand_dx = _tp.x() - self._anchor_pos.x()
                self._expand_dy = _tp.y() - self._anchor_pos.y()
            target_rect = QRect(_tp, target)
        a = QPropertyAnimation(self, b"geometry", self)
        a.setDuration(220)
        a.setStartValue(start_rect)
        a.setEndValue(target_rect)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        if collapse:
            a.finished.connect(self._finish_collapse)
        else:
            a.finished.connect(self._finish_expand)
        self._anim = a
        a.start()

    def _sync_anchor_from_geometry(self):
        if self._anchor_pos is None:
            return
        self._anchor_pos = QPoint(self.x() - self._expand_dx,
                                  self.y() - self._expand_dy)
        self.moved.emit(self._anchor_pos.x(), self._anchor_pos.y())

    def _finish_collapse(self):
        self._expanding = False
        self.update()
        if getattr(self, "_edge_bar", False) and self._anchor_pos is not None:
            self.moved.emit(self._anchor_pos.x(), self._anchor_pos.y())
        else:
            self.moved.emit(self.x(), self.y())
        if getattr(self, "_keep_ball_after_collapse", False):
            self._keep_ball_after_collapse = False
            self._start_edge_idle()
        else:
            self._after_collapse_edge()

    def _finish_expand(self):
        self._expanding = False
        self.update()
        if self._autohide and not self._collapsed and not self._cursor_inside():
            self._collapse_timer.start()
        elif self._autohide and not self._collapsed and not self._popup_open():
            self._start_edge_idle()

    # ---------- 交互 ----------
    def moveEvent(self, e):
        super().moveEvent(e)
        if getattr(self, "_system_moving", False):
            try:
                self._anchor_pos = self.pos()
                self._move_save_timer.start()
            except Exception:
                pass

    def _clamp_to_screen(self):
        try:
            _scr = self.screen() or QApplication.primaryScreen()
            av = _scr.availableGeometry()
            nx = max(av.left(), min(self.x(), av.right() - self.width() + 1))
            ny = max(av.top(), min(self.y(), av.bottom() - self.height() + 1))
            if (nx, ny) != (self.x(), self.y()):
                self.move(nx, ny)
            self._anchor_pos = self.pos()
        except Exception:
            pass

    def _finish_system_move(self):
        if not getattr(self, "_system_moving", False):
            return
        # 系统拖动期间用户可能停顿但仍按住；物理按键还按着就续期，别提前解状态
        try:
            if sys.platform == "win32":
                import ctypes
                if ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000:
                    self._move_save_timer.start(250)
                    return
        except Exception:
            pass
        self._system_moving = False
        self._was_system_drag = True
        self._press_pos = None
        self._drag_from = None
        self._clamp_to_screen()
        self._anchor_pos = self.pos()
        try:
            self.moved.emit(self.x(), self.y())
        except Exception:
            pass
        if self._collapsed:
            if getattr(self, "_edge_bar", False):
                _side = self._near_edge_side()
                if _side:
                    self._snap_edge_bar(_side)
                else:
                    self._ball_from_edge()
            else:
                self._after_collapse_edge()
        elif self._autohide and not self._popup_open():
            self._start_edge_idle()
        try:
            if self.isVisible():
                self._topmost_timer.start()
        except Exception:
            pass

    def mousePressEvent(self, e):
        try:
            self._hover_timer.stop()
        except Exception:
            pass
        # 正在做吸附/变球动画时用户按住拖动：先停掉动画，别让旧目标把窗口拽回去。
        _anim = getattr(self, "_anim", None)
        if _anim is not None:
            _was_expanding = bool(getattr(self, "_expanding", False))
            _expand_end = None
            if _was_expanding:
                try:
                    _expand_end = _anim.endValue()
                except Exception:
                    _expand_end = None
            try:
                _anim.stop()
            except Exception:
                pass
            self._anim = None
            if _was_expanding:
                # 关键：展开动画中途点击不能只 stop 就留在半截（实测会停在约3个tile宽），
                # 而且 _expanding 残留会让 leaveEvent/_maybe_collapse 全部 return，永远不收。
                try:
                    if _expand_end is not None:
                        self.setGeometry(_expand_end)
                except Exception:
                    pass
                try:
                    self._finish_expand()
                except Exception:
                    self._expanding = False
        self._edge_idle_timer.stop()
        if e.button() != Qt.MouseButton.LeftButton:
            self._press_pos = None
            self._drag_from = None
            super().mousePressEvent(e)
            return
        self._press_pos = e.globalPosition().toPoint()
        self._was_system_drag = False
        self._drag_cancelled = False
        if getattr(self, "_locked", False):
            self._drag_from = None
        else:
            self._drag_from = (e.globalPosition().toPoint()
                               - self.frameGeometry().topLeft())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if not getattr(self, "_hover_ready", True) and not (
                e.buttons() & Qt.MouseButton.LeftButton) and not getattr(
                    self, "_edge_bar", False):
            self._hover_ready = True
            if self._collapsed and getattr(self, "_hover_expand", True):
                self._expand_to(False)
        if (getattr(self, "_locked", False)
                and self._press_pos is not None
                and (e.buttons() & Qt.MouseButton.LeftButton)
                and (e.globalPosition().toPoint() - self._press_pos
                     ).manhattanLength() > 4):
            # 锁定状态下拖动 = 取消这次点击，避免拖完误触发开关
            self._drag_cancelled = True
        if (self._collapsed and not getattr(self, "_system_moving", False)
                and self._drag_from is not None
                and self._press_pos is not None
                and (e.buttons() & Qt.MouseButton.LeftButton)
                and (e.globalPosition().toPoint() - self._press_pos
                     ).manhattanLength() > 4):
            try:
                _wh = self.windowHandle()
                if _wh is not None and _wh.startSystemMove():
                    self._system_moving = True
                    self._drag_from = None
                    # 系统拖动不保证持续发 moveEvent；先挂一个兜底，避免状态卡死
                    self._move_save_timer.start(600)
                    try:
                        self._topmost_timer.stop()
                    except Exception:
                        pass
                    super().mouseMoveEvent(e)
                    return
            except Exception:
                pass
        if self._drag_from is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            gp = e.globalPosition().toPoint()
            if (gp - self._press_pos).manhattanLength() > 4:
                self.move(gp - self._drag_from)
            super().mouseMoveEvent(e)
            return
        i = self._idx_at(e.position())
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0
                           else (Qt.CursorShape.ArrowCursor
                                 if getattr(self, "_locked", False)
                                 else Qt.CursorShape.SizeAllCursor))
            self.update()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            # 右键只走 contextMenuEvent，绝不能把右键当成“点击开关”
            self._press_pos = None
            self._drag_from = None
            super().mouseReleaseEvent(e)
            return
        # 普通点击（开关药丸/翻页/空白）不会弹二级菜单，也必须重新开始空闲计时；
        # 拖动则在 _finish_system_move / moved 分支里处理。
        if (not self._collapsed and self._autohide
                and not self._popup_open()):
            self._start_edge_idle()
        if getattr(self, "_system_moving", False):
            self._finish_system_move()
            self._press_pos = None
            self._drag_from = None
            super().mouseReleaseEvent(e)
            return
        if getattr(self, "_was_system_drag", False):
            # 系统拖动已结束，迟到的 release 不能当成点击展开
            self._was_system_drag = False
            self._press_pos = None
            self._drag_from = None
            super().mouseReleaseEvent(e)
            return
        if getattr(self, "_drag_cancelled", False):
            self._drag_cancelled = False
            self._press_pos = None
            self._drag_from = None
            super().mouseReleaseEvent(e)
            return
        moved = False
        if self._press_pos is not None:
            moved = (e.globalPosition().toPoint()
                     - self._press_pos).manhattanLength() > 6
        i = self._idx_at(e.position())
        self._drag_from = None
        self._press_pos = None
        if self._collapsed:
            if moved:
                # 拖小球也必须保存位置，否则默认小球永远记不住上次位置
                self._clamp_to_screen()
                self.moved.emit(self.x(), self.y())
                _side = self._near_edge_side()
                if getattr(self, "_edge_bar", False):
                    if _side:
                        self._snap_edge_bar(_side)
                    else:
                        self._ball_from_edge()
                elif _side:
                    self._snap_edge_bar(_side)
                else:
                    self._start_edge_idle()
            elif getattr(self, "_edge_bar", False):
                # 点一下条：先变回球；鼠标继续停着不会自动撑开整块挂件。
                self._ball_from_edge()
            elif getattr(self, "_click_expand", True):
                self._expand_to(False)
            super().mouseReleaseEvent(e)
            return
        # 点底部页码区域也能翻页，不必只靠滚轮
        if (not moved and self._page_count > 1
                and e.position().y() >= self.BAR_H - 22):
            self._switch_page(1)
            super().mouseReleaseEvent(e)
            return
        if not moved and 0 <= i < len(self._page_items()):
            it = self._page_items()[i]
            try:
                _online = _S.as_bool(it.get("online", True))
            except Exception:
                _online = True
            kind = str(it.get("kind") or "device")
            tr = self.tile_rects()[i]
            in_pill = e.position().x() >= tr.right() - 42
            if kind == "scene":
                # 场景不给属性小窗：右侧「执」执行，正文只提示，不误触整套场景。
                if in_pill:
                    self.itemClicked.emit("scene", str(it.get("key") or ""),
                                          str(it.get("name") or ""), True)
                else:
                    self.itemOpen.emit("scene", str(it.get("key") or ""),
                                       str(it.get("name") or ""))
                super().mouseReleaseEvent(e)
                return
            control = str(it.get("control") or "power")
            _has_power = bool((it.get("caps") or {}).get("has_power", True))
            if _online and control == "power" and in_pill and _has_power:
                # 右侧“开/关”药丸就是直接开关，不再拐弯去弹属性小窗。
                self.itemClicked.emit("device", str(it.get("key") or ""),
                                      str(it.get("name") or ""),
                                      not _S.as_bool(it.get("on")))
            else:
                # 正文/只读设备弹属性小窗；窗帘与空调/灯的滑杆都在里面。
                self._show_details(it, e.globalPosition().toPoint())
        elif moved:
            self._clamp_to_screen()
            self._sync_anchor_from_geometry()
            if self._autohide and not self._collapsed:
                QTimer.singleShot(120, self._maybe_collapse)
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        m = _AutoHideMenu(self)
        self._menu = m
        self._menu_open = True
        self._collapse_timer.stop()
        m.aboutToHide.connect(self._menu_closed)
        idx = self._idx_at(self.mapFromGlobal(e.globalPos()))
        if 0 <= idx < len(self._page_items()):
            m.addAction("查看属性…", lambda: self._show_details(
                self._page_items()[idx], e.globalPos()))
            m.addSeparator()
        m.addAction("管理挂件…", self.manageRequested.emit)
        m.addAction("切换为横向" if getattr(self, "_vertical", False)
                    else "切换为竖向", self._toggle_vertical)
        m.addAction("收起" if not self._collapsed else "展开",
                    lambda: self._expand_to(not self._collapsed))
        m.addSeparator()
        m.addAction("隐藏挂件", self.hideRequested.emit)
        m.addAction("退出嘉米智控", self.exitRequested.emit)
        m.exec(e.globalPos())
        self._menu = None

    def _toggle_vertical(self):
        self._vertical = not bool(getattr(self, "_vertical", False))
        try:
            self._resize_to_items()
            self._clamp_to_screen_keep_anchor()
        except Exception:
            pass
        self.update()
        try:
            self.orientationChanged.emit(bool(self._vertical))
        except Exception:
            pass

    def _clamp_to_screen_keep_anchor(self):
        try:
            av = self._avail_rect()
            if av.isEmpty():
                return
            if (not self._collapsed and self._anchor_pos is not None):
                # 横/竖切换后以原小球锚点为基准重新贴边，避免右侧/底部切换后
                # 窗口缩窄却留在以前展开宽度对应的 left 上，看起来跳离边缘。
                nx = self._anchor_pos.x()
                ny = self._anchor_pos.y()
                if nx + self.width() - 1 > av.right():
                    nx = av.right() - self.width() + 1
                if ny + self.height() - 1 > av.bottom():
                    ny = av.bottom() - self.height() + 1
                nx = max(av.left(), nx)
                ny = max(av.top(), ny)
                self._expand_dx = nx - self._anchor_pos.x()
                self._expand_dy = ny - self._anchor_pos.y()
            else:
                nx = max(av.left(), min(self.x(),
                                        av.right() - self.width() + 1))
                ny = max(av.top(), min(self.y(),
                                       av.bottom() - self.height() + 1))
            if (nx, ny) != (self.x(), self.y()):
                self.move(nx, ny)
        except Exception:
            pass

    def _menu_closed(self):
        self._menu_open = False
        if not self.isVisible():
            return
        if self._details_open:
            return
        if self._autohide and not self._cursor_inside():
            self._collapse_timer.start()
        elif self._autohide and not self._collapsed:
            self._start_edge_idle()

    def _details_closed(self):
        self._details_open = False
        if not self.isVisible():
            return
        if self._autohide and not self._cursor_inside():
            self._collapse_timer.start()
        elif self._autohide and not self._collapsed:
            self._start_edge_idle()

    # ---------- 绘制 ----------
    def paintEvent(self, e):
        c = _palette()
        accent = widget_accent(getattr(self, "_accent_key", "blue"))
        c["accent"] = accent
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0, 0, self.width(), self.height())
        path = QPainterPath()
        # 圆角随几何动画连续插值：展开第一帧和收起最后一帧都不再硬切成圆角方形。
        _is_edge_bar = bool(getattr(self, "_edge_bar", False)
                            and self._collapsed)
        if _is_edge_bar:
            _radius = max(0.0, min(r.width(), r.height()) / 2.0)
        else:
            _expanded_h = (self._vertical_height()
                           if self._vertical else self.BAR_H)
            _morph = max(0.0, min(1.0, (self.height() - self.ORB) /
                                    max(1.0, float(_expanded_h - self.ORB))))
            _radius = 20.0 + (self.ORB / 2.0 - 20.0) * (1.0 - _morph)
        path.addRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5),
                            _radius, _radius)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, c["bg1"]); g.setColorAt(1, c["bg2"])
        p.fillPath(path, g)
        # 主题色不只压一圈描边：叠一层很淡的有色底，让整套挂件颜色更完整。
        _tint = QColor(accent)
        _tint.setAlpha(18 if not isDarkTheme() else 26)
        p.fillPath(path, _tint)
        # 柔光描边：只在挂件外轮廓压一圈低饱和主题色，不做满屏发光。
        if getattr(self, "_glow", True):
            _ring = QColor(accent)
            _ring.setAlpha(150 if not isDarkTheme() else 168)
            p.setPen(QPen(_ring, 1.25))
        else:
            p.setPen(QPen(c["stroke"], 1))
        p.drawPath(path)
        # 顶部柔光高光，避免大色块显得平/死。
        try:
            p.save()
            p.setClipPath(path)
            _sheen = QLinearGradient(0, 0, 0, max(1.0, r.height() * 0.55))
            _sheen.setColorAt(0.0, QColor(255, 255, 255, 24 if isDarkTheme() else 90))
            _sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(QRectF(0, 0, r.width(), r.height() * 0.55), _sheen)
            p.restore()
        except Exception:
            pass

        if self._collapsed:
            if _is_edge_bar:
                # 贴边条用主题色实底，比普通小球更显眼；两端小握点 + 中心数量。
                _bar = QColor(accent)
                _bar.setAlpha(250 if self._edge_hover else 232)
                p.fillPath(path, _bar)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(255, 255, 255, 80), 1))
                p.drawPath(path)
                _lum = (0.299 * _bar.red() + 0.587 * _bar.green()
                        + 0.114 * _bar.blue())
                _fg = QColor("#0B1220") if _lum > 150 else QColor("#FFFFFF")
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_fg)
                _cx, _cy = r.center().x(), r.center().y()
                if r.width() >= r.height():
                    for _dx in (-(r.width() / 2 - 12),
                                (r.width() / 2 - 12)):
                        p.drawEllipse(QPointF(_cx + _dx, _cy), 1.7, 1.7)
                else:
                    for _dy in (-(r.height() / 2 - 12),
                                (r.height() / 2 - 12)):
                        p.drawEllipse(QPointF(_cx, _cy + _dy), 1.7, 1.7)
                p.setPen(_fg)
                p.setFont(_font(12, QFont.Weight.DemiBold))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter,
                           str(len(self._items)))
                p.end()
                return
            # 不再在圆里套第二个圈，也不加无意义的小点；只保留主题色数量。
            p.setPen(QColor(accent))
            p.setFont(_font(17, QFont.Weight.DemiBold))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(len(self._items)))
            p.end()
            return

        page_items = self._page_items()
        for i, tr in enumerate(self.tile_rects()):
            if i >= len(page_items):
                break
            it = page_items[i]
            tr = tr.translated(self._page_offset, 0)
            hot = i == self._hover
            chip = QColor(c["chip"])
            if hot:
                chip = QColor(c["accent"])
                chip.setAlpha(34)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(chip)
            p.drawRoundedRect(tr, 14, 14)

            kind = str(it.get("kind") or "device")
            on = _S.as_bool(it.get("on"))
            try:
                _online = _S.as_bool(it.get("online", True))
            except Exception:
                _online = True
            badge = str(it.get("badge") or ("场" if kind == "scene" else "设"))
            br = QRectF(tr.left() + 11, tr.top() + (tr.height() - 30) / 2, 30, 30)
            bgc = QColor(accent)
            bgc.setAlpha(48 if on or kind == "scene" else 30)
            p.setBrush(bgc)
            p.drawRoundedRect(br, 10, 10)
            p.setPen(c["text"] if on or kind == "scene" else c["sub"])
            p.setFont(_font(12.5, QFont.Weight.DemiBold))
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, badge[:1])

            name = str(it.get("name") or "设备")
            avail = int(tr.width() - 92)
            fm = QFontMetrics(_font(12.5, QFont.Weight.Medium))
            nm = fm.elidedText(name, Qt.TextElideMode.ElideRight, avail)
            p.setPen(c["text"])
            p.setFont(_font(12.5, QFont.Weight.Medium))
            p.drawText(QRectF(tr.left() + 47, tr.top() + 12, avail, 17),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), nm)
            sub = str(it.get("sub") or ("待执行" if kind == "scene" else
                                        ("已开启" if on else "已关闭")))
            if not _online:
                sub = "设备离线"
            fm_sub = QFontMetrics(_font(10.5))
            sub = fm_sub.elidedText(sub, Qt.TextElideMode.ElideRight, max(20, avail))
            p.setPen(c["sub"])
            p.setFont(_font(10.5))
            p.drawText(QRectF(tr.left() + 47, tr.top() + 32, avail, 15),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), sub)

            control = str(it.get("control") or "power")
            if not _online:
                p.setPen(QPen(c["muted"]))
                p.setFont(_font(8.5))
                p.drawText(QRectF(tr.right() - 38, tr.top(),
                                  32, tr.height()),
                           Qt.AlignmentFlag.AlignCenter, "离线")
            elif control != "none" or kind == "scene":
                _no_pwr = (control == "power"
                           and not bool((it.get("caps") or {}).get("has_power", True)))
                pill = QRectF(tr.right() - 34, tr.top() + (tr.height() - 16) / 2, 26, 16)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(c["accent"]
                                  if (control == "position" or _no_pwr or on)
                                  else c["muted"]))
                p.drawRoundedRect(pill, 8, 8)
                p.setPen(QColor("#FFFFFF"))
                p.setFont(_font(9.5, QFont.Weight.DemiBold))
                p.drawText(pill, Qt.AlignmentFlag.AlignCenter,
                           "控" if (control == "position" or _no_pwr) else
                           ("开" if on else ("执" if kind == "scene" else "关")))
            else:
                p.setPen(c["muted"])
                p.setFont(_font(13, QFont.Weight.DemiBold))
                p.drawText(QRectF(tr.right() - 30, tr.top(), 20, tr.height()),
                           Qt.AlignmentFlag.AlignCenter, "›")
        if self._page_count > 1:
            p.setPen(c["muted"])
            p.setFont(_font(9))
            p.drawText(QRectF(0, self.height() - 18, self.width(), 12),
                       Qt.AlignmentFlag.AlignCenter,
                       "%d / %d  ·  滚轮/点这里翻页" % (self._page + 1, self._page_count))
        p.end()


class _ManagerCheck(QCheckBox):
    """可见的方形勾选框；QSS 默认指示器在部分 Windows 主题下会消失。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText("")

    def paintEvent(self, e):
        c = _palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(2.5, 2.5, 17, 17)
        _border = QColor("#7B8494") if isDarkTheme() else QColor("#C9D0DB")
        _fill = QColor("#2B3039") if isDarkTheme() else QColor("#FFFFFF")
        p.setPen(QPen(_border, 1.4))
        p.setBrush(_fill)
        if self.isChecked():
            p.setBrush(QColor(c["accent"]))
            p.setPen(QPen(QColor(c["accent"]), 1.2))
        p.drawRoundedRect(r, 5, 5)
        if self.isChecked():
            path = QPainterPath()
            path.moveTo(6.5, 11)
            path.lineTo(9.4, 14)
            path.lineTo(15.5, 7.2)
            p.setPen(QPen(QColor("#FFFFFF"), 2.0, Qt.PenStyle.SolidLine,
                         Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.end()


class WidgetManager(QDialog):
    """管理挂件：设备 / 场景 / 外观，三页都支持搜索"""

    floatAdd = Signal(str)
    floatClear = Signal()

    def __init__(self, devices, scenes, selected_devices, selected_scenes,
                 rooms=None, opts=None, parent=None):
        super().__init__(parent)
        c = _palette()
        self.setWindowTitle("管理桌面挂件")
        self.resize(920, 680)
        try:
            _av = QApplication.primaryScreen().availableGeometry()
            self.resize(min(920, max(680, _av.width() - 40)),
                        min(680, max(560, _av.height() - 80)))
        except Exception:
            pass
        self.setStyleSheet(f"QDialog{{background:{'#171A20' if isDarkTheme() else '#FFFFFF'};}}")
        self._devices = list(devices or [])
        self._scenes = list(scenes or [])
        _dev_keys = {str(d.get("key") or d.get("did"))
                     for d in self._devices
                     if str(d.get("key") or d.get("did") or "")}
        _sc_keys = {str(sc.get("key") or sc.get("id"))
                    for sc in self._scenes
                    if str(sc.get("key") or sc.get("id") or "")}
        # 已删除的设备/场景 key 不能再算“已选”，否则列表里看不到却会被继续保存
        self._selected_devices = {str(k) for k in (selected_devices or [])
                                  if str(k) in _dev_keys}
        self._selected_scenes = {str(k) for k in (selected_scenes or [])
                                 if str(k) in _sc_keys}
        self._rooms = list(rooms or [])
        opts = opts or {}
        self._float_count = int(opts.get("float_count") or 0)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)
        header = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(3)
        title = QLabel("桌面挂件与设备控制", self)
        title.setStyleSheet(f"background:transparent;color:{c['text'].name()};"
                            "font-size:22px;font-weight:700;")
        left.addWidget(title)
        tip = QLabel("勾选要放上桌面的设备和场景，选一种展开方式，保存后立即生效。", self)
        tip.setWordWrap(True)
        tip.setStyleSheet(f"background:transparent;color:{c['sub'].name()};"
                          "font-size:11.5px;")
        left.addWidget(tip)
        self._summary = QLabel("", self)
        self._summary.setStyleSheet(f"background:transparent;color:{c['muted'].name()};font-size:10.5px;")
        left.addWidget(self._summary)
        _dh = QLabel("设备控制挂件：勾选可控设备 → 保存，桌面出现控制小条；点设备可展开空调温度、灯光亮度/色温。", self)
        _dh.setWordWrap(True)
        _dh.setStyleSheet(
            f"background:rgba(123,167,255,16);color:{c['accent'].name()};"
            f"border:1px solid rgba(123,167,255,60);border-radius:8px;"
            "padding:6px 9px;font-size:10.5px;")
        left.addWidget(_dh)
        header.addLayout(left, 1)
        self._float_btn = PushButton("＋ 装饰小部件", self)
        self._float_btn.setFixedHeight(32)
        self._float_btn.setStyleSheet(
            f"QPushButton{{background:transparent;border:1px solid {c['accent'].name()};"
            f"color:{c['accent'].name()};border-radius:9px;padding:0 14px;font-size:12px;}}"
            f"QPushButton:hover{{background:{c['accent'].name()};color:#FFFFFF;}}")
        self._float_btn.clicked.connect(self._float_menu)
        right = QVBoxLayout(); right.setSpacing(4)
        right.addWidget(self._float_btn, 0, Qt.AlignmentFlag.AlignRight)
        self._make_card_cb = QCheckBox("同时生成单设备悬浮卡", self)
        self._make_card_cb.setStyleSheet(
            f"color:{c['sub'].name()};font-size:10.5px;")
        self._make_card_cb.setToolTip(
            "保存后把第一台已选可控设备生成一张独立桌面卡")
        right.addWidget(self._make_card_cb, 0, Qt.AlignmentFlag.AlignRight)
        self._float_status = None
        header.addLayout(right)
        lay.addLayout(header)
        self._refresh_float_status()
        line = QFrame(self)
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{c['line']};border:none;")
        lay.addWidget(line)

        self.tabs = QTabWidget(self)
        self.tabs.setStyleSheet("QTabWidget::pane{border:none;}")
        self.tabs.tabBar().hide()

        self._build_device_tab()
        self._build_scene_tab()
        self._build_style_tab(opts)

        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self._build_nav())
        body.addWidget(self.tabs, 1)
        lay.addLayout(body, 1)
        self._update_selected()
        try:
            self._summary.setText("可控制 %d 台 · 只显示 %d 台" % (
                len(getattr(self, "_ctrl_devices", [])),
                len(getattr(self, "_disp_devices", []))))
        except Exception:
            pass

        footer = QFrame(self)
        footer.setObjectName("wmFooter")
        footer.setStyleSheet(
            f"QFrame#wmFooter{{border-top:1px solid {c['line']};"
            "background:transparent;}")
        row = QHBoxLayout(footer)
        row.setContentsMargins(0, 12, 0, 0)
        row.setSpacing(10)
        self._selected_lbl = QLabel("已选 0 项", footer)
        self._selected_lbl.setStyleSheet(
            f"background:transparent;color:{c['sub'].name()};font-size:12px;")
        row.addWidget(self._selected_lbl)
        clear = PushButton("清空选择", footer)
        clear.setToolTip("取消所有已选设备与场景（不会立即保存）")
        clear.setCursor(Qt.CursorShape.PointingHandCursor)
        clear.setStyleSheet(
            f"QPushButton{{background:transparent;border:none;color:{c['sub'].name()};"
            "font-size:12px;padding:0 6px;}"
            f"QPushButton:hover{{color:{c['text'].name()};}}"
            f"QPushButton:disabled{{color:{c['muted'].name()};}}")
        self._clear_btn = clear
        clear.clicked.connect(self._clear_selected)
        clear.setEnabled(False)
        row.addWidget(clear)
        row.addStretch(1)
        cancel = PushButton("取消", footer)
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setMinimumSize(88, 40)
        row.addWidget(cancel)
        cancel.clicked.connect(self.reject)
        save = PrimaryPushButton("保存并应用", footer)
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.setMinimumSize(140, 40)
        save.setStyleSheet(
            f"QPushButton{{background:{c['accent'].name()};color:#FFFFFF;"
            "border:none;border-radius:10px;padding:0 26px;"
            "font-size:13px;font-weight:600;}"
            f"QPushButton:hover{{background:{QColor(c['accent']).lighter(112).name()};}}"
            f"QPushButton:pressed{{background:{QColor(c['accent']).darker(108).name()};}}")
        save.clicked.connect(self.accept)
        # 搜索框里按 Enter 不应该误保存挂件
        save.setAutoDefault(False)
        save.setDefault(False)
        row.addWidget(save)
        lay.addWidget(footer)
        # footer 的“已选 N 个”在 __init__ 前面才创建；
        # 这里必须重算一次，否则带已选设备打开时会错误显示“已选 0 个”。
        self._update_selected()
        try:
            import api as _A
            _sc_on = bool(_A.load_cfg().get("shortcuts_enabled", True))
        except Exception:
            _sc_on = True
        if _sc_on:
            QShortcut("Ctrl+F", self, activated=self._focus_search)
            QShortcut("Ctrl+S", self, activated=self.accept)
        # Esc 始终保留，属于对话框基本可退出能力
        QShortcut("Esc", self, activated=self.reject)
        QTimer.singleShot(60, self._focus_search)

    def _build_nav(self):
        c = _palette()
        wrap = QFrame(self)
        wrap.setObjectName("wmNav")
        wrap.setFixedWidth(160)
        wrap.setStyleSheet(
            f"QFrame#wmNav{{background:{c['tile']};border:1px solid {c['line']};"
            "border-radius:14px;}"
            f"QPushButton{{background:transparent;border:none;border-radius:8px;"
            f"color:{c['sub'].name()};font-size:12.5px;text-align:left;"
            "padding:10px 12px;}"
            f"QPushButton:hover{{background:rgba(47,107,255,12);"
            f"color:{c['text'].name()};}}"
            f"QPushButton:checked{{background:rgba(47,107,255,28);"
            f"color:{c['accent'].name()};font-weight:600;}}")
        v = QVBoxLayout(wrap)
        v.setContentsMargins(10, 14, 10, 12)
        v.setSpacing(4)
        cap = QLabel("显示内容", wrap)
        cap.setStyleSheet(f"background:transparent;color:{c['muted'].name()};"
                          "font-size:10px;font-weight:600;padding-left:4px;")
        v.addWidget(cap)
        labels = [
            ("可控设备", len(getattr(self, "_ctrl_devices", []))),
            ("只读设备", len(getattr(self, "_disp_devices", []))),
            ("场景", len(self._scenes)),
            ("外观", 0),
        ]
        self._nav_buttons = []
        self._nav_group = QButtonGroup(wrap)
        for i, (name, n) in enumerate(labels):
            btn = QPushButton(
                ("%s  %d" % (name, n)) if n else name, wrap)
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(38)
            btn.clicked.connect(
                lambda _=False, _i=i: self.tabs.setCurrentIndex(_i))
            self._nav_group.addButton(btn, i)
            self._nav_buttons.append(btn)
            v.addWidget(btn)
        v.addStretch(1)
        self.tabs.currentChanged.connect(
            lambda i: self._nav_buttons[i].setChecked(True)
            if 0 <= i < len(self._nav_buttons) else None)
        self._nav_buttons[0].setChecked(True)
        return wrap

    def _focus_search(self):
        try:
            idx = self.tabs.currentIndex()
            prefix = {0: "ctrl", 1: "disp"}.get(idx)
            if prefix:
                getattr(self, "_%s_search" % prefix).setFocus()
            elif idx == 2 and getattr(self, "sc_search", None) is not None:
                self.sc_search.setFocus()
        except Exception:
            pass

    def _check_rows(self, page, items, selected, on_change, cols=2):
        from PySide6.QtWidgets import QScrollArea, QWidget as _W
        area = QScrollArea(page)
        area.setWidgetResizable(True)
        area.setStyleSheet("QScrollArea{border:none;background:transparent;}")
        area.viewport().setStyleSheet("background:transparent;")
        holder = _W(); holder.setStyleSheet("background:transparent;")
        box = QGridLayout(holder); box.setContentsMargins(0, 0, 0, 0)
        box.setHorizontalSpacing(8); box.setVerticalSpacing(8)
        rows = []
        c = _palette()
        for _idx, item in enumerate(items):
            key, name, sub = item[:3]
            _badge = str(item[3]) if len(item) > 3 and item[3] else (name or "设")[:1]
            row = QFrame(holder)
            _line = "#3A404C" if isDarkTheme() else c["line"]
            row.setObjectName("wmRow")
            _base_row = (f"QFrame#wmRow{{background:{c['tile']};"
                         f"border:1px solid {_line};border-radius:9px;}}")
            _sel_row = (f"QFrame#wmRow{{background:rgba(47,107,255,22);"
                        f"border:1px solid {c['accent'].name()};"
                        "border-radius:9px;}")
            row.setStyleSheet(_base_row)
            row.setMinimumHeight(58)
            rl = QHBoxLayout(row); rl.setContentsMargins(10, 8, 10, 8)
            badge = QLabel(_badge[:1], row)
            badge.setFixedSize(28, 28)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(
                f"background:rgba(47,107,255,28);color:{c['accent'].name()};"
                "border-radius:8px;font-size:11px;font-weight:700;")
            rl.addWidget(badge)
            cb = _ManagerCheck(row)
            cb.setChecked(key in selected)
            lab = QLabel(name, row)
            _fm = QFontMetrics(_font(12.5, QFont.Weight.DemiBold))
            lab.setText(_fm.elidedText(str(name), Qt.TextElideMode.ElideRight, 190))
            lab.setToolTip(str(name))
            lab.setStyleSheet(f"background:transparent;color:{c['text'].name()};"
                              "font-size:12.5px;font-weight:600;")
            cap = QLabel(sub, row)
            cap.setStyleSheet(f"background:transparent;color:{c['sub'].name()};"
                              "font-size:10.5px;")
            rl.addWidget(cb)
            mid = QVBoxLayout(); mid.setSpacing(1)
            mid.addWidget(lab); mid.addWidget(cap)
            rl.addLayout(mid, 1)
            # 整行可点：文字区域不拦截鼠标，点击行也能勾选/取消
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            for _lb in (lab, cap):
                _lb.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            row._cb = cb
            def _row_release(_e, _cb=cb):
                if _e.button() == Qt.MouseButton.LeftButton:
                    _cb.toggle()
            row.mouseReleaseEvent = _row_release
            cb.toggled.connect(lambda _=False, k=key: on_change(k))
            def _paint_row(_on=False, _cb=cb, _row=row,
                           _a=_base_row, _b=_sel_row):
                _row.setStyleSheet(_b if _cb.isChecked() else _a)
            cb.toggled.connect(_paint_row)
            _paint_row()
            box.addWidget(row, _idx // cols, _idx % cols)
            rows.append((key, name + " " + sub, sub, cb, row))
        for _c in range(cols):
            box.setColumnStretch(_c, 1)
        # 把多余高度留给底部空行，设备卡保持 58px，不被拉成整屏高
        box.setRowStretch((len(items) + cols - 1) // cols, 1)
        area.setWidget(holder)
        return area, rows

    def _build_device_tab(self):
        c = _palette()
        ctrl = [d for d in self._devices if str(d.get("control") or "power") != "none"]
        disp = [d for d in self._devices if str(d.get("control") or "power") == "none"]
        self._ctrl_devices, self._disp_devices = ctrl, disp
        _cols = 2
        self._build_group_tab("可控设备", ctrl, "ctrl", cols=_cols)
        self._build_group_tab("只读设备", disp, "disp", cols=_cols)

    def _build_group_tab(self, title, devices, prefix, cols=2):
        c = _palette()
        page = QWidget(self)
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 10, 0, 0)
        v.setSpacing(8)
        row = QHBoxLayout()
        search = LineEdit(page)
        search.setPlaceholderText("搜索%s设备…" % title)
        room = ComboBox(page)
        room.addItem("全部房间")
        for r in self._rooms:
            room.addItem(str(r))
        row.addWidget(search, 1)
        row.addWidget(room)
        v.addLayout(row)
        _kind = "可控制" if title == "可控设备" else "只能显示"
        _help = QLabel(
            "勾选要放上桌面的%s设备；这类设备%s。" % (title, _kind),
            page)
        _help.setStyleSheet(f"background:transparent;color:{c['sub'].name()};"
                            "font-size:10.5px;")
        v.addWidget(_help)
        items = [(str(d.get("key") or d.get("did")), str(d.get("name") or "设备"),
                  str(d.get("room") or d.get("sub") or "未分房间"),
                  str(d.get("badge") or (d.get("name") or "设")[:1])) for d in devices]
        area, rows = self._check_rows(page, items, self._selected_devices,
                                      self._toggle_device, cols=cols)
        v.addWidget(area, 1)
        if not items:
            hint = QLabel("这里还没有%s" % title, page)
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hint.setStyleSheet(f"background:transparent;color:{c['muted'].name()};font-size:12px;")
            v.addWidget(hint)
        def _filter(*_a, rows=rows, search=search, room=room):
            q = search.text().strip().lower()
            rr = room.currentText()
            for key, text, rtext, cb, rw in rows:
                rw.setVisible((not q or q in text.lower()) and
                              (rr == "全部房间" or rtext == rr))
        search.textChanged.connect(_filter)
        room.currentTextChanged.connect(lambda _t: _filter())
        setattr(self, "_%s_rows" % prefix, rows)
        setattr(self, "_%s_search" % prefix, search)
        self.tabs.addTab(page, "%s  %d" % (title, len(devices)))

    def _toggle_device(self, key):
        key = str(key)
        if key in self._selected_devices:
            self._selected_devices.discard(key)
        else:
            self._selected_devices.add(key)
        self._update_selected()

    def _filter_devices(self, *_):
        """兼容旧调用：设备页实际由 _build_group_tab 的局部过滤接管。"""
        for attr in ("_ctrl_search", "_disp_search"):
            _s = getattr(self, attr, None)
            if _s is not None:
                _s.textChanged.emit(_s.text())

    def _build_scene_tab(self):
        page = QWidget(self)
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(8)
        self.sc_search = LineEdit(page)
        self.sc_search.setPlaceholderText("搜索场景…")
        self.sc_search.textChanged.connect(self._filter_scenes)
        v.addWidget(self.sc_search)
        _sh = QLabel("勾选要放上桌面的场景；点挂件右侧「执」才会执行。", page)
        _sh.setStyleSheet(f"background:transparent;color:{_palette()['sub'].name()};"
                          "font-size:10.5px;")
        v.addWidget(_sh)
        items = [(str(s.get("key") or s.get("id")), str(s.get("name") or "场景"),
                  str(s.get("sub") or ("本地" if s.get("local") else "米家云")),
                  "场") for s in self._scenes]
        area, self._sc_rows = self._check_rows(
            page, items, self._selected_scenes, self._toggle_scene, cols=1)
        v.addWidget(area, 1)
        self.tabs.addTab(page, "场景  %d" % len(self._scenes))

    def _toggle_scene(self, key):
        key = str(key)
        if key in self._selected_scenes:
            self._selected_scenes.discard(key)
        else:
            self._selected_scenes.add(key)
        self._update_selected()

    def _filter_scenes(self, *_):
        q = self.sc_search.text().strip().lower()
        for key, text, sub, cb, row in getattr(self, "_sc_rows", []):
            row.setVisible(not q or q in text.lower())

    def _build_style_tab(self, opts):
        c = _palette()
        page = QWidget(self)
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 14, 0, 0)
        v.setSpacing(12)
        _mode = str(opts.get("expand_mode") or "")
        if _mode not in ("hover", "click"):
            _mode = ("click" if (opts.get("click_expand")
                                 and not opts.get("hover_expand", True))
                     else "hover")
        _sec = QLabel("收起后怎么展开", page)
        _sec.setStyleSheet(f"background:transparent;color:{c['text'].name()};"
                           "font-size:13px;font-weight:700;")
        v.addWidget(_sec)
        self.hover_radio = RadioButton("鼠标移上去自动展开", page)
        self.click_radio = RadioButton("单击收起状态再展开", page)
        self._mode_group = QButtonGroup(page)
        self._mode_group.addButton(self.hover_radio)
        self._mode_group.addButton(self.click_radio)
        self.hover_radio.setChecked(_mode == "hover")
        self.click_radio.setChecked(_mode == "click")
        for _rb in (self.hover_radio, self.click_radio):
            _rb.setStyleSheet("font-size:12.5px;")
            v.addWidget(_rb)
        _eh = QLabel("二选一。右键菜单始终可以手动展开/收起。", page)
        _eh.setStyleSheet(f"background:transparent;color:{c['sub'].name()};"
                          "font-size:10.5px;")
        v.addWidget(_eh)
        self.hover_radio.toggled.connect(
            lambda _=False: self._update_selected())
        self.click_radio.toggled.connect(
            lambda _=False: self._update_selected())
        _line = QFrame(page)
        _line.setFixedHeight(1)
        _line.setStyleSheet(f"background:{c['line']};border:none;")
        v.addWidget(_line)
        _sec2 = QLabel("外观与行为", page)
        _sec2.setStyleSheet(f"background:transparent;color:{c['text'].name()};"
                            "font-size:13px;font-weight:700;")
        v.addWidget(_sec2)
        # 主题色 / 柔光：和个性化同一套色名，保存后立即应用到桌面挂件。
        _color_row = QHBoxLayout()
        _color_row.setContentsMargins(0, 0, 0, 0)
        _color_lbl = QLabel("主题色", page)
        _color_lbl.setStyleSheet(f"background:transparent;color:{c['text'].name()};"
                                 "font-size:12px;")
        _color_row.addWidget(_color_lbl, 1)
        self.accent_combo = ComboBox(page)
        for _label, _key in (("雾蓝", "blue"), ("薄荷", "mint"),
                             ("紫罗兰", "violet"), ("琥珀", "amber"),
                             ("玫瑰", "rose")):
            self.accent_combo.addItem(_label, userData=_key)
        try:
            _ak = str(opts.get("accent") or "blue")
            _ai = next((i for i in range(self.accent_combo.count())
                        if self.accent_combo.itemData(i) == _ak), 0)
            self.accent_combo.setCurrentIndex(_ai)
        except Exception:
            self.accent_combo.setCurrentIndex(0)
        self.accent_combo.setFixedWidth(120)
        self.accent_combo.currentIndexChanged.connect(
            lambda _=0: self._update_selected())
        _color_row.addWidget(self.accent_combo, 0)
        v.addLayout(_color_row)
        _dense_row = QHBoxLayout()
        _dense_row.setContentsMargins(0, 0, 0, 0)
        _dense_lbl = QLabel("挂件尺寸", page)
        _dense_lbl.setStyleSheet(f"background:transparent;color:{c['text'].name()};"
                                 "font-size:12px;")
        _dense_row.addWidget(_dense_lbl, 1)
        self.density_combo = ComboBox(page)
        for _label, _key in (("紧凑", "compact"), ("标准", "standard"),
                             ("宽敞", "spacious")):
            self.density_combo.addItem(_label, userData=_key)
        try:
            _dk = str(opts.get("density") or "standard")
            _di = next((i for i in range(self.density_combo.count())
                        if self.density_combo.itemData(i) == _dk), 1)
            self.density_combo.setCurrentIndex(_di)
        except Exception:
            self.density_combo.setCurrentIndex(1)
        self.density_combo.setFixedWidth(120)
        self.density_combo.currentIndexChanged.connect(
            lambda _=0: self._update_selected())
        _dense_row.addWidget(self.density_combo, 0)
        v.addLayout(_dense_row)
        self.glow_cb = CheckBox("柔和轮廓光", page)
        self.glow_cb.setChecked(bool(opts.get("glow", True)))
        self.glow_cb.setToolTip("沿挂件外轮廓画一圈低饱和主题色；关闭后是纯细边框")
        self.glow_cb.setStyleSheet("font-size:12px;")
        v.addWidget(self.glow_cb)
        self.vertical_cb = CheckBox("竖排（靠屏幕边缘时更紧凑）", page)
        self.vertical_cb.setChecked(bool(opts.get("vertical")))
        self.vertical_cb.toggled.connect(
            lambda _=False: self._update_selected())
        self.autohide_cb = CheckBox("鼠标移开自动收起（贴边时成条）", page)
        self.autohide_cb.setChecked(bool(opts.get("autohide", True)))
        self.autostart_cb = CheckBox("启动软件时自动显示挂件", page)
        self.autostart_cb.setChecked(bool(opts.get("auto_start", True)))
        self.game_hide_cb = CheckBox("全屏守卫：游戏/全屏时隐藏挂件、浮窗、观测（默认关）", page)
        self.game_hide_cb.setChecked(bool(opts.get("game_hide", False)))
        for cb in (self.vertical_cb, self.autohide_cb, self.autostart_cb,
                   self.game_hide_cb):
            cb.setStyleSheet("font-size:12px;")
            v.addWidget(cb)
        hint = QLabel("拖动挂件可移动位置；右键可以展开/收起、管理、隐藏或退出。", page)
        hint.setWordWrap(True)
        hint.setStyleSheet(f"background:transparent;color:{c['muted'].name()};"
                           "font-size:11px;")
        v.addWidget(hint)
        v.addStretch(1)
        # 外观项变多后，小屏/高缩放下整页会超出管理窗高度；放进滚动区，
        # 保证最后几项和底部“保存”永远可见、可操作。
        try:
            from PySide6.QtWidgets import QScrollArea as _SA
            _scroll = _SA(self)
            _scroll.setWidgetResizable(True)
            _scroll.setFrameShape(QFrame.Shape.NoFrame)
            _scroll.setStyleSheet(
                "QScrollArea{background:transparent;border:none;}"
                "QScrollArea > QWidget > QWidget{background:transparent;}"
                "QScrollBar:vertical{width:8px;background:transparent;margin:2px;}"
                f"QScrollBar::handle:vertical{{background:{c['line']};"
                "border-radius:4px;min-height:28px;}"
                "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}")
            _scroll.viewport().setStyleSheet("background:transparent;")
            _scroll.setWidget(page)
            self.tabs.addTab(_scroll, "外观")
        except Exception:
            self.tabs.addTab(page, "外观")

    def _update_selected(self):
        try:
            n = len(self._selected_devices) + len(self._selected_scenes)
            self._selected_lbl.setText("已选 %d 项" % n)
            _mode = ("click" if getattr(self, "click_radio", None)
                     is not None and self.click_radio.isChecked()
                     else "hover")
            if hasattr(self, "_summary"):
                self._summary.setText(
                    "已选 %d 项 · 设备 %d · 场景 %d · %s"
                    % (n, len(self._selected_devices),
                       len(self._selected_scenes),
                       "单击展开" if _mode == "click" else "悬停展开"))
            if hasattr(self, "_clear_btn"):
                self._clear_btn.setEnabled(n > 0)
        except Exception:
            pass

    def _clear_selected(self):
        self._selected_devices.clear()
        self._selected_scenes.clear()
        for attr in ("_ctrl_rows", "_disp_rows", "_sc_rows"):
            for key, text, sub, cb, row in (getattr(self, attr, []) or []):
                cb.blockSignals(True)
                cb.setChecked(False)
                cb.blockSignals(False)
        self._update_selected()

    def _refresh_float_status(self):
        try:
            self._float_status.setText(
                ("已添加 %d 个悬浮小部件" % self._float_count)
                if self._float_count else "还没有悬浮小部件")
        except Exception:
            pass

    def _clear_floats(self):
        try:
            self.floatClear.emit()
        finally:
            self._float_count = 0
            self._refresh_float_status()

    def _emit_float(self, kind):
        self.floatAdd.emit(kind)
        self._float_count += 1
        self._refresh_float_status()

    def _float_menu(self):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        for label, kind in (("设备概览", "status"), ("电子时钟", "digital"),
                            ("番茄钟", "pomodoro"), ("计数器", "counter"),
                            ("便签", "note"), ("语录 / 轮播", "quote")):
            menu.addAction("添加" + label, lambda _=False, k=kind: self._emit_float(k))
        if self._float_count:
            menu.addSeparator()
            menu.addAction("清空全部悬浮小部件", self._clear_floats)
        menu.exec(self._float_btn.mapToGlobal(self._float_btn.rect().bottomLeft()))

    def result_data(self):
        try:
            _ak = str(self.accent_combo.itemData(self.accent_combo.currentIndex())
                      or "blue")
        except Exception:
            _ak = "blue"
        try:
            _dk = str(self.density_combo.itemData(
                self.density_combo.currentIndex()) or "standard")
        except Exception:
            _dk = "standard"
        return {"devices": sorted(self._selected_devices),
                "make_card": bool(getattr(self, "_make_card_cb", None)
                                  and self._make_card_cb.isChecked()),
                "scenes": sorted(self._selected_scenes),
                "vertical": self.vertical_cb.isChecked(),
                "autohide": self.autohide_cb.isChecked(),
                "auto_start": self.autostart_cb.isChecked(),
                "expand_mode": ("click" if self.click_radio.isChecked()
                                else "hover"),
                "hover_expand": self.hover_radio.isChecked(),
                "click_expand": self.click_radio.isChecked(),
                "game_hide": self.game_hide_cb.isChecked(),
                "accent": _ak,
                "density": _dk,
                "glow": self.glow_cb.isChecked()}
