# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""工具页：挂件、定时、运行状态、关于，全都在导航里，不用翻托盘"""
from __future__ import annotations

import os

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)
from qfluentwidgets import ComboBox, FluentIcon, PushButton, SwitchButton, isDarkTheme


def _c():
    dark = isDarkTheme()
    return {
        "card": "#1B1E24" if dark else "#FFFFFF",
        "line": "#2A2E36" if dark else "#EEF0F3",
        "text": "#F2F5FA" if dark else "#0B0F17",
        "sub": "#B4BCC8" if dark else "#5B6472",
        "muted": "#98A2B3" if dark else "#8A93A3",
        "tile": "#22262E" if dark else "#F1F4FA",
        "accent": "#7BA7FF" if dark else "#2F6BFF",
        "good": "#5FE0B7" if dark else "#12B886",
        "warn": "#FFB4A8" if dark else "#E8590C",
    }


STATUS_DOT = "●"


class ToolCard(QFrame):
    def __init__(self, icon, title, desc, parent=None):
        super().__init__(parent)
        c = _c()
        self.setObjectName("ToolCard")
        self.setStyleSheet(
            f"#ToolCard{{background:{c['card']};border:1px solid {c['line']};"
            "border-radius:16px;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(14)

        tile = QFrame(self)
        tile.setFixedSize(44, 44)
        tile.setStyleSheet(f"background:{c['tile']};border-radius:12px;border:none;")
        tl = QVBoxLayout(tile)
        tl.setContentsMargins(0, 0, 0, 0)
        ic = QLabel(tile)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        try:
            ic.setPixmap(icon.icon(color=QColor(c["accent"])).pixmap(22, 22))
        except Exception:
            ic.setText("·")
        tl.addWidget(ic)
        lay.addWidget(tile)

        box = QVBoxLayout()
        box.setSpacing(3)
        self.title = QLabel(title, self)
        self.title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:14px;font-weight:600;")
        self.desc = QLabel(desc, self)
        self.desc.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:12.5px;")
        self.desc.setWordWrap(True)
        box.addWidget(self.title)
        box.addWidget(self.desc)
        lay.addLayout(box, 1)

        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def add_button(self, text, slot, primary=False):
        b = PushButton(text, self)
        if primary:
            c = _c()
            b.setStyleSheet(
                "PushButton{background:%s;color:#FFFFFF;border:none;"
                "border-radius:8px;padding:6px 14px;font-size:12px;}"
                "PushButton:hover{opacity:.9;}"
                "PushButton:disabled{background:#AEB8C8;color:#FFFFFF;}"
                % c["accent"])
        b.clicked.connect(slot)
        self.actions.addWidget(b)
        return b

    def add_status(self, text=""):
        c = _c()
        lab = QLabel(text, self)
        lab.setStyleSheet(
            f"background:transparent;color:{c['muted']};font-size:12px;")
        self.actions.insertWidget(0, lab)
        return lab


class CommandCard(QFrame):
    """内嵌在工具页里的口令台"""

    run = Signal(str, str, str)   # kind, key, action
    hotkeyChanged = Signal(str)
    voiceAutoChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        c = _c()
        self.setObjectName("CommandCard")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.setStyleSheet(
            f"CommandCard{{background:{c['card']};border:1px solid {c['line']};"
            "border-radius:16px;}")
        self._devices = []
        self._scenes = []
        self._provider = None
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(6)
        self.title = QLabel("命令台", self)
        self.title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:14px;font-weight:600;")
        v.addWidget(self.title)
        self.desc = QLabel("打开灯 / 关空调 / 执行场景；支持本地语音开关，说设备名即可。", self)
        self.desc.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:12.5px;")
        v.addWidget(self.desc)
        from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("输入口令：打开大灯")
        self.edit.setClearButtonEnabled(True)
        self.edit.setStyleSheet(
            f"QLineEdit{{background:{c['tile']};border:1px solid {c['line']};"
            f"border-radius:10px;padding:8px 12px;font-size:13px;color:{c['text']};"
            f"selection-background-color:{c['accent']};selection-color:#FFFFFF;"
            f"placeholder-text-color:{c['muted']};}}"
            f"QLineEdit:focus{{border:1px solid {c['accent']};}}")
        self.edit.textChanged.connect(self._refresh)
        self.edit.returnPressed.connect(self._accept)
        v.addWidget(self.edit)
        from PySide6.QtWidgets import QHBoxLayout as _HB
        hk_row = _HB()
        hk_lab = QLabel("唤出快捷键", self)
        hk_lab.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11px;")
        hk_row.addWidget(hk_lab)
        self._hk_lab = hk_lab
        from ui import HotkeyBox
        self.hotkey = HotkeyBox("", self, width=150, height=26,
                                placeholder="未设置（点此录制）")
        self.hotkey.captured.connect(self._on_hotkey)
        hk_row.addWidget(self.hotkey)
        clear = QPushButton("清除", self)
        clear.setStyleSheet(
            f"QPushButton{{background:transparent;border:none;font-size:11px;color:{_c()['text']};}}"
            "QPushButton:hover{color:#8CC8FF;}")
        clear.clicked.connect(self._clear_hotkey)
        self._clear_btn = clear
        hk_row.addWidget(clear)
        hk_row.addStretch(1)
        v.addLayout(hk_row)
        from qfluentwidgets import CheckBox as _CB
        self.voice_auto = _CB("打开口令台时自动开始语音", self)
        self.voice_auto.setStyleSheet(f"font-size:11px;color:{c['text']};")
        self.voice_auto.setChecked(True)
        self.voice_auto.toggled.connect(self.voiceAutoChanged.emit)
        v.addWidget(self.voice_auto)
        self.list = QListWidget(self)
        self.list.setStyleSheet(
            "QListWidget{background:transparent;border:none;font-size:12px;}"
            "QListWidget::item{padding:7px 4px;border-radius:8px;}")
        self.list.setMaximumHeight(128)
        self.list.setStyleSheet(
            f"QListWidget{{background:{c['tile']};border:1px solid {c['line']};"
            f"border-radius:10px;font-size:12.5px;padding:4px;color:{c['text']};}}"
            f"QListWidget::item{{padding:8px 6px;border-radius:7px;color:{c['text']};}}"
            f"QListWidget::item:selected{{background:{c['accent']};color:#FFFFFF;}}"
            f"QListWidget::item:disabled{{color:{c['muted']};}}")
        self.list.hide()
        self.list.itemClicked.connect(lambda _: self._accept())
        v.addWidget(self.list)
        from PySide6.QtWidgets import QHBoxLayout as _H
        self.recent_row = _H()
        self.recent_row.setSpacing(6)
        v.addLayout(self.recent_row)
        self._matches = []

    def refresh_theme(self):
        """主题切换后重刷命令台内部控件，避免深底黑字。"""
        c = _c()
        self.setStyleSheet(
            f"#CommandCard{{background:{c['card']};border:1px solid {c['line']};"
            "border-radius:16px;}")
        try:
            self.title.setStyleSheet(
                f"background:transparent;color:{c['text']};font-size:14px;font-weight:600;")
            self.desc.setStyleSheet(
                f"background:transparent;color:{c['sub']};font-size:12.5px;")
        except Exception:
            pass
        self.edit.setStyleSheet(
            f"QLineEdit{{background:{c['tile']};border:1px solid {c['line']};"
            f"border-radius:10px;padding:8px 12px;font-size:13px;color:{c['text']};"
            f"selection-background-color:{c['accent']};selection-color:#FFFFFF;"
            f"placeholder-text-color:{c['muted']};}}"
            f"QLineEdit:focus{{border:1px solid {c['accent']};}}")
        self.list.setStyleSheet(
            f"QListWidget{{background:{c['tile']};border:1px solid {c['line']};"
            f"border-radius:10px;font-size:12.5px;padding:4px;color:{c['text']};}}"
            f"QListWidget::item{{padding:8px 6px;border-radius:7px;color:{c['text']};}}"
            f"QListWidget::item:selected{{background:{c['accent']};color:#FFFFFF;}}"
            f"QListWidget::item:disabled{{color:{c['muted']};}}")
        try:
            self._clear_btn.setStyleSheet(
                f"QPushButton{{background:transparent;border:none;font-size:11px;color:{c['text']};}}"
                "QPushButton:hover{color:#8CC8FF;}")
            self.voice_auto.setStyleSheet(f"font-size:11px;color:{c['text']};")
            self._hk_lab.setStyleSheet(
                f"background:transparent;color:{c['text']};font-size:11px;")
        except Exception:
            pass

    def _on_hotkey(self, combo):
        combo = str(combo or "")
        if combo and not any(m in combo.lower() for m in
                             ("ctrl", "alt", "shift", "win")):
            try:
                self.hotkey._cancel()
            except Exception:
                pass
            return
        self.hotkeyChanged.emit(combo)

    def set_voice_auto(self, on):
        try:
            self.voice_auto.blockSignals(True)
            self.voice_auto.setChecked(bool(on))
            self.voice_auto.blockSignals(False)
        except Exception:
            pass

    def set_hotkey(self, combo):
        try:
            self.hotkey._orig = combo or ""
            self.hotkey.setText(combo or "未设置（点此录制）")
        except Exception:
            pass

    def _clear_hotkey(self):
        try:
            self.hotkey._cancel()
            self.hotkeyChanged.emit("")
        except Exception:
            pass

    def set_commands(self, devices, scenes):
        self._devices = list(devices or [])
        self._scenes = list(scenes or [])

    def set_provider(self, fn):
        self._provider = fn

    def _parse(self, text):
        t = (text or "").strip()
        for word, val in (("打开", True), ("开启", True), ("关掉", False),
                          ("关闭", False)):
            if t.startswith(word):
                return t[len(word):].strip(), val
        if t.startswith("执行") or t.startswith("运行"):
            return t[2:].strip(), "scene"
        if t in ("开", "关"):
            return "", None
        return t, None

    def refresh(self):
        self._refresh()

    def _refresh(self):
        if self._provider is not None and not self._devices:
            try:
                devs, scenes = self._provider()
                self._devices = list(devs or [])
                self._scenes = list(scenes or [])
            except Exception:
                pass
        q, action = self._parse(self.edit.text())
        self.list.clear()
        self._matches = []
        if not q:
            self.list.hide()
            return
        ql = q.lower()
        room_only = False
        _rooms = {str(d.get("room") or "").strip().lower() for d in self._devices
                  if str(d.get("room") or "").strip()}
        if ql in _rooms:
            room_only = True
        for d in (self._devices if not room_only else []):
            name = str(d.get("name") or "")
            room = str(d.get("room") or "")
            hit_name = ql in name.lower() or name.lower() in ql
            if not hit_name and (ql in room.lower() or room.lower() in ql):
                room_only = True
            if hit_name:
                if action in (True, False):
                    self._add("device", str(d.get("did")), name,
                              "on" if action else "off",
                              "打开" if action else "关闭")
                else:
                    self._add("device", str(d.get("did")), name, "on", "打开")
                    self._add("device", str(d.get("did")), name, "off", "关闭")
        for sc in self._scenes:
            name = str(sc.get("name") or "")
            if ql in name.lower():
                self._add("scene", str(sc.get("id")), name, "run", "执行")
        if self.list.count() == 0 and room_only:
            from PySide6.QtWidgets import QListWidgetItem as _LW
            from PySide6.QtCore import Qt as _Qt
            it = _LW("房间不能直接开关——说设备名，比如「打开大灯」")
            it.setFlags(_Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
        self.list.setVisible(self.list.count() > 0)
        try:
            import logging
            logging.getLogger("jiami.tools").info(
                "口令台 q=%r action=%r devices=%d matches=%d",
                q, action, len(self._devices), self.list.count())
        except Exception:
            pass
        if self.list.count():
            self.list.setCurrentRow(0)

    def _add(self, kind, key, name, action, verb):
        from PySide6.QtWidgets import QListWidgetItem
        from PySide6.QtCore import Qt as _Qt
        it = QListWidgetItem("%s   ·   %s" % (name, verb))
        it.setData(_Qt.ItemDataRole.UserRole, (kind, key, action))
        self.list.addItem(it)
        self._matches.append((kind, key, action))

    def _remember(self, text):
        try:
            if not text:
                return
            from qfluentwidgets import PushButton
            for b in list(getattr(self, "_recent_buttons", [])):
                if b.text() == text:
                    return
            b = PushButton(text, self)
            b.setStyleSheet("PushButton{font-size:11px;padding:4px 10px;"
                            "border-radius:8px;}")
            b.clicked.connect(lambda _=False, t=text: (self.edit.setText(t),
                                                       self.edit.setFocus()))
            self.recent_row.addWidget(b)
            self._recent_buttons = list(getattr(self, "_recent_buttons", [])) + [b]
            if len(self._recent_buttons) > 3:
                old = self._recent_buttons.pop(0)
                old.hide(); old.deleteLater()
        except Exception:
            pass

    def _accept(self):
        it = self.list.currentItem()
        if it is None and self.list.count():
            it = self.list.item(0)
        if it is None:
            return
        kind, key, action = it.data(256)
        self._remember(self.edit.text().strip())
        self.run.emit(kind, key, action)
        self.edit.clear()




class GuideCard(QFrame):
    """使用指南：默认收起，点开再看，后续新功能不会铺满工具页"""

    def __init__(self, parent=None, on_demo=None):
        super().__init__(parent)
        c = _c()
        self.setObjectName("guideCard")
        self.setStyleSheet(
            f"#guideCard{{background:{c['card']};border:1px solid {c['line']};"
            "border-radius:16px;}")
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 16, 22, 14)
        v.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("使用指南", self)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:15px;font-weight:700;")
        head.addWidget(title)
        sub = QLabel("手势、小部件、演示", self)
        sub.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        head.addWidget(sub)
        head.addStretch(1)
        if on_demo is not None:
            demo = PushButton("看演示", self)
            demo.setFixedHeight(26)
            demo.setStyleSheet(
                f"QPushButton{{background:{c['accent']};color:#FFFFFF;border:none;"
                "border-radius:8px;padding:0 12px;font-size:11px;font-weight:600;}")
            demo.clicked.connect(on_demo)
            head.addWidget(demo)
        self.btn = PushButton("展开", self)
        self.btn.setFixedHeight(26)
        self.btn.setStyleSheet(
            f"QPushButton{{background:transparent;border:1px solid {c['line']};"
            f"border-radius:8px;padding:0 12px;color:{c['sub']};font-size:11px;}}"
            f"QPushButton:hover{{border-color:{'#3A4A66' if isDarkTheme() else '#C9D8FF'};"
            f"color:{'#9CC0FF' if isDarkTheme() else '#1D4ED8'};}}")
        self.btn.clicked.connect(self._toggle)
        head.addWidget(self.btn)
        v.addLayout(head)

        self.body = QWidget(self)
        self.body.setStyleSheet("background:transparent;")
        grid = QGridLayout(self.body)
        grid.setContentsMargins(0, 10, 0, 2)
        grid.setHorizontalSpacing(26)
        grid.setVerticalSpacing(10)
        items = [
            ("单击卡片", "打开设备二级面板；空调、窗帘、多键开关都在这里"),
            ("右键设备卡", "重命名、置顶、隐藏，或设置控制关系与二次确认"),
            ("总览自适应", "温度、湿度、功率按设备实际能力显示"),
            ("房间栏", "左键切换房间；右键房间加入快捷栏；更多里保留空房间"),
            ("拖动卡片", "调整顺序；拖到另一张卡上直接交换位置"),
            ("Ctrl+滚轮", "设备页缩放卡片；画面中央显示百分比，大小会被记住；Ctrl+0 恢复默认"),
            ("口令 / 语音", "输入「打开大灯」；在命令台里直接说话，或先设置命令热键唤出置顶口令台"),
            ("桌面挂件 / 定时", "不开主窗口也能控制；定时任务只在本机执行"),
            ("只读 / 应用锁", "防误触；密码可设退出后或关闭窗口时输入；忘记可重扫码"),
            ("离线诊断", "工具页 > 离线诊断：查看离线设备与排查顺序"),
            ("个性化", "工具页 > 个性化：光标光球开关、大小、亮度和跟随速度"),
            ("小部件固定", "悬浮小部件右键可取消固定/删除；列表空白处右键或挂件管理可清空"),
            ("观测模式", "Ctrl+Shift+O / 托盘「观测模式」：全屏只读；拖拽旋转、滚轮缩放、右键平移、双击复位；点场景/设备/事件行有只读反馈；ESC 或右上角退出（带淡出）"),
            ("空间 / 能源 / 环境", "观测顶栏切换：空间看节点球，能源看功率大图/耗电排行，环境看温湿度大图/传感器列表"),
            ("游戏 / 全屏", "开启「全屏守卫」后，检测到全屏游戏或视频时自动收起挂件、刷新降频、屏蔽提示；退出全屏后恢复。默认关闭"),
            ("免打扰", "个性化 > 声音可设时段；托盘「免打扰 30 分钟」临时静音；只静音成功提示，失败仍显示"),
            ("挂件启动", "挂件默认不自动出现；在挂件管理里勾选「启动软件时自动显示挂件」才会随软件启动；点隐藏后下次启动不再弹出来"),
            ("挂件二级菜单", "点挂件里的设备正文，直接弹开关/亮度/色温/温度；窗帘弹开合滑杆，不再跳主窗；显示状态会被记住"),
            ("挂件自定义", "挂件管理 > 外观：雾蓝/薄荷/紫罗兰/琥珀/玫瑰主题色、柔和轮廓光、紧凑/标准/宽敞三种尺寸；个性化可调透明度 55–100%、锁定位置"),
            ("语音即时识别", "设置命令台热键后唤出口令台直接说话，边识别边把文字填进输入框，说完自动纠正并选中；按 Enter 确认后才执行"),
            ("口令台点击外部关闭", "个性化 > 界面可开关；开启后点其他窗口会 150ms 淡出关闭"),
            ("隐藏与特殊入口", "设备页「已隐藏 N」恢复隐藏设备；工具页有离线诊断、赞助支持、关于；应用锁与只读模式在工具页"),
            ("功能演示", "工具页 > 使用指南 > 看演示：真实界面、观测、游戏模式、免打扰、隐藏入口"),
        ]
        for i, (act, txt) in enumerate(items):
            cell = QWidget(self.body)
            cell.setStyleSheet("background:transparent;")
            h = QHBoxLayout(cell)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(9)
            num = QLabel(str(i + 1), cell)
            num.setFixedSize(20, 20)
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setStyleSheet(
                f"background:{'#1E3350' if isDarkTheme() else '#EEF4FF'};"
                f"color:{'#7CB2FF' if isDarkTheme() else '#1D4ED8'};"
                "border-radius:10px;font-size:10px;font-weight:600;")
            h.addWidget(num, 0, Qt.AlignmentFlag.AlignTop)
            box = QVBoxLayout()
            box.setSpacing(1)
            a = QLabel(act, cell)
            a.setStyleSheet(
                f"background:transparent;color:{c['text']};font-size:11.5px;font-weight:600;")
            t = QLabel(txt, cell)
            t.setStyleSheet(
                f"background:transparent;color:{c['sub']};font-size:10.5px;")
            t.setWordWrap(True)
            box.addWidget(a)
            box.addWidget(t)
            h.addLayout(box, 1)
            grid.addWidget(cell, i // 2, i % 2)
        v.addWidget(self.body)
        self.body.setMaximumHeight(0)
        self.body.setVisible(False)
        self._open = False

    def _toggle(self):
        from PySide6.QtCore import QPropertyAnimation, QEasingCurve
        target = 0 if self._open else self.body.sizeHint().height() + 6
        if not self._open:
            self.body.setVisible(True)
        anim = QPropertyAnimation(self.body, b"maximumHeight", self)
        anim.setDuration(180)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(self.body.maximumHeight())
        anim.setEndValue(target)
        if self._open:
            anim.finished.connect(lambda: self.body.setVisible(False))
        anim.start()
        self.body._anim = anim
        self._open = not self._open
        self.btn.setText("收起" if self._open else "展开")


class ShortcutCard(QFrame):
    """快捷键总开关 + 快捷键表；放在工具页，冲突时可一键关闭。"""
    toggled = Signal(bool)

    SHORTCUTS = [
        ("未设置", "口令台热键（默认关闭，自行设置）"),
        ("Alt+1…6", "总览 / 设备 / 房间 / 智能 / 类型 / 工具"),
        ("Ctrl+滚轮", "设备页卡片缩放，居中显示百分比"),
        ("Ctrl+R / F5", "刷新设备和场景"),
        ("Ctrl+,", "打开个性化"),
        ("Ctrl+0", "重置窗口大小并居中，同时恢复设备卡片默认缩放"),
        ("Ctrl+Shift+H", "隐藏到托盘"),
        ("Ctrl+Shift+L", "锁定应用"),
        ("Ctrl+Q", "退出嘉米智控"),
        ("Ctrl+F", "管理挂件：聚焦搜索"),
        ("Ctrl+S", "管理挂件：保存"),
        ("Esc", "管理挂件 / 属性窗：取消"),
    ]

    def __init__(self, parent=None, enabled=True):
        super().__init__(parent)
        c = _c()
        self.setObjectName("shortcutCard")
        self.setStyleSheet(
            f"#shortcutCard{{background:{c['card']};border:1px solid {c['line']};"
            "border-radius:16px;}")
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 15, 20, 15)
        v.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(12)
        badge = QLabel("⌨", self)
        badge.setFixedSize(38, 38)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background:{'#1E3350' if isDarkTheme() else '#EEF4FF'};"
            f"color:{'#7CB2FF' if isDarkTheme() else '#1D4ED8'};"
            "border-radius:11px;font-size:18px;")
        head.addWidget(badge)
        col = QVBoxLayout(); col.setSpacing(2)
        title = QLabel("快捷键", self)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:13.5px;font-weight:600;")
        sub = QLabel("全局快捷键总开关；遇到键位冲突可关闭，界面按钮仍可用。", self)
        sub.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:10.5px;")
        sub.setWordWrap(True)
        col.addWidget(title); col.addWidget(sub)
        head.addLayout(col, 1)
        self.switch = SwitchButton(self)
        self.switch.setOnText("已开启")
        self.switch.setOffText("已关闭")
        self.switch.checkedChanged.connect(self.toggled.emit)
        head.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self._toggle_btn = PushButton("展开", self)
        self._toggle_btn.setFixedHeight(26)
        self._toggle_btn.setStyleSheet(
            f"QPushButton{{background:transparent;border:1px solid {c['line']};"
            f"border-radius:8px;padding:0 12px;color:{c['sub']};font-size:11px;}}"
            f"QPushButton:hover{{border-color:{'#3A4A66' if isDarkTheme() else '#C9D8FF'};"
            f"color:{'#9CC0FF' if isDarkTheme() else '#1D4ED8'};}}")
        self._toggle_btn.clicked.connect(self._toggle_table)
        head.addWidget(self._toggle_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addLayout(head)

        self._body = QWidget(self)
        self._body.setStyleSheet("background:transparent;")
        self._key_labels = []
        grid = QGridLayout(self._body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        for i, (key, desc) in enumerate(self.SHORTCUTS):
            row = QWidget(self)
            row.setStyleSheet("background:transparent;")
            h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8)
            k = QLabel(key, row)
            k.setStyleSheet(
                f"background:{'#1E2A3A' if isDarkTheme() else '#FFFFFF'};"
                f"color:{'#AFCBFF' if isDarkTheme() else '#1D4ED8'};"
                f"border:1px solid {'#33445A' if isDarkTheme() else '#D6E2FA'};"
                "border-radius:5px;padding:2px 6px;font-size:10px;font-weight:600;")
            k.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._key_labels.append(k)
            d = QLabel(desc, row)
            d.setStyleSheet(
                f"background:transparent;color:{c['sub']};font-size:10.5px;")
            h.addWidget(k, 0); h.addWidget(d, 1)
            grid.addWidget(row, i // 2, i % 2)
        v.addWidget(self._body)
        self._body.setMaximumHeight(0)
        self._body.setVisible(False)
        self._open = False
        self._toggle_btn.setText("展开")
        self.set_enabled(bool(enabled))

    def set_command_hotkey(self, combo):
        try:
            self._key_labels[0].setText(str(combo or "未设置").upper())
        except Exception:
            pass

    def _toggle_table(self):
        from PySide6.QtCore import QPropertyAnimation, QEasingCurve
        if not self._open:
            self._body.setVisible(True)
            target = self._body.sizeHint().height()
        else:
            target = 0
        anim = QPropertyAnimation(self._body, b"maximumHeight", self)
        anim.setDuration(180)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(self._body.maximumHeight())
        anim.setEndValue(target)
        if self._open:
            anim.finished.connect(lambda: self._body.setVisible(False))
        anim.start()
        self._body._anim = anim
        self._open = not self._open
        self._toggle_btn.setText("收起" if self._open else "展开")

    def set_enabled(self, on):
        self.switch.blockSignals(True)
        self.switch.setChecked(bool(on))
        self.switch.blockSignals(False)


class ToolsPage(QWidget):
    widgetShow = Signal()
    widgetHide = Signal()
    widgetManage = Signal()
    deviceWidgetRequested = Signal()
    deviceCardRequested = Signal()
    dashboardStyleChanged = Signal(str)
    schedulesOpen = Signal()
    readonlyToggled = Signal(bool)
    lockToggled = Signal(bool)
    autoStartToggled = Signal(bool)
    gameHideToggled = Signal(bool)
    shortcutsToggled = Signal(bool)
    lockModeChanged = Signal(str)
    diagnoseRequested = Signal()
    recordsRequested = Signal()
    dataFolderRequested = Signal()
    logFileRequested = Signal()
    backupRequested = Signal()
    sponsorRequested = Signal()
    aboutRequested = Signal()
    personalizeRequested = Signal()
    demoRequested = Signal()
    passwordChange = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pageTools")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 18, 28, 0)
        root.setSpacing(10)

        _tc = _c()
        self.head = QLabel("工具", self)
        head = self.head
        head.setStyleSheet(
            f"background:transparent;color:{_tc['text']};"
            "font-size:26px;font-weight:700;")
        root.addWidget(head)
        self.sub = QLabel("桌面挂件 · 定时任务 · 口令台 · 开机自启 · 应用锁", self)
        self.sub.setStyleSheet(
            f"background:transparent;color:{_tc['sub']};font-size:11.5px;")
        root.addWidget(self.sub)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        scroll.viewport().setStyleSheet("background:transparent;")
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 8, 8, 28)
        col.setSpacing(12)

        # 使用指南
        col.addWidget(GuideCard(body, self.demoRequested.emit))

        # 挂件
        self.widget_card = ToolCard(
            FluentIcon.APPLICATION, "桌面挂件",
            "不打开主窗口也能开关设备、执行场景；可加设备控制小条、单设备悬浮卡或装饰小部件。显示/隐藏会被记住，收起后下次启动不会再自己弹出来。",
            body)
        self._widget_status = self.widget_card.add_status("未显示")
        self._widget_show_btn = self.widget_card.add_button(
            "显示挂件", self.widgetShow.emit, primary=True)
        self._widget_show_btn.setToolTip("立即显示桌面挂件，并记住下次启动继续显示")
        self.widget_card.add_button("挂件与设备…", self.widgetManage.emit)
        self._widget_hide_btn = self.widget_card.add_button(
            "隐藏", self.widgetHide.emit)
        self._widget_hide_btn.setToolTip("收起桌面挂件，下次启动也不会自动显示")
        col.addWidget(self.widget_card)

        # 全屏守卫
        self.fullscreen_card = ToolCard(
            FluentIcon.APPLICATION, "全屏守卫",
            "检测到游戏/全屏时，自动隐藏挂件、桌面浮窗和观测模式；退出全屏后恢复。默认关闭。",
            body)
        self.game_hide_switch = SwitchButton(self.fullscreen_card)
        self.game_hide_switch.setOnText("全屏隐藏")
        self.game_hide_switch.setOffText("全屏隐藏")
        self.game_hide_switch.setChecked(False)
        self.game_hide_switch.setToolTip("关闭后，全屏/游戏时不再隐藏任何嘉米智控窗口")
        self.game_hide_switch.checkedChanged.connect(self.gameHideToggled.emit)
        self.fullscreen_card.actions.addWidget(self.game_hide_switch)
        col.addWidget(self.fullscreen_card)

        # 定时任务
        self.sched_card = ToolCard(
            FluentIcon.HISTORY, "定时任务",
            "到点自动开/关设备或执行场景。支持每天、工作日、仅一次，只在本机执行。",
            body)
        self._sched_status = self.sched_card.add_status("0 条规则")
        self.sched_card.add_button("管理定时任务…", self.schedulesOpen.emit, primary=True)
        col.addWidget(self.sched_card)

        self.cmd = CommandCard(body)
        col.addWidget(self.cmd)

        # 离线诊断
        self.diag_card = ToolCard(
            FluentIcon.INFO, "离线诊断",
            "查看离线设备与排查顺序。",
            body)
        self._diag_status = self.diag_card.add_status("")
        self.diag_card.add_button("查看离线设备", self.diagnoseRequested.emit,
                                  primary=True)
        col.addWidget(self.diag_card)

        # 操作记录
        self.records_card = ToolCard(
            FluentIcon.HISTORY, "操作记录",
            "设备、场景、同步和异常的本机时间线；同一秒的联动操作会合并成一行。",
            body)
        self.records_card.add_button("打开记录…", self.recordsRequested.emit,
                                     primary=True)
        col.addWidget(self.records_card)

        # 数据与日志
        self.data_card = ToolCard(
            FluentIcon.FOLDER, "数据与日志",
            "配置、记录、日志都在本机；备份含设备名与密码派生值，只复制文件，勿外发。",
            body)
        self.data_card.add_button("数据目录", self.dataFolderRequested.emit)
        self.data_card.add_button("打开日志", self.logFileRequested.emit)
        self.data_card.add_button("备份配置…", self.backupRequested.emit,
                                  primary=True)
        col.addWidget(self.data_card)

        # 个性化
        self.personal_card = ToolCard(
            FluentIcon.SETTING, "个性化",
            "光标光球开关、大小、亮度和跟随速度，调整后立即生效。",
            body)
        self._personal_status = self.personal_card.add_status("")
        self.personal_card.add_button("调整外观…",
                                      self.personalizeRequested.emit,
                                      primary=True)
        col.addWidget(self.personal_card)


        # 运行状态
        self.run_card = ToolCard(
            FluentIcon.INFO, "运行状态",
            "只读保护开启后只允许查看，任何开关/滑块都不会下发。",
            body)
        self._run_status = self.run_card.add_status("")
        self.readonly_switch = SwitchButton(self.run_card)
        self.readonly_switch.setOnText("只读保护")
        self.readonly_switch.setOffText("只读保护")
        self.readonly_switch.checkedChanged.connect(self.readonlyToggled.emit)
        self.run_card.actions.addWidget(self.readonly_switch)
        col.addWidget(self.run_card)


        # 开机自启
        self.auto_card = ToolCard(
            FluentIcon.APPLICATION, "开机自启",
            "登录 Windows 后自动打开嘉米智控；默认关闭，不写系统服务。",
            body)
        self._auto_status = self.auto_card.add_status("未开启")
        self.auto_switch = SwitchButton(self.auto_card)
        self.auto_switch.setOnText("已开启")
        self.auto_switch.setOffText("已关闭")
        self.auto_switch.setToolTip("登录 Windows 后自动打开嘉米智控；默认关闭，不写系统服务")
        self.auto_switch.checkedChanged.connect(self.autoStartToggled.emit)
        self.auto_card.actions.addWidget(self.auto_switch)
        col.addWidget(self.auto_card)

        # 快捷键总开关 + 快捷键表
        self.shortcut_card = ShortcutCard(body, True)
        self.shortcut_card.toggled.connect(self.shortcutsToggled.emit)
        col.addWidget(self.shortcut_card)

        # 应用锁
        self.lock_card = ToolCard(
            FluentIcon.CERTIFICATE, "应用锁",
            "打开嘉米智控需要密码；密码只保存派生值；忘记可重扫码重置。",
            body)
        self._lock_status = self.lock_card.add_status("未开启")
        self.lock_switch = SwitchButton(self.lock_card)
        self.lock_switch.setOnText("应用锁")
        self.lock_switch.setOffText("应用锁")
        self.lock_switch.checkedChanged.connect(self.lockToggled.emit)
        self.lock_card.actions.addWidget(self.lock_switch)
        self.lock_mode = ComboBox(self.lock_card)
        self.lock_mode.addItem("退出应用后输入", userData="launch")
        self.lock_mode.addItem("每次关闭窗口输入", userData="close")
        self.lock_mode.setMinimumWidth(150)
        self.lock_mode.currentIndexChanged.connect(
            lambda _i: self.lockModeChanged.emit(
                "close" if self.lock_mode.currentIndex() == 1 else "launch"))
        self.lock_mode.setEnabled(False)
        self.lock_card.actions.addWidget(self.lock_mode)
        self.lock_card.add_button("修改密码…", self.passwordChange.emit)
        col.addWidget(self.lock_card)

        # 关于与安全：这个入口以前根本没有按钮，点击左下角品牌名也没反应，
        # 导致整个 AboutDialog 实际不可达；版本号还写死成 v1.0。现在两处都能进。
        try:
            from about_dialog import APP_VERSION as _APP_VER
        except Exception:
            _APP_VER = ""
        about_desc = ("嘉米智控 · 米家设备桌面控制端（第三方非官方开源工具，GPL-3.0）。"
                      "版本信息、安全边界、数据处理与许可声明在「版本与安全说明」中。")
        self.about_card = ToolCard(FluentIcon.HEART, "关于与安全", about_desc, body)
        self._about_ver_label = self.about_card.add_status(
            ("v%s · 第三方非官方" % _APP_VER) if _APP_VER else "第三方非官方")
        self.about_card.add_button("版本与安全说明…", self.aboutRequested.emit,
                                   primary=True)
        self.about_card.add_button("赞助支持", self.sponsorRequested.emit)
        col.addWidget(self.about_card)

        col.addStretch(1)
        scroll.setWidget(body)
        self._edge_blur = None
        root.addWidget(scroll, 1)
        self._scroll = scroll
        self._body = body

        self.refresh_theme()

    def showEvent(self, e):
        super().showEvent(e)
        # 之前用 QGraphicsOpacityEffect 做 220ms 入场，首帧整页是 0 透明度；
        # 在窗口刚显示/离屏渲染时会看到一张空白页。工具页以稳定为先，不再整页淡入。
        self._intro_done = True
        self._body.setGraphicsEffect(None)

    def _float_menu(self):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{background:#FFFFFF;border:1px solid #E7EAF0;border-radius:10px;"
            "padding:6px;color:#111827;}QMenu::item{padding:7px 18px;border-radius:6px;}"
            "QMenu::item:selected{background:#E8EFFF;color:#1D4ED8;}"
            if not isDarkTheme() else
            "QMenu{background:#24282F;border:1px solid #34373C;border-radius:10px;"
            "padding:6px;color:#E5E7EB;}QMenu::item{padding:7px 18px;border-radius:6px;}"
            "QMenu::item:selected{background:#2F3A50;color:#9CC0FF;}")
        items = (("设备概览", "status"), ("电子时钟", "digital"),
                 ("番茄钟", "pomodoro"), ("计数器", "counter"),
                 ("便签", "note"), ("语录 / 轮播", "quote"))
        for label, kind in items:
            menu.addAction("添加" + label, lambda _=False, k=kind: self._add_float(k))
        menu.exec(self.widget_card.mapToGlobal(self.widget_card.rect().bottomLeft()))

    def _add_float(self, kind):
        try:
            page = getattr(self.window(), "page_devices", None)
            if page is None:
                return
            page._add_float(kind, QPoint(80, 90))
            self.window().switchTo(page)
        except Exception:
            pass

    def refresh_theme(self):
        c = _c()
        _bg = "#0B1119" if isDarkTheme() else "#F7F9FC"
        self.setStyleSheet(
            f"#pageTools{{background:{_bg};}}"
            f"#pageTools QScrollArea{{background:transparent;border:none;}}")
        try:
            self.head.setStyleSheet(
                f"background:transparent;color:{c['text']};"
                "font-size:26px;font-weight:700;")
        except Exception:
            pass
        self.sub.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:12.5px;")
        for lab in self.findChildren(QLabel):
            if lab is self.sub:
                continue
        try:
            self.cmd.refresh_theme()
        except Exception:
            pass

    def set_personalization(self, opts):
        try:
            o = dict(opts or {})
            if bool(o.get("glow", True)):
                self._personal_status.setText(
                    "光球：开 · %dpx" % int(o.get("glow_size") or 180))
            else:
                self._personal_status.setText("光球：关")
            self.game_hide_switch.blockSignals(True)
            self.game_hide_switch.setChecked(bool(o.get("game_hide", False)))
            self.game_hide_switch.blockSignals(False)
        except Exception:
            pass

    def set_command_hotkey(self, combo):
        try:
            self.shortcut_card.set_command_hotkey(combo)
        except Exception:
            pass

    def set_status(self, widget_visible=False, schedules=0, readonly=False,
                   devices=0, online=0, next_text="", lock_enabled=False,
                   lock_mode="launch", offline=0, auto_start=False,
                   shortcuts_enabled=True, widget_auto=False):
        c = _c()
        _sig = (bool(widget_visible), int(schedules), bool(readonly),
                int(devices), int(online), str(next_text), bool(lock_enabled),
                str(lock_mode), int(offline), bool(auto_start),
                bool(shortcuts_enabled), bool(widget_auto), c.get("bg"),
                c.get("good"), c.get("muted"))
        if getattr(self, "_status_sig", None) == _sig:
            return
        self._status_sig = _sig
        try:
            self._widget_show_btn.setEnabled(not widget_visible)
            self._widget_hide_btn.setEnabled(bool(widget_visible))
            if widget_visible:
                self._widget_hide_btn.setStyleSheet(
                    "QPushButton{background:transparent;border:1px solid #E8590C;"
                    "color:#E8590C;border-radius:8px;padding:6px 14px;font-size:12px;}"
                    "QPushButton:hover{background:rgba(232,89,12,24);}")
            else:
                self._widget_hide_btn.setStyleSheet("")
            dot = QColor(c["good"] if widget_visible else c["muted"]).name()
            _ws = ("已显示" if widget_visible else
                   ("已收起 · 下次启动自动显示" if widget_auto
                    else "已收起 · 不会自动弹出"))
            self._widget_status.setText(
                f"<span style='color:{dot}'>{STATUS_DOT}</span> " + _ws)
            self._widget_status.setTextFormat(Qt.TextFormat.RichText)
        except Exception:
            pass
        try:
            txt = "%d 条规则" % int(schedules)
            if next_text:
                txt += " · 下一条 " + next_text
            self._sched_status.setText(txt)
        except Exception:
            pass
        try:
            ro = "开启（只读，不会下发控制）" if readonly else "关闭"
            self._run_status.setText("设备 %d 台 · 在线 %d" % (devices, online))
            self.readonly_switch.blockSignals(True)
            self.readonly_switch.setChecked(bool(readonly))
            self.readonly_switch.blockSignals(False)
        except Exception:
            pass
        try:
            self._diag_status.setText("%d 台离线" % int(offline or 0))
            self._auto_status.setText("已开启" if auto_start else "未开启")
            self.auto_switch.blockSignals(True)
            self.auto_switch.setChecked(bool(auto_start))
            self.auto_switch.blockSignals(False)
            self.shortcut_card.set_enabled(bool(shortcuts_enabled))
            self._lock_status.setText("已开启" if lock_enabled else "未开启")
            self.lock_switch.blockSignals(True)
            self.lock_switch.setChecked(bool(lock_enabled))
            self.lock_switch.blockSignals(False)
            idx = 1 if str(lock_mode) == "close" else 0
            self.lock_mode.blockSignals(True)
            self.lock_mode.setCurrentIndex(idx)
            self.lock_mode.blockSignals(False)
            self.lock_mode.setEnabled(bool(lock_enabled))
        except Exception:
            pass
