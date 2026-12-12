# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 设备卡片（Line-art 版）

规范：左侧只放一个 24px 的大号 FluentIcon 线条图标（单一纯色、无背景色块、无阴影特效）；
      右侧按能力放控件：灯/插座→SwitchButton，传感器→大号数值，摄像机→LIVE，空调→温度；
      全部 QHBoxLayout/QVBoxLayout 排版，无 setGeometry；刷新只改文本与开关状态，不重建控件。
"""
import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CardWidget, CaptionLabel, FluentIcon,
                            SubtitleLabel, SwitchButton, isDarkTheme)

import api as A

log = logging.getLogger("card")

# 设备类型 -> FluentIcon 线条图标（全部为微软风单色矢量）
ICON_MAP = {
    "light": "BRIGHTNESS",
    "switch": "POWER_BUTTON",
    "ac": "CLOUD",
    "curtain": "EMBED",
    "camera": "CAMERA",
    "speaker": "MUSIC",
    "router": "WIFI",
    "sensor": "HEART",
    "watch": "HISTORY",
    "scale": "FIT_PAGE",
    "box": "DOCUMENT",
}


def icon_for(kind: str) -> QIcon:
    """取 FluentIcon 单色线条图标；缺失时退回 HOME，绝不抛异常"""
    ficon = getattr(FluentIcon, ICON_MAP.get(kind, "DOCUMENT"), FluentIcon.HOME)
    color = QColor("#E5E7EB" if isDarkTheme() else "#4B5563")
    try:
        return ficon.icon(color=color)
    except Exception:
        try:
            return ficon.icon()
        except Exception:
            return QIcon()


class DeviceRow(CardWidget):
    """一行设备：大号线条图标 + 名称/状态 + 能力匹配的控件"""

    def __init__(self, d, on_toggle=None, on_open=None, parent=None):
        super().__init__(parent)
        self.did = d["did"]
        self.name = A.zh_name(d)
        self.kind = A.bucket(d)
        self.on_toggle = on_toggle
        self.on_open = on_open
        self.vals = {}
        self.setStyleSheet(
            "CardWidget{background:#FFFFFF;border:1px solid #ECEFF3;border-radius:8px;}"
            "CardWidget:hover{background:#FAFBFC;border-color:#DDE4EC;}")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)      # 克制留白
        lay.setSpacing(14)

        self.icon = QLabel(self)                    # 唯一图标：24px 线条，干净
        self.icon.setFixedSize(24, 24)
        self.icon.setPixmap(icon_for(self.kind).pixmap(22, 22))
        self.icon.setStyleSheet("background:transparent;")
        lay.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)

        text = QHBoxLayout()
        text.setSpacing(8)
        self.title = BodyLabel(self.name, self)
        self.title.setTextFormat(Qt.TextFormat.PlainText)      # 防注入
        self.title.setStyleSheet("background:transparent;")
        self.status = CaptionLabel("● 在线" if d.get("isOnline") else "○ 离线", self)
        self.status.setStyleSheet("background:transparent;color:#9CA3AF;")
        text.addWidget(self.title)
        text.addWidget(self.status)
        text.addStretch(1)
        lay.addLayout(text, 1)

        self.switch = None
        self.value = None
        if self.kind in ("light", "switch"):
            self.switch = SwitchButton(self)
            if hasattr(self.switch, "setOnText"):
                self.switch.setOnText("")
                self.switch.setOffText("")
            if on_toggle:
                self.switch.checkedChanged.connect(lambda v: self.on_toggle(self, v))
            lay.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)
        elif self.kind == "sensor":
            self.value = SubtitleLabel("读取中", self)
            self.value.setStyleSheet("background:transparent;font-size:17px;"
                                     "font-weight:600;color:#0EA5E9;")
            self.value.setMinimumWidth(76)
            self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lay.addWidget(self.value, 0, Qt.AlignmentFlag.AlignVCenter)
        elif self.kind == "camera":
            tag = CaptionLabel("● LIVE", self)
            tag.setStyleSheet("color:#EF4444;font-weight:600;")
            lay.addWidget(tag, 0, Qt.AlignmentFlag.AlignVCenter)
        elif self.kind == "ac":
            self.value = SubtitleLabel("读取中", self)
            self.value.setStyleSheet("background:transparent;font-size:16px;"
                                     "font-weight:600;color:#0284C7;")
            self.value.setMinimumWidth(76)
            self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lay.addWidget(self.value, 0, Qt.AlignmentFlag.AlignVCenter)

        if self.kind in ("ac", "camera"):
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if self.kind in ("ac", "camera") and self.on_open:
            self.on_open(self)
        super().mouseReleaseEvent(e)

    # ---- 刷新只改这些，不重建控件 ----
    def set_online(self, online: bool):
        txt = "● 在线" if online else "○ 离线"
        if self.status.text() != txt:
            self.status.setText(txt)
            self.status.setStyleSheet("color:#9CA3AF;" if online else "color:#C7CDD6;")

    def set_on(self, on: bool):
        if self.switch is None or self.switch.isChecked() == on:
            return
        self.switch.blockSignals(True)
        self.switch.setChecked(on)
        self.switch.blockSignals(False)

    def set_temp(self):
        if self.value is None or self.kind not in ("sensor", "ac"):
            return
        t, h = self.vals.get("temp"), self.vals.get("hum")
        if self.kind == "ac":
            txt = f"{t}°C" if t is not None else "读取中"
        else:
            txt = f"{t}°C" if t is not None else (f"{h}%" if h is not None else "读取中")
        if self.value.text() != txt:
            self.value.setText(txt)


if __name__ == "__main__":
    # 演示：骨架 + 6 行示例卡片
    import sys
    from PySide6.QtWidgets import QApplication
    import shell as S

    S.setup_logging()
    app = QApplication(sys.argv)
    win = S.Shell()
    demo = [
        {"name": "卧室大灯", "did": "d1", "model": "shhf.light.slcwb3",
         "spec_type": "urn:miot-spec-v2:device:light:0000A001:x:1", "isOnline": True},
        {"name": "书桌插座", "did": "d2", "model": "cuco.plug.v3",
         "spec_type": "urn:miot-spec-v2:device:plug:0000A005:x:1", "isOnline": True},
        {"name": "副卧空调", "did": "d3", "model": "xiaomi.aircondition.m4",
         "spec_type": "urn:miot-spec-v2:device:air-condition:0000A004:x:1", "isOnline": True},
        {"name": "副卧房间温度", "did": "d4", "model": "miaomiaoce.sensor_ht.t9",
         "spec_type": "urn:miot-spec-v2:device:sensor:0000A00B:x:1", "isOnline": True},
        {"name": "门口摄像机", "did": "d5", "model": "chuangmi.camera.ipc009",
         "spec_type": "urn:miot-spec-v2:device:camera:0000A00D:x:1", "isOnline": True},
        {"name": "路由器", "did": "d6", "model": "xiaomi.router.r4cm",
         "spec_type": "urn:miot-spec-v2:device:router:0000A00C:x:1", "isOnline": False},
    ]
    for d in demo:
        win.page_devices.add_row(DeviceRow(d))
    win.show()
    sys.exit(app.exec())
