# -*- coding: utf-8 -*-
"""个性化：左侧光球，右侧界面与提示；保存后需重启生效。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QFrame, QGraphicsDropShadowEffect,
                               QHBoxLayout, QLabel, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget)
from PySide6.QtGui import QColor
from qfluentwidgets import (ComboBox, PushButton, Slider, SwitchButton,
                            isDarkTheme)


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#1B1E24" if dark else "#FFFFFF",
        "line": "#30353F" if dark else "#E9EDF3",
        "text": "#F2F5FA" if dark else "#0B0F17",
        "sub": "#B4BCC8" if dark else "#5F6B7A",
        "muted": "#8D97A6" if dark else "#8A93A3",
        "field": "#22262E" if dark else "#F7F9FC",
        "accent": "#7BA7FF" if dark else "#2F6BFF",
    }


class PersonalizeDialog(QDialog):
    changed = Signal(dict)
    DEFAULTS = {
        "glow": True, "glow_size": 180, "glow_alpha": 100,
        "glow_interval": 24, "glow_color": "blue", "glow_soft": 100,
        "glow_breath": False, "glow_breath_speed": 2.0,
        "glow_breath_depth": 22, "voice_chime": False, "motion": True,
        "dots": False,
        "ambient": False, "ambient_color": "blue", "ambient_alpha": 0,
        "start_page": "dashboard", "dashboard_style": "classic",
        "auto_sync": True, "sync_interval": 10,
    "flow": True, "game_hide": False, "widget_opacity": 100,
        "edge_snap": True, "edge_idle_sec": 5, "detail_anim": True,
        "dnd_enabled": False, "dnd_from": 22, "dnd_to": 7,
        "widget_lock": False, "cmd_click_close": True,
    }
    COLORS = (("blue", "雾蓝"), ("mint", "薄荷"), ("violet", "紫罗兰"),
              ("amber", "琥珀"), ("rose", "玫瑰"))
    SPEEDS = (16, 24, 40)
    EDGE_IDLE = (3, 5, 8, 10)

    def __init__(self, opts=None, parent=None):
        super().__init__(parent)
        self._ready = False
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.resize(760, 620)
        c = _c()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        card = QFrame(self)
        card.setObjectName("personalCard")
        card.setStyleSheet(
            f"#personalCard{{background:{c['bg']};border:1px solid {c['line']};"
            "border-radius:20px;}")
        try:
            sh = QGraphicsDropShadowEffect(card)
            sh.setBlurRadius(56); sh.setOffset(0, 18)
            sh.setColor(QColor(0, 0, 0, 120))
            card.setGraphicsEffect(sh)
        except Exception:
            pass
        root.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(26, 20, 26, 16)
        lay.setSpacing(10)

        head = QHBoxLayout()
        left = QVBoxLayout(); left.setSpacing(2)
        title = QLabel("个性化", card)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:22px;font-weight:700;")
        sub = QLabel("调整鼠标光球、背景氛围和总览布局；部分效果保存后立即生效", card)
        sub.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:12.5px;")
        left.addWidget(title); left.addWidget(sub)
        _srow = QHBoxLayout(); _srow.setSpacing(8)
        _slab = QLabel("总览布局", card)
        _slab.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:11px;")
        self.dash_style = ComboBox(card)
        self.dash_style.addItem("新样式：三卡 + 设备墙 + 24H")
        self.dash_style.addItem("经典样式：温度大卡 + 统计行")
        self.dash_style.setFixedWidth(235)
        _srow.addWidget(_slab); _srow.addWidget(self.dash_style); _srow.addStretch(1)
        left.addLayout(_srow)
        head.addLayout(left, 1)
        close = PushButton("×", card)
        close.setFixedSize(30, 30)
        close.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:16px;"
            f"color:{c['sub']};}}"
            "QPushButton:hover{background:rgba(128,128,128,40);border-radius:8px;}")
        close.clicked.connect(self.reject)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(12)
        nav = QVBoxLayout()
        nav.setSpacing(6)
        nav.setContentsMargins(0, 4, 0, 0)
        body.addLayout(nav)
        lc = QFrame(card)
        lc.setObjectName("pGroup")
        lc.setStyleSheet(
            f"#pGroup{{background:{c['field']};border:1px solid {c['line']};"
            "border-radius:14px;}")
        ll = QVBoxLayout(lc); ll.setContentsMargins(14, 12, 14, 12); ll.setSpacing(5)
        lt = QLabel("光球", lc)
        lt.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:13px;font-weight:600;")
        ls = QLabel("鼠标周围的光晕", lc)
        ls.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12.5px;")
        ll.addWidget(lt); ll.addWidget(ls)

        def row(parent, label, widget, hint=None, value=None):
            top = QHBoxLayout()
            l = QLabel(label, card)
            l.setStyleSheet(f"background:transparent;color:{c['text']};font-size:12px;")
            top.addWidget(l)
            if hint:
                top.addSpacing(6)
                h = QLabel(hint, card)
                h.setStyleSheet(
                    f"background:transparent;color:{c['muted']};font-size:12px;")
                top.addWidget(h)
            top.addStretch(1)
            if value is not None:
                top.addWidget(value)
            parent.addLayout(top)
            parent.addWidget(widget)
            return value

        # ---- 光球 ----
        self.glow = SwitchButton(lc)
        self.glow.setOnText("开启光球"); self.glow.setOffText("光球")
        row(ll, "光标光球", self.glow)

        self.color = ComboBox(lc)
        for _k, _n in self.COLORS:
            self.color.addItem(_n)
        row(ll, "颜色", self.color)

        self.size = Slider(Qt.Orientation.Horizontal, lc)
        self.size.setRange(90, 280)
        self.size_lbl = QLabel("", lc)
        self.size_lbl.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12px;")
        row(ll, "大小", self.size, "90–280", self.size_lbl)

        self.alpha = Slider(Qt.Orientation.Horizontal, lc)
        self.alpha.setRange(10, 100)
        self.alpha_lbl = QLabel("", lc)
        self.alpha_lbl.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12px;")
        row(ll, "亮度", self.alpha, "10–100", self.alpha_lbl)

        self.soft = Slider(Qt.Orientation.Horizontal, lc)
        self.soft.setRange(20, 100)
        self.soft_lbl = QLabel("", lc)
        self.soft_lbl.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12px;")
        row(ll, "边缘柔和", self.soft, "20–100", self.soft_lbl)

        self.breath = SwitchButton(lc)
        self.breath.setOnText("呼吸"); self.breath.setOffText("呼吸")
        row(ll, "光球呼吸", self.breath, "明暗变化")

        self.bspeed = Slider(Qt.Orientation.Horizontal, lc)
        self.bspeed.setRange(5, 40)
        self.bspeed_lbl = QLabel("", lc)
        self.bspeed_lbl.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12px;")
        row(ll, "呼吸速度", self.bspeed, "0.5–4.0×", self.bspeed_lbl)

        self.bdepth = Slider(Qt.Orientation.Horizontal, lc)
        self.bdepth.setRange(0, 50)
        self.bdepth_lbl = QLabel("", lc)
        self.bdepth_lbl.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12px;")
        row(ll, "呼吸幅度", self.bdepth, "0–50%", self.bdepth_lbl)

        # ---- 界面与提示 ----
        rc = QFrame(card)
        rc.setObjectName("pGroup2")
        rc.setStyleSheet(
            f"#pGroup2{{background:{c['field']};border:1px solid {c['line']};"
            "border-radius:14px;}")
        rl = QVBoxLayout(rc); rl.setContentsMargins(14, 12, 14, 12); rl.setSpacing(5)
        rt = QLabel("界面与提示", rc)
        rt.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:13px;font-weight:600;")
        rs = QLabel("背景氛围、刷新和声音", rc)
        rs.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12.5px;")
        rl.addWidget(rt); rl.addWidget(rs)

        self.speed = ComboBox(rc)
        for s in ("流畅", "均衡", "省电"):
            self.speed.addItem(s)
        row(rl, "跟随刷新", self.speed, "越高越跟手")

        self.ambient = SwitchButton(rc)
        self.ambient.setOnText("氛围"); self.ambient.setOffText("氛围")
        row(rl, "背景氛围", self.ambient, "极淡的页面光晕")
        self.dots = SwitchButton(rc)
        self.dots.setOnText("点阵"); self.dots.setOffText("点阵")
        row(rl, "背景点阵", self.dots, "默认关闭；开启后所有页面统一显示")

        self.acolor = ComboBox(rc)
        for _k, _n in self.COLORS:
            self.acolor.addItem(_n)
        row(rl, "氛围颜色", self.acolor)

        self.aalpha = Slider(Qt.Orientation.Horizontal, rc)
        self.aalpha.setRange(0, 100)
        self.aalpha_lbl = QLabel("", rc)
        self.aalpha_lbl.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12px;")
        row(rl, "氛围强度", self.aalpha, "0–100", self.aalpha_lbl)
        self.motion = SwitchButton(rc)
        self.motion.setOnText("数值动画"); self.motion.setOffText("数值动画")
        row(rl, "界面数值动画", self.motion, "关闭后数字直出")
        self.flow = SwitchButton(rc)
        self.flow.setOnText("流动光效"); self.flow.setOffText("流动光效")
        row(rl, "流动光效", self.flow, "页面上的缓慢流光")

        self.game_hide = SwitchButton(rc)
        self.game_hide.setOnText("游戏隐藏"); self.game_hide.setOffText("游戏隐藏")
        row(rl, "全屏守卫（隐藏挂件/浮窗/观测）", self.game_hide,
            "检测到全屏应用时自动收起挂件、浮窗和观测，退出后恢复；默认关闭")

        self.cmd_click_close = SwitchButton(rc)
        self.cmd_click_close.setOnText("点击外部关闭")
        self.cmd_click_close.setOffText("点击外部关闭")
        row(rl, "点击外部关闭口令台", self.cmd_click_close,
            "开启后点其他窗口会淡出关闭；关闭后需按 Esc 或执行完")

        self.wopacity = Slider(Qt.Orientation.Horizontal, rc)
        self.wopacity.setRange(55, 100)
        self.wopacity_lbl = QLabel("", rc)
        self.wopacity_lbl.setStyleSheet(
            f"background:transparent;color:{c['muted']};font-size:12px;")
        row(rl, "桌面挂件透明度", self.wopacity, "55–100", self.wopacity_lbl)
        self.wlock = SwitchButton(rc)
        self.wlock.setOnText("锁定"); self.wlock.setOffText("锁定")
        row(rl, "锁定挂件位置", self.wlock, "防止误拖动，仍可点击设备")

        self.edge_snap = SwitchButton(rc)
        self.edge_snap.setOnText("贴边吸附"); self.edge_snap.setOffText("贴边吸附")
        row(rl, "挂件贴边自动收成条", self.edge_snap,
            "小球靠近屏幕边缘时自动吸附成胶囊条；关闭后保持普通小球")
        self.edge_idle = ComboBox(rc)
        for _n in ("3 秒", "5 秒", "8 秒", "10 秒"):
            self.edge_idle.addItem(_n)
        row(rl, "自动成条等待", self.edge_idle,
            "小球出现后多久没点击自动收成条")
        self.detail_anim = SwitchButton(rc)
        self.detail_anim.setOnText("菜单动画"); self.detail_anim.setOffText("菜单动画")
        row(rl, "设备二级菜单淡入上滑", self.detail_anim,
            "打开设备属性小窗时淡入并轻微上滑；关闭后直接显示")

        self.start_page = ComboBox(rc)
        for _v, _n in (("dashboard", "总览"), ("devices", "设备"), ("smart", "智能")):
            self.start_page.addItem(_n)
        row(rl, "启动页", self.start_page, "打开软件先看哪一页")

        self.auto_sync = SwitchButton(rc)
        self.auto_sync.setOnText("自动同步"); self.auto_sync.setOffText("自动同步")
        row(rl, "自动同步", self.auto_sync, "定时刷新云端设备")

        self.sync_interval = ComboBox(rc)
        for _n in ("10 秒", "30 秒", "60 秒"):
            self.sync_interval.addItem(_n)
        row(rl, "同步间隔", self.sync_interval, "自动同步时多久一次")

        # 声音页
        sc = QFrame(card)
        sc.setObjectName("pGroup3")
        sc.setStyleSheet(
            f"#pGroup3{{background:{c['field']};border:1px solid {c['line']};"
            "border-radius:14px;}")
        sl = QVBoxLayout(sc); sl.setContentsMargins(18, 16, 18, 16); sl.setSpacing(8)
        st = QLabel("声音", sc)
        st.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:14px;font-weight:600;")
        ss = QLabel("口令台的提示音；只影响声音，不改设备", sc)
        ss.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:12px;")
        sl.addWidget(st); sl.addWidget(ss)
        self.chime = SwitchButton(sc)
        self.chime.setOnText("提示音"); self.chime.setOffText("提示音")
        row(sl, "口令台提示音", self.chime, "打开口令台时响一声")
        preview = PushButton("试听提示音", sc)
        preview.setFixedHeight(32)
        preview.setStyleSheet(
            "QPushButton{background:transparent;border:1px solid %s;"
            "border-radius:8px;padding:0 12px;font-size:12px;color:%s;}"
            % (c["line"], c["sub"]))
        preview.clicked.connect(self._preview_chime)
        sl.addWidget(preview)

        self.dnd = SwitchButton(sc)
        self.dnd.setOnText("免打扰"); self.dnd.setOffText("免打扰")
        row(sl, "免打扰时段", self.dnd, "开启后这段时间不弹出提示")
        self.dnd_from = ComboBox(sc)
        self.dnd_to = ComboBox(sc)
        for _h in range(24):
            self.dnd_from.addItem("%02d:00" % _h)
            self.dnd_to.addItem("%02d:00" % _h)
        row(sl, "开始", self.dnd_from)
        row(sl, "结束", self.dnd_to)
        sl.addStretch(1)

        stack = QStackedWidget(card)
        stack.addWidget(lc); stack.addWidget(rc); stack.addWidget(sc)
        self._stack = stack
        self._nav_btns = []
        for idx, txt in enumerate(("光球", "界面", "声音")):
            b = PushButton(txt, card)
            b.setFixedHeight(38)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=idx: self._show_page(i))
            nav.addWidget(b)
            self._nav_btns.append(b)
        nav.addStretch(1)
        # 小屏/高缩放下内容会超过屏幕，右侧页面放进滚动区，底部按钮始终可见
        scroll = QScrollArea(card)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        scroll.viewport().setStyleSheet("background:transparent;")
        scroll.setWidget(stack)
        body.addWidget(scroll, 1)
        lay.addLayout(body, 1)
        self._show_page(0)

        foot = QHBoxLayout()
        reset = PushButton("恢复默认", card)
        reset.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:12px;"
            f"color:{c['sub']};}}"
            f"QPushButton:hover{{color:{c['accent']};}}")
        reset.clicked.connect(self._reset)
        foot.addWidget(reset)
        foot.addStretch(1)
        done = PushButton("完成", card)
        done.setFixedHeight(34)
        done.setStyleSheet(
            f"QPushButton{{background:{c['accent']};color:#FFFFFF;border:none;"
            "border-radius:9px;padding:0 20px;font-size:13px;font-weight:600;}")
        done.clicked.connect(self.accept)
        foot.addWidget(done)
        lay.addLayout(foot)

        for w in (self.glow, self.breath, self.ambient, self.dots, self.chime, self.motion,
                  self.auto_sync, self.flow, self.game_hide, self.dnd,
                  self.wlock, self.cmd_click_close, self.edge_snap,
                  self.detail_anim):
            w.checkedChanged.connect(self._changed)
        for w in (self.size, self.alpha, self.soft, self.bspeed, self.bdepth,
                  self.aalpha, self.wopacity):
            w.valueChanged.connect(self._changed)
        for w in (self.color, self.acolor, self.speed, self.start_page,
                  self.sync_interval, self.dnd_from, self.dnd_to,
                  self.edge_idle):
            w.currentIndexChanged.connect(self._changed)
        self._apply(opts or self.DEFAULTS)
        self._ready = True

    def _preview_chime(self):
        try:
            import os, winsound
            p = os.path.join(os.path.dirname(__file__), "assets", "voice_start.wav")
            winsound.PlaySound(p, winsound.SND_FILENAME | winsound.SND_ASYNC
                               | winsound.SND_NODEFAULT)
        except Exception:
            pass

    def _show_page(self, idx):
        try:
            self._stack.setCurrentIndex(idx)
            c = _c()
            for i, b in enumerate(self._nav_btns):
                if i == idx:
                    b.setStyleSheet(
                        f"QPushButton{{background:{c['accent']};color:#FFFFFF;"
                        "border:none;border-radius:9px;padding:0 12px;"
                        "text-align:left;font-size:13px;font-weight:600;}")
                else:
                    b.setStyleSheet(
                        "QPushButton{background:transparent;border:none;"
                        f"border-radius:9px;padding:0 12px;text-align:left;"
                        f"font-size:12px;color:{c['sub']};}}"
                        f"QPushButton:hover{{background:{c['field']};color:{c['text']};}}")
        except Exception:
            pass

    def _apply(self, o):
        self.glow.setChecked(bool(o.get("glow", True)))
        self.size.setValue(int(o.get("glow_size") or 180))
        self.alpha.setValue(int(o.get("glow_alpha") or 100))
        self.soft.setValue(int(o.get("glow_soft") or 100))
        _cn = [k for k, _ in self.COLORS]
        try:
            self.color.setCurrentIndex(_cn.index(str(o.get("glow_color") or "blue")))
        except Exception:
            self.color.setCurrentIndex(0)
        self.breath.setChecked(bool(o.get("glow_breath", False)))
        self.bspeed.setValue(int(round(float(o.get("glow_breath_speed") or 2.0) * 10)))
        self.bdepth.setValue(int(o.get("glow_breath_depth") or 22))
        self.chime.setChecked(bool(o.get("voice_chime", False)))
        self.motion.setChecked(bool(o.get("motion", True)))
        self.ambient.setChecked(bool(o.get("ambient", False)))
        self.dots.setChecked(bool(o.get("dots", False)))
        try:
            self.acolor.setCurrentIndex(_cn.index(str(o.get("ambient_color") or "blue")))
        except Exception:
            self.acolor.setCurrentIndex(0)
        self.aalpha.setValue(int(o.get("ambient_alpha") or 0))
        try:
            self.start_page.setCurrentIndex(
                ("dashboard", "devices", "smart").index(str(o.get("start_page") or "dashboard")))
        except Exception:
            self.start_page.setCurrentIndex(0)
        try:
            self.dash_style.setCurrentIndex(
                0 if str(o.get("dashboard_style") or "classic") == "promo" else 1)
        except Exception:
            self.dash_style.setCurrentIndex(0)
        self.auto_sync.setChecked(bool(o.get("auto_sync", True)))
        self.flow.setChecked(bool(o.get("flow", True)))
        self.game_hide.setChecked(bool(o.get("game_hide", False)))
        self.cmd_click_close.setChecked(bool(o.get("cmd_click_close", True)))
        try:
            self.wopacity.setValue(int(o.get("widget_opacity") or 100))
        except Exception:
            self.wopacity.setValue(100)
        self.wlock.setChecked(bool(o.get("widget_lock", False)))
        self.edge_snap.setChecked(bool(o.get("edge_snap", True)))
        try:
            self.edge_idle.setCurrentIndex(
                self.EDGE_IDLE.index(int(o.get("edge_idle_sec") or 5)))
        except Exception:
            self.edge_idle.setCurrentIndex(1)
        self.detail_anim.setChecked(bool(o.get("detail_anim", True)))
        self.dnd.setChecked(bool(o.get("dnd_enabled", False)))
        try:
            self.dnd_from.setCurrentIndex(int(o.get("dnd_from") or 22))
        except Exception:
            self.dnd_from.setCurrentIndex(22)
        try:
            self.dnd_to.setCurrentIndex(int(o.get("dnd_to") or 7))
        except Exception:
            self.dnd_to.setCurrentIndex(7)
        try:
            self.sync_interval.setCurrentIndex(
                (10, 30, 60).index(int(o.get("sync_interval") or 10)))
        except Exception:
            self.sync_interval.setCurrentIndex(0)
        try:
            idx = self.SPEEDS.index(int(o.get("glow_interval") or 24))
        except Exception:
            idx = 1
        self.speed.setCurrentIndex(idx)
        self._labels()
        self._enabled()

    def _labels(self):
        try:
            self.wopacity_lbl.setText("%d%%" % int(self.wopacity.value()))
        except Exception:
            pass
        self.size_lbl.setText("%d px" % self.size.value())
        self.alpha_lbl.setText("%d%%" % self.alpha.value())
        self.soft_lbl.setText("%d%%" % self.soft.value())
        self.bspeed_lbl.setText("%.1f×" % (self.bspeed.value() / 10.0))
        self.bdepth_lbl.setText("%d%%" % self.bdepth.value())
        self.aalpha_lbl.setText("%d%%" % self.aalpha.value())

    def _enabled(self):
        g = self.glow.isChecked()
        self.size.setEnabled(g); self.alpha.setEnabled(g)
        self.soft.setEnabled(g); self.color.setEnabled(g)
        self.breath.setEnabled(g)
        b = g and self.breath.isChecked()
        self.bspeed.setEnabled(b); self.bdepth.setEnabled(b)
        a = self.ambient.isChecked()
        self.acolor.setEnabled(a); self.aalpha.setEnabled(a)
        self.sync_interval.setEnabled(self.auto_sync.isChecked())
        self.edge_idle.setEnabled(self.edge_snap.isChecked())
        _d = self.dnd.isChecked()
        self.dnd_from.setEnabled(_d); self.dnd_to.setEnabled(_d)

    def _opts(self):
        return {
            "glow": bool(self.glow.isChecked()),
            "glow_size": int(self.size.value()),
            "glow_alpha": int(self.alpha.value()),
            "glow_interval": self.SPEEDS[max(0, min(2, self.speed.currentIndex()))],
            "glow_color": self.COLORS[max(0, min(4, self.color.currentIndex()))][0],
            "glow_soft": int(self.soft.value()),
            "glow_breath": bool(self.breath.isChecked()),
            "glow_breath_speed": round(self.bspeed.value() / 10.0, 1),
            "glow_breath_depth": int(self.bdepth.value()),
            "voice_chime": bool(self.chime.isChecked()),
            "motion": bool(self.motion.isChecked()),
            "ambient": bool(self.ambient.isChecked()),
            "dots": bool(self.dots.isChecked()),
            "ambient_color": self.COLORS[max(0, min(4, self.acolor.currentIndex()))][0],
            "ambient_alpha": int(self.aalpha.value()),
            "start_page": ("dashboard", "devices", "smart")[
                max(0, min(2, self.start_page.currentIndex()))],
            "dashboard_style": ("promo"
                                if self.dash_style.currentIndex() == 0
                                else "classic"),
            "auto_sync": bool(self.auto_sync.isChecked()),
            "sync_interval": (10, 30, 60)[
                max(0, min(2, self.sync_interval.currentIndex()))],
            "flow": bool(self.flow.isChecked()),
            "game_hide": bool(self.game_hide.isChecked()),
            "cmd_click_close": bool(self.cmd_click_close.isChecked()),
            "widget_opacity": int(self.wopacity.value()),
            "widget_lock": bool(self.wlock.isChecked()),
            "edge_snap": bool(self.edge_snap.isChecked()),
            "edge_idle_sec": self.EDGE_IDLE[
                max(0, min(len(self.EDGE_IDLE) - 1,
                           self.edge_idle.currentIndex()))],
            "detail_anim": bool(self.detail_anim.isChecked()),
            "dnd_enabled": bool(self.dnd.isChecked()),
            "dnd_from": max(0, min(23, self.dnd_from.currentIndex())),
            "dnd_to": max(0, min(23, self.dnd_to.currentIndex())),
        }

    def _changed(self, *_):
        try:
            if self.ambient.isChecked() and self.aalpha.value() == 0:
                self.aalpha.setValue(12)
            self._labels()
            self._enabled()
            if self._ready:
                self.changed.emit(self._opts())
        except Exception:
            pass

    def _reset(self):
        self._apply(self.DEFAULTS)
        if self._ready:
            self.changed.emit(self._opts())

    def options(self):
        return self._opts()

    def show_centered(self):
        try:
            scr = self.screen() or __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.primaryScreen()
            av = scr.availableGeometry()
            w = min(self.width(), av.width() - 32)
            h = min(self.height(), av.height() - 32)
            self.resize(w, h)
        except Exception:
            pass
        backdrop = None
        par = self.parent()
        try:
            if par is not None:
                backdrop = QWidget(par)
                backdrop.setObjectName("personalBackdrop")
                backdrop.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                backdrop.setStyleSheet(
                    "QWidget#personalBackdrop{background:rgba(8,12,20,88);}")
                backdrop.setGeometry(par.rect())
                backdrop.show(); backdrop.raise_()
                g = par.frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
        except Exception:
            backdrop = None
        try:
            self.raise_(); self.activateWindow()
            return self.exec()
        finally:
            try:
                if backdrop is not None:
                    backdrop.hide(); backdrop.deleteLater()
            except Exception:
                pass
