# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 主界面（网格版）

视觉：纯白/极浅灰背景；FlowLayout 一行 2~3 张 CardWidget（圆角 14、无边框、柔和阴影、间距 16）；
      左侧 48px 圆角图标底板 + 30px 单色 FluentIcon；状态用胶囊（在线=绿点浅绿底 / 离线=灰点浅灰底 /
      摄像头=红点呼吸灯 + LIVE）；水印是布局内的极淡 CaptionLabel（左下角），绝不压在内容上。
交互：悬浮时卡片轻微上浮 + 阴影加深（QPropertyAnimation）；ScrollArea + QScroller 平滑滚动。
刷新：apply_devices() 首次建卡，之后**只改属性**（文本/开关/胶囊），绝不清空重绘。
本文件只含布局与卡片；网络与线程模块下一步接入（预留 on_toggle / on_open 回调）。
"""
import logging
import os
import sys
import time

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = sys.stdout
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import (QParallelAnimationGroup, QRect, QRectF, QPointF,
                            QVariantAnimation, QPoint, QEasingCurve,
                            QPropertyAnimation, QTimer, Qt, Signal, QSize, QEvent, QObject)
from PySide6.QtGui import (QColor, QFont, QIcon, QPainter, QPainterPath, QPen,
                           QFontMetrics, QRadialGradient, QPixmap)
from PySide6.QtWidgets import (QCheckBox, QDialog, QMenu, QLayout, QApplication,
                               QButtonGroup, QFrame, QGraphicsDropShadowEffect,
                               QRadioButton, QScrollArea,
                               QComboBox, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CardWidget, FluentIcon,
                            FluentWindow, FlowLayout, NavigationItemPosition,
                            NavigationPushButton, PushButton, TitleLabel, isDarkTheme)

APP_NAME = "嘉米智控"
WATERMARK = "开源项目 · 未经授权禁止倒卖"
log = logging.getLogger("ui")

# 设备类型 -> (FluentIcon, 底板色)
KIND_STYLE = {
    "light":   ("BRIGHTNESS", "#EAF2FF"),
    "switch":  ("POWER_BUTTON", "#EEF2FF"),
    "ac":      ("CLOUD", "#E8F7FF"),
    "camera":  ("CAMERA", "#F1F3F5"),
    "speaker": ("MUSIC", "#F4EDFF"),
    "router":  ("WIFI", "#EFF3F6"),
    "sensor":  ("HEART", "#EAF8EF"),
    "watch":   ("HISTORY", "#FFF1EF"),
    "scale":   ("FIT_PAGE", "#FFFBEA"),
    "curtain": ("EMBED", "#FAEFF7"),
    "lock":    ("CERTIFICATE", "#F0F7EE"),
    "peephole": ("CAMERA", "#F1F3F5"),
    "box":     ("DOCUMENT", "#F2F4F7"),
}
TEXT_SUB = "#8A94A6"


def zh_name(d):
    import api as A
    return A.zh_name(d)


def kind_of(d):
    import api as A
    return A.bucket(d)


def _controllable(d):
    import api as A
    try:
        return A.is_controllable(d)
    except Exception:
        return False


def line_qicon(kind: str, px: int = 30) -> QIcon:
    name, _ = KIND_STYLE.get(kind, KIND_STYLE["box"])
    ficon = getattr(FluentIcon, name, FluentIcon.HOME)
    color = QColor("#E5E7EB" if isDarkTheme() else "#3F4A5A")
    try:
        return ficon.icon(color=color)
    except Exception:
        return ficon.icon()



def _tc():
    c = dict(theme_colors())
    c.setdefault("accent", "#4C8DFF" if isDarkTheme() else "#2F6BFF")
    c.setdefault("accent2", "#9B7CFF" if isDarkTheme() else "#7C5CFF")
    c.setdefault("border", c.get("line", "#34373C" if isDarkTheme() else "#ECEDF1"))
    return c


def theme_colors():
    """随深浅主题取色：卡片/文字/图标底板/胶囊，一次算好"""
    if isDarkTheme():
        return {"card": "#2A2D33", "text": "#E5E7EB", "sub": "#9AA3AF",
                "tile": "#343941", "online_bg": "#1D3327", "online_fg": "#4ADE80",
                "off_bg": "#343941", "off_fg": "#9AA3AF",
                "live_bg": "#3A2020", "live_fg": "#F87171"}
    return {"card": "#FFFFFF", "text": "#1F2937", "sub": "#8A94A6",
            "tile": None, "online_bg": "#EAF7EE", "online_fg": "#15803D",
            "off_bg": "#F1F3F5", "off_fg": "#8A94A6",
            "live_bg": "#FEF2F2", "live_fg": "#DC2626"}


# 设备卡已迁移到 device_card.py（按 Spec 能力动态渲染）
from device_card import DeviceCard, GroupCard          # noqa: E402  (保持 grid_ui.DeviceCard 兼容)


class RoomCard(CardWidget):
    """房间卡：图标底板 + 名称 + 设备数/在线数，点击筛选"""

    def __init__(self, name, count, on_click=None, parent=None, online=None):
        super().__init__(parent)
        self._on_click = on_click
        self.setFixedHeight(104)
        self.setMinimumWidth(220)
        self.setMaximumWidth(420)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        _tip = "%s · %d 台设备" % (name, int(count or 0))
        if online is not None:
            _tip += " · %d 台在线" % int(online or 0)
        self.setToolTip("")
        _tc = theme_colors()
        _tile = _tc["tile"] or "#EEF2FF"
        self.setStyleSheet(
            "RoomCard{background:transparent;border:none;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)
        tile = QFrame(self)
        tile.setFixedSize(48, 48)
        tile.setStyleSheet(f"background:{_tile};border-radius:14px;border:none;")
        tl = QVBoxLayout(tile)
        tl.setContentsMargins(0, 0, 0, 0)
        ic = QLabel(tile)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        import room_icons as _RI
        import api as _A
        _color = "#C7CEDB" if isDarkTheme() else "#3F4A5A"
        try:
            self._icon_kind = (_A.load_cfg().get("room_icons") or {}).get(
                str(name), "home")
        except Exception:
            self._icon_kind = "home"
        self._icon_label = ic
        self._icon_color = _color
        ic.setPixmap(_RI.pixmap(self._icon_kind, _color, 30))
        ic.setStyleSheet("background:transparent;")
        tl.addWidget(ic)
        lay.addWidget(tile, 0, Qt.AlignmentFlag.AlignVCenter)
        mid = QVBoxLayout()
        mid.setSpacing(4)
        nm = BodyLabel(str(name), self)
        _ncolor = "#E5E7EB" if isDarkTheme() else "#111827"
        nm.setStyleSheet(
            f"background:transparent;color:{_ncolor};font-size:13.5px;"
            "font-weight:600;")
        self._name_lb = nm
        self._name_full = str(name)
        mid.addWidget(nm)
        txt = f"{count} 台设备"
        if online is not None and int(count or 0) > 0:
            txt += f" · {int(online)} 在线"
        c = CaptionLabel(txt, self)
        c.setStyleSheet(
            "background:transparent;color:%s;font-size:11.5px;"
            % ("#9CA3AF" if isDarkTheme() else "#6B7280"))
        self._sub_lb = c
        self._sub_full = txt
        mid.addWidget(c)
        lay.addLayout(mid, 1)
        if on_click:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, e):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
        c = theme_colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath(); path.addRoundedRect(r, 14, 14)
        hot = self.underMouse()
        p.fillPath(path, QColor("#343941" if (hot and isDarkTheme())
                                else ("#FAFBFC" if hot else c["card"])))
        p.setPen(QPen(QColor("#C9D8FF" if hot else "transparent"), 1))
        p.drawPath(path)
        p.end()

    def set_counts(self, count, online=None):
        try:
            txt = f"{int(count or 0)} 台设备"
            if online is not None and int(count or 0) > 0:
                txt += f" · {int(online)} 在线"
            self._sub_full = txt
            self._sub_lb.setText(txt)
            self._fit()
        except Exception:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        """按可用宽度截断文字，别压到右侧按钮下面"""
        try:
            from PySide6.QtGui import QFontMetrics
            avail = max(90, self.width() - 16 - 44 - 12 - 86 - 16)
            for lb, full in ((getattr(self, "_name_lb", None), getattr(self, "_name_full", "")),
                             (getattr(self, "_sub_lb", None), getattr(self, "_sub_full", ""))):
                if lb is None:
                    continue
                fm = QFontMetrics(lb.font())
                lb.setText(fm.elidedText(full, Qt.TextElideMode.ElideRight, avail))
        except Exception:
            pass

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._on_click:
            self._on_click()
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        import room_icons as _RI
        import api as _A
        names = {"home": "默认", "bed": "卧室", "sofa": "客厅", "kitchen": "厨房",
                 "bath": "卫生间", "study": "书房", "door": "门 / 入口",
                 "plant": "阳台"}
        import app_menu
        menu = app_menu.menu(self)
        for k in _RI.KINDS:
            act = app_menu.add(menu, names.get(k, k), None)
            act.setData(k)
        picked = menu.exec(e.globalPos())
        if picked is None:
            return
        kind = picked.data()
        self._icon_kind = kind
        self._icon_label.setPixmap(_RI.pixmap(kind, self._icon_color, 30))
        try:
            cfg = _A.load_cfg()
            m = dict(cfg.get("room_icons") or {})
            m[str(self._name_full)] = kind
            cfg["room_icons"] = m
            _A.save_cfg(cfg)
        except Exception:
            pass


class SceneCard(QWidget):
    """场景卡（高级版）：渐变图标块 + 名称/动作数 + 圆形执行键 + 热键"""

    opened = Signal(dict)

    def __init__(self, scene, on_run, on_hotkey=None, combo="", parent=None,
                 on_menu=None):
        self.scene = scene
        self.on_hotkey = on_hotkey
        self._on_menu = on_menu
        super().__init__(parent)
        self.setFixedHeight(104)
        self.setMinimumWidth(220)
        self.setMaximumWidth(420)
        self.setMaximumWidth(460)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = False
        c = _tc()
        name = str(scene.get("name", "场景"))
        actions = scene.get("actions") or []
        sub = ("%d 个动作 · 本地" % len(actions)) if scene.get("local") else "米家场景"
        self.setToolTip("%s · %s" % (name, sub))

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 16, 16)
        lay.setSpacing(14)

        tile = QFrame(self)
        tile.setFixedSize(48, 48)
        tile.setStyleSheet(
            "background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
            f"stop:0 {c['accent']},stop:1 {c['accent2']});border-radius:14px;")
        tl = QVBoxLayout(tile)
        tl.setContentsMargins(0, 0, 0, 0)
        ic = QLabel("▶", tile)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setStyleSheet("background:transparent;color:#FFFFFF;font-size:17px;")
        tl.addWidget(ic)
        lay.addWidget(tile, 0, Qt.AlignmentFlag.AlignVCenter)

        mid = QVBoxLayout()
        mid.setSpacing(3)
        self._name_full = name
        lb = BodyLabel(name, self)
        lb.setStyleSheet("background:transparent;font-size:14px;font-weight:600;"
                         f"color:{c['text']};")
        lb.setToolTip(name)
        self._name_lb = lb
        mid.addWidget(lb)
        self._sub_full = sub
        sublb = CaptionLabel(sub, self)
        sublb.setStyleSheet("background:transparent;font-size:11px;"
                            f"color:{c['sub']};")
        self._sub_lb = sublb
        mid.addWidget(sublb)
        lay.addLayout(mid, 1)

        right = QVBoxLayout()
        right.setSpacing(4)
        right.setAlignment(Qt.AlignmentFlag.AlignRight)
        run = PushButton("", self)
        run.setFixedSize(40, 40)
        run.setCursor(Qt.CursorShape.PointingHandCursor)
        run.setStyleSheet(
            "QPushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            f"stop:0 {c['accent']},stop:1 {c['accent2']});color:#FFFFFF;"
            "border:none;border-radius:20px;font-size:14px;}"
            "QPushButton:hover{opacity:0.9;}")
        run.setText("▶")
        self._run_btn = run
        run.clicked.connect(lambda: on_run(scene))
        right.addWidget(run, 0, Qt.AlignmentFlag.AlignRight)
        try:
            from ui import HotkeyBox
            self.hotkey_box = HotkeyBox(combo, self, width=92, height=22,
                                        placeholder="热键")
            self.hotkey_box.setFixedSize(92, 22)
            self.hotkey_box.setSizePolicy(QSizePolicy.Policy.Fixed,
                                          QSizePolicy.Policy.Fixed)
            self.hotkey_box.setStyleSheet(
                "background:transparent;border:none;font-size:10px;"
                f"color:{c['sub']};")
            if on_hotkey:
                self.hotkey_box.captured.connect(lambda c2: self.on_hotkey(self.scene, c2))
            right.addWidget(self.hotkey_box, 0, Qt.AlignmentFlag.AlignRight)
        except Exception:
            self.hotkey_box = None
        lay.addLayout(right)

        self._fit()
        # 所有子控件都装事件过滤（按钮除外），点哪都能打开详情
        try:
            for _w in self.findChildren(QWidget):
                if _w in (getattr(self, "_run_btn", None),
                          getattr(self, "hotkey_box", None)):
                    continue
                _w.installEventFilter(self)
        except Exception:
            pass

    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QEvent.Type.ContextMenu:
                self.contextMenuEvent(ev)
                return True
            if ev.type() == QEvent.Type.MouseButtonRelease \
                    and ev.button() == Qt.MouseButton.LeftButton:
                if obj not in (getattr(self, "_run_btn", None),
                               getattr(self, "hotkey_box", None)):
                    self.opened.emit(self.scene)
                    return False
        except Exception:
            pass
        return super().eventFilter(obj, ev)

    def contextMenuEvent(self, e):
        try:
            import app_menu
            menu = app_menu.menu(self)
            app_menu.add(menu, "执行场景", "PLAY",
                         lambda: self._run_scene(self.scene))
            app_menu.add(menu, "查看场景详情", "VIEW",
                         lambda: self.opened.emit(self.scene))
            if self._on_menu is not None:
                menu.addSeparator()
                app_menu.add(menu, "加入桌面挂件", "ADD",
                             lambda: self._on_menu("widget", self.scene))
            menu.exec(e.globalPos())
        except Exception:
            log.debug("场景右键菜单失败", exc_info=True)
        e.accept()

    def _run_scene(self, scene):
        try:
            # 复用卡片上运行按钮同一个回调
            btn = getattr(self, "_run_btn", None)
            if btn is not None:
                btn.click()
        except Exception:
            pass

    def _fit(self):
        try:
            from PySide6.QtGui import QFontMetrics
            avail = max(90, self.width() - 18 - 48 - 14 - 96 - 16)
            for lb, full in ((getattr(self, "_name_lb", None), getattr(self, "_name_full", "")),
                             (getattr(self, "_sub_lb", None), getattr(self, "_sub_full", ""))):
                if lb is None:
                    continue
                fm = QFontMetrics(lb.font())
                lb.setText(fm.elidedText(full, Qt.TextElideMode.ElideRight, avail))
        except Exception:
            pass

    def set_counts(self, count, online=None):
        try:
            txt = f"{int(count or 0)} 台设备"
            if online is not None and int(count or 0) > 0:
                txt += f" · {int(online)} 在线"
            self._sub_full = txt
            self._sub_lb.setText(txt)
            self._fit()
        except Exception:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.opened.emit(self.scene)
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
        c = _tc()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        inner = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(QRectF(inner), 16, 16)
        p.fillPath(path, QColor(c["card"]))
        p.setPen(QPen(QColor(c["accent"] if self._hover else c["border"]), 1))
        p.drawPath(path)


class _DropHost(QWidget):
    """接收卡片拖放：算出目标索引后交给主窗重排"""
    dropped = None      # 由 GridPage 注入

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat("application/x-jiami-did"):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat("application/x-jiami-did"):
            e.acceptProposedAction()

    def dropEvent(self, e):
        try:
            did = bytes(e.mimeData().data("application/x-jiami-did")).decode()
            if self.dropped:
                self.dropped(did, e.position().toPoint())
            e.acceptProposedAction()
        except Exception:
            log.exception("拖放处理失败")


class SimpleFlow(QLayout):
    """确定性网格布局：按可用宽度算列数、拉伸卡片铺满一行，行优先摆放，绝不重叠。"""

    def __init__(self, parent=None, gap=16, margins=(24, 12, 24, 24)):
        super().__init__(parent)
        self._items = []
        self._gap = gap
        self._m = margins
        self.min_w = 300

    def addItem(self, item):
        self._items.append(item)
        self.invalidate()

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        if 0 <= i < len(self._items):
            it = self._items.pop(i)
            self.invalidate()
            return it
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._layout(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._layout(rect, False)

    def sizeHint(self):
        return QSize(600, 400)

    def minimumSize(self):
        return QSize(180, 100)

    def _layout(self, rect, test_only):
        x0 = rect.x() + self._m[0]
        y0 = rect.y() + self._m[1]
        avail = max(140, rect.width() - self._m[0] - self._m[2])
        items = [it for it in self._items if it.widget() is not None]
        if not items:
            return y0
        fixed = int(getattr(self, "fixed_w", 0) or 0)
        min_w = fixed or int(getattr(self, "min_w", 250))
        cols = max(1, int((avail + self._gap) // (min_w + self._gap)))
        cw = (avail - (cols - 1) * self._gap) / cols
        if fixed:
            cw = fixed
            # 缩放后卡片固定宽，剩余空间居中分配，避免右侧突然空一大块
            _leftover = avail - (cols * cw + (cols - 1) * self._gap)
            if _leftover > 0:
                x0 += _leftover / 2.0
        elif cw > 360 and cols > 1:
            cols += 1
            cw = (avail - (cols - 1) * self._gap) / cols
        cw = int(max(200, min(520, cw)))
        row_y = y0
        for i, it in enumerate(items):
            w = it.widget()
            col = i % cols
            if col == 0 and i > 0:
                prev = [x.widget() for x in items[i - cols:i]]
                row_y += max((p.height() for p in prev if p), default=104) + self._gap
            ch = w.height() if w.height() > 0 else 104
            if not test_only:
                it.setGeometry(QRect(x0 + col * (cw + self._gap), row_y, cw, ch))
        last_row = items[len(items) - cols:] if len(items) >= cols else items
        row_h = max((it.widget().height() for it in last_row), default=104)
        return row_y + row_h + self._m[3]


class WinSpinner(QWidget):
    """加载圈：一条 270° 缺口圆弧匀速旋转（WIndows/WinUI 那种）"""

    def __init__(self, parent=None, size=44):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._running = False

    def start(self):
        import time as _t
        self._t0 = _t.time()
        self._running = True
        self._timer.start()
        self.show()

    def stop(self):
        self._running = False
        self._timer.stop()
        self.hide()

    def _tick(self):
        import time as _t
        self._angle = int((( _t.time() - getattr(self, "_t0", _t.time())) * 360) % 360)
        self._n = getattr(self, "_n", 0) + 1
        if self._n % 30 == 0:
            log.info("加载圈转动 %d 帧", self._n)
        self.update()

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QPainter, QPen
        from PySide6.QtCore import QRectF, Qt as _Qt
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(6, 6, self.width() - 12, self.height() - 12)
        # 底环
        p.setPen(QPen(QColor("#E5E7EB" if not isDarkTheme() else "#3A3F46"), 4))
        p.drawEllipse(r)
        # 缺口弧
        col = QColor("#2563EB") if not isDarkTheme() else QColor("#4C8DFF")
        pen = QPen(col, 4, _Qt.PenStyle.SolidLine, _Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, int(-self._angle * 16), int(270 * 16))


class LoadingOverlay(QWidget):
    """加载中遮罩：官方 IndeterminateProgressRing（真转圈）+ 文案"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setVisible(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ring = WinSpinner(self, size=42)
        lay.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignHCenter)
        self.label = CaptionLabel("正在加载设备…", self)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet(
            "background:transparent;font-size:12px;color:#6B7280;")
        lay.addWidget(self.label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.tip = CaptionLabel("如果一直停在这里，点右上角「刷新」再试一次", self)
        self.tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tip.setStyleSheet("background:transparent;font-size:11px;color:#9CA3AF;")
        lay.addWidget(self.tip, 0, Qt.AlignmentFlag.AlignHCenter)

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QPainter
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1E1F22") if isDarkTheme() else QColor("#F7F8FA"))

    def show_overlay(self):
        self.raise_()
        self.setVisible(True)
        try:
            if self.ring is not None:
                self.ring.start()
        except Exception:
            pass

    def hide_overlay(self):
        try:
            if self.ring is not None:
                self.ring.stop()
        except Exception:
            pass
        self.setVisible(False)


class StatsChip(QWidget):
    """页头统计胶囊：● 在线 23   ● 39 台 —— 数字不变就不重绘"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self._total = -1
        self._online = -1
        self.setMinimumWidth(150)

    def set_counts(self, total, online):
        if total == self._total and online == self._online:
            return
        self._total, self._online = int(total), int(online)
        self.update()

    def paintEvent(self, e):
        if self._total < 0:
            return
        from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
        from PySide6.QtCore import QRectF, QPointF, Qt as _Qt
        dark = isDarkTheme()
        hover = self.underMouse()
        text = "#6B7280" if not dark else "#9CA3AF"
        if dark:
            bg = "#343941" if hover else "#262A31"
        else:
            bg = "#FAFBFC" if hover else "#FFFFFF"
        border = "#C9D8FF" if hover else ("#34373C" if dark else "#E7EAF0")
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(r, 9, 9)
        p.fillPath(path, QColor(bg))
        p.setPen(QPen(QColor(border), 1))
        p.drawPath(path)
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(11)
        p.setFont(f)
        x = 12
        p.setPen(_Qt.PenStyle.NoPen)
        p.setBrush(QColor("#34D399" if dark else "#16A34A"))
        p.drawEllipse(QPointF(x + 3, self.height() / 2), 3, 3)
        p.setPen(QColor(text))
        t1 = "在线 %d" % self._online
        p.drawText(QRectF(x + 10, 0, 70, self.height()),
                   _Qt.AlignmentFlag.AlignLeft | _Qt.AlignmentFlag.AlignVCenter, t1)
        x += 10 + p.fontMetrics().horizontalAdvance(t1) + 12
        p.setPen(_Qt.PenStyle.NoPen)
        p.setBrush(QColor("#D1D5DB" if not dark else "#4B5563"))
        p.drawEllipse(QPointF(x + 3, self.height() / 2), 3, 3)
        p.setPen(QColor(text))
        p.drawText(QRectF(x + 10, 0, 90, self.height()),
                   _Qt.AlignmentFlag.AlignLeft | _Qt.AlignmentFlag.AlignVCenter,
                   "%d 台" % self._total)


class EmptyState(QWidget):
    """空状态：一个虚线插图 + 主文案 + 副文案（无设备 / 加载失败）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = "这里还没有设备"
        self._sub = "点右上角「刷新」再试一次"
        self.setMinimumHeight(260)

    def setText(self, text):
        self._text = str(text or "这里还没有设备")
        if "失败" in self._text or "网络" in self._text:
            self._sub = "检查网络后点「刷新」重试"
        elif "没有" in self._text or "暂无" in self._text:
            self._sub = "在米家 App 添加设备后会自动出现"
        self.update()

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
        from PySide6.QtCore import QRectF, Qt as _Qt, QPointF
        from qfluentwidgets import isDarkTheme
        dark = isDarkTheme()
        accent = QColor("#60A5FA" if dark else "#1D4ED8")
        fg = "#6B7280" if not dark else "#C7CEDB"
        sub = "#9CA3AF" if not dark else "#6B7280"
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = self.width() / 2
        cy = self.height() / 2 - 24
        # 柔和底板
        box = QRectF(cx - 46, cy - 46, 92, 92)
        tint = QColor(accent); tint.setAlpha(18 if not dark else 26)
        path = QPainterPath(); path.addRoundedRect(box, 26, 26)
        p.fillPath(path, tint)
        # 品牌线稿 logo，替代丑图标
        try:
            from pathlib import Path
            from PySide6.QtGui import QPixmap
            _nm = "logo_icon_white.png" if dark else "logo_icon.png"
            _pm = QPixmap(str(Path(__file__).parent / "assets" / _nm))
            if not _pm.isNull():
                _pm = _pm.scaled(56, 56, _Qt.AspectRatioMode.KeepAspectRatio,
                                 _Qt.TransformationMode.SmoothTransformation)
                p.setOpacity(0.92)
                p.drawPixmap(int(cx - _pm.width() / 2), int(cy - _pm.height() / 2), _pm)
                p.setOpacity(1.0)
        except Exception:
            pass
        f = QFont("Microsoft YaHei UI"); f.setPixelSize(13); f.setWeight(QFont.Weight.Medium)
        p.setFont(f); p.setPen(QColor(fg))
        p.drawText(QRectF(0, cy + 66, self.width(), 22),
                   _Qt.AlignmentFlag.AlignHCenter, self._text)
        f2 = QFont("Microsoft YaHei UI"); f2.setPixelSize(11)
        p.setFont(f2); p.setPen(QColor(sub))
        p.drawText(QRectF(0, cy + 92, self.width(), 20),
                   _Qt.AlignmentFlag.AlignHCenter, self._sub)



class NewSceneCard(QWidget):
    """智能页末尾的「新建场景」卡：点击打开创建面板"""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(104)
        self.setMinimumWidth(220)
        self.setMaximumWidth(420)
        self.setMaximumWidth(460)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = False

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
        c = _tc()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        p.fillPath(path, QColor(c["card"]))
        pen = QPen(QColor(c["accent"] if self._hover else c["border"]))
        if not self._hover:
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setDashPattern([5, 4])
        p.setPen(pen)
        p.drawPath(path)
        # 加号圆
        cx, cy = 44, r.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["accent"]))
        p.drawEllipse(QPointF(cx, cy), 18, 18)
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        p.drawLine(QPointF(cx - 8, cy), QPointF(cx + 8, cy))
        p.drawLine(QPointF(cx, cy - 8), QPointF(cx, cy + 8))
        # 文案
        from PySide6.QtGui import QFont
        f = QFont(); f.setPixelSize(14); f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(c["text"]))
        p.drawText(QRectF(76, cy - 22, r.width() - 96, 24),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "新建场景")
        f2 = QFont(); f2.setPixelSize(11)
        p.setFont(f2)
        p.setPen(QColor(c["sub"]))
        p.drawText(QRectF(76, cy + 2, r.width() - 96, 20),
                   Qt.AlignmentFlag.AlignLeft, "本地场景 · 只存本机，不同步米家")

class _BottomFade(QWidget):
    """底部渐隐：内容到边界时柔和消失，不再硬截断"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedHeight(28)

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QLinearGradient, QPainter
        p = QPainter(self)
        bg = QColor("#1E1F22") if isDarkTheme() else QColor("#F7F8FA")
        g = QLinearGradient(0, 0, 0, self.height())
        c0 = QColor(bg); c0.setAlpha(0)
        c1 = QColor(bg); c1.setAlpha(170)
        g.setColorAt(0.0, c0)
        g.setColorAt(1.0, c1)
        p.fillRect(self.rect(), g)




from aurora import AuroraBody as _AuroraBody



class _CardCtxRouter(QObject):
    """应用级右键兜底：子控件/新卡片没装上转发时也能弹卡片菜单"""

    def eventFilter(self, obj, ev):
        try:
            if ev.type() != QEvent.Type.ContextMenu:
                return False
            from PySide6.QtWidgets import QMenu
            if isinstance(obj, QMenu):
                return False
            w = obj
            seen = 0
            while w is not None and seen < 12:
                if getattr(w, "_interact_ready", False):
                    fn = getattr(w, "contextMenuEvent", None)
                    if callable(fn):
                        fn(ev)
                        return True
                w = w.parentWidget() if hasattr(w, "parentWidget") else None
                seen += 1
        except Exception:
            pass
        return False


class _MoreRoomMenu(QMenu):
    pinRequested = Signal(str)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            act = self.actionAt(e.pos())
            if act is not None and act.data():
                self.pinRequested.emit(str(act.data()))
                self.close(); e.accept(); return
        super().mousePressEvent(e)


class CursorGlow(QWidget):
    """页面内的 220px 光球子控件：移动子控件，不移动窗口、不重画整页"""
    SIZE = 180

    def __init__(self, page):
        super().__init__(page)
        self._win = page.window() if page is not None else None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self.SIZE, self.SIZE)
        self._active = False
        self._size = int(self.SIZE)
        self._alpha = 1.0
        self._color = "blue"
        self._soft = 100
        self._breath = False
        self._breath_speed = 2.0
        self._breath_depth = 0.22
        self._tickn = 0
        self._last_gp = None
        self._last_frame_tl = None
        self._poll = QTimer(self)
        self._poll.setInterval(33)
        self._poll.timeout.connect(self._poll_cursor)
        self.hide()

    def attach(self, page):
        try:
            if page is None:
                return
            self._win = page.window()
            if self.parent() is not page:
                self.setParent(page)
            self.move(self.x(), self.y())
            self.raise_()
        except Exception:
            pass

    def set_options(self, enabled=True, size=None, alpha=None, interval=None,
                    color=None, soft=None, breath=None, breath_speed=None,
                    breath_depth=None):
        # 每个字段单独兜底：配置里一个脏值不能让整个光球被关掉
        if alpha is not None:
            try:
                self._alpha = max(0.0, min(1.0, float(alpha) / 100.0))
            except Exception:
                pass
        if color in ("blue", "mint", "violet", "amber", "rose"):
            self._color = color
        if soft is not None:
            try:
                self._soft = max(20, min(100, int(soft)))
            except Exception:
                pass
        if breath is not None:
            self._breath = bool(breath)
        if breath_speed is not None:
            try:
                self._breath_speed = max(0.4, min(4.0, float(breath_speed)))
            except Exception:
                pass
        if breath_depth is not None:
            try:
                self._breath_depth = max(0.0, min(0.5, float(breath_depth) / 100.0))
            except Exception:
                pass
        if interval is not None:
            try:
                self._poll.setInterval(max(33, min(60, int(interval))))
            except Exception:
                pass
        if size is not None:
            try:
                self._size = max(90, min(280, int(size)))
                self.setFixedSize(self._size, self._size)
            except Exception:
                pass
        self.set_active(enabled)

    def set_active(self, active):
        self._active = bool(active)
        if self._active:
            self._poll.start()
        else:
            self._poll.stop(); self.hide()

    def _poll_cursor(self):
        try:
            w = self._win
            page = self.parent()
            if page is None or w is None or not w.isVisible() or w.isMinimized():
                if self.isVisible():
                    self.hide()
                return
            from PySide6.QtGui import QCursor
            gp = QCursor.pos()
            fg = w.frameGeometry()
            if not fg.contains(gp):
                if self.isVisible():
                    self.hide()
                return
            # 鼠标不动/窗口没动时不要 30fps 重复 mapFromGlobal/move/重绘；
            # 只有位置真的变了才更新，静止光晕不花 CPU。
            _tl = fg.topLeft()
            _changed = (gp != self._last_gp or _tl != self._last_frame_tl)
            self._last_gp = gp
            self._last_frame_tl = _tl
            if not _changed and self.isVisible() and not self._breath:
                return
            # 所有页面统一显示光球；页面自身负责控件层级，切页由 attach/raise 处理
            lp = page.mapFromGlobal(gp)
            x = lp.x() - self._size // 2
            y = lp.y() - self._size // 2
            if (x, y) != (self.x(), self.y()):
                self.move(x, y)
            if not self.isVisible():
                self.show()
                self.raise_()
            else:
                # 每帧 raise_ 会持续触发窗口层级重排；每 0.5 秒提一次即可
                self._tickn += 1
                if self._tickn % 15 == 0:
                    self.raise_()
                if self._breath:
                    self.update()
        except Exception:
            pass

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QRadialGradient, QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = self._size / 2.0
        g = QRadialGradient(QPointF(c, c), c)
        _cols = {
            "blue": ((47, 107, 255), (123, 167, 255)),
            "mint": ((18, 184, 134), (95, 224, 183)),
            "violet": ((124, 92, 255), (196, 167, 255)),
            "amber": ((245, 158, 11), (255, 200, 110)),
            "rose": ((236, 72, 153), (255, 150, 190)),
        }
        _rgb = _cols.get(self._color, _cols["blue"])[0 if not isDarkTheme() else 1]
        _mid = 0.15 + 0.55 * (self._soft / 100.0)
        _mul = self._alpha
        if self._breath:
            import time as _t
            _d = self._breath_depth
            _osc = 0.5 + 0.5 * __import__("math").sin(_t.time() * self._breath_speed)
            _mul *= (1.0 - _d) + _d * _osc
        g.setColorAt(0.0, QColor(*_rgb, int(86 * _mul)))
        g.setColorAt(_mid, QColor(*_rgb, int(28 * _mul)))
        g.setColorAt(1.0, QColor(*_rgb, 0))
        p.fillRect(self.rect(), g)
        p.end()

class _EndGameDrag(QObject):
    """固定进列表的小部件：拖动即取消固定，回到可自由拖动状态。"""
    def __init__(self, widget, page):
        super().__init__(widget)
        self.w = widget
        self.page = page
        self._start = None
        widget.installEventFilter(self)
        for c in widget.findChildren(QWidget):
            c.installEventFilter(self)

    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                self._start = ev.globalPosition().toPoint()
            elif ev.type() == QEvent.Type.MouseMove and self._start is not None:
                gp = ev.globalPosition().toPoint()
                if (gp - self._start).manhattanLength() > 8:
                    self._start = None
                    self.page.unpin_end_game(self.w)
                    return True
            elif ev.type() == QEvent.Type.MouseButtonRelease:
                self._start = None
        except Exception:
            pass
        return False


class FlowLight(QWidget):
    """内容区顶部的一道流动光；薄条实现，避免整页透明叠层卡顿。"""
    _COLS = {"blue": (47, 107, 255), "mint": (18, 184, 134),
             "violet": (124, 92, 255), "amber": (245, 158, 11),
             "rose": (236, 72, 153)}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedHeight(4)
        self._color = "blue"
        self._on = False
        self._phase = 0.0
        self._timer = QTimer(self)
        # 之前 120ms 一帧只有约 8fps，用户看到的就是一顿一顿；用真实时间推进
        # 约 60fps 并限制总时长为一次约3秒。窗口不在前台时 _tick 会降回120ms。
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._last_tick = 0.0
        self._duration_s = 3.0
        self._tex = None
        self._tex_key = None
        self.hide()

    def set_options(self, enabled=True, color="blue"):
        try:
            self._on = bool(enabled)
            self._color = color if color in self._COLS else "blue"
            self._tex = None
            self._tex_key = None
            if self._on:
                self.show(); self.raise_(); self.pulse()
            else:
                self._timer.stop(); self.hide()
        except Exception:
            self.hide()

    def pulse(self):
        """被切页/重新启用唤醒时扫一遍；扫完停表，静止时不再持续重绘。"""
        if not getattr(self, "_on", False):
            return
        self._phase = 0.0
        self._last_tick = time.monotonic()
        self._timer.setInterval(16)
        self._timer.start()
        self.update()

    def _tick(self):
        try:
            w = self.window()
        except Exception:
            return
        now = time.monotonic()
        if (not self.isVisible() or not w.isVisible()
                or w.isMinimized() or not w.isActiveWindow()):
            # 不在前台不追踪动画时间；从120ms低频醒来，回到前台再从原位置继续。
            self._last_tick = now
            if self._timer.interval() != 120:
                self._timer.setInterval(120)
            return
        if self._timer.interval() != 16:
            self._timer.setInterval(16)
        _dt = max(0.0, now - getattr(self, "_last_tick", now))
        self._last_tick = now
        _iw, _ih = self.width(), self.height()
        _cw = max(1, min(_iw, max(240, int(_iw * 0.30))))
        _old_x = int(-_cw + self._phase * (_iw + _cw))
        _next = self._phase + _dt / max(0.1, self._duration_s)
        if _next >= 1.0:
            self._phase = 0.0
            self._timer.stop()
            # 一次扫完就停表；让 Qt 重画空白透明带，避免最后一帧残留在屏幕上。
            self.update()
            return
        self._phase = _next
        _new_x = int(-_cw + self._phase * (_iw + _cw))
        # 只刷新新旧流光带覆盖的区域，不再每次让整个全宽4px条都重绘。
        from PySide6.QtCore import QRect
        _dmg = QRect(_old_x, 0, _cw, _ih).united(
            QRect(_new_x, 0, _cw, _ih)).intersected(self.rect())
        if not _dmg.isEmpty():
            self.update(_dmg)

    def showEvent(self, e):
        super().showEvent(e)
        if getattr(self, "_on", False) and not self._timer.isActive():
            self._last_tick = time.monotonic()
            self._timer.start()

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def paintEvent(self, e):
        if not self._on:
            return
        from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        w, h = self.width(), self.height()
        cw = max(1, min(w, max(240, int(w * 0.30))))
        rgb = self._COLS.get(self._color, self._COLS["blue"])
        # 渐变纹理按窄流光带宽度/颜色缓存一次；每帧只平移绘制位图，
        # 不再逐帧创建 8 段 QLinearGradient 做全宽插值（那是卡顿大头）。
        key = (cw, self._color)
        if self._tex is None or self._tex_key != key:
            pm = QPixmap(max(1, cw), max(1, h))
            pm.fill(Qt.GlobalColor.transparent)
            q = QPainter(pm)
            g = QLinearGradient(0, 0, max(1, cw), 0)
            g.setColorAt(0.0, QColor(*rgb, 0))
            g.setColorAt(0.06, QColor(*rgb, 55))
            g.setColorAt(0.30, QColor(*rgb, 120))
            g.setColorAt(0.48, QColor(*rgb, 235))
            g.setColorAt(0.52, QColor(*rgb, 235))
            g.setColorAt(0.70, QColor(*rgb, 120))
            g.setColorAt(0.94, QColor(*rgb, 55))
            g.setColorAt(1.0, QColor(*rgb, 0))
            q.fillRect(pm.rect(), g)
            q.end()
            self._tex = pm
            self._tex_key = key
        x = -cw + self._phase * (w + cw)
        p.drawPixmap(int(x), 0, self._tex)
        p.end()


class AmbientAura(QWidget):
    """页面上一层极淡的氛围光，不接收鼠标。"""
    _COLS = {"blue": (47, 107, 255), "mint": (18, 184, 134),
             "violet": (124, 92, 255), "amber": (245, 158, 11),
             "rose": (236, 72, 153)}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._color = "blue"
        self._alpha = 0
        self.hide()

    def set_options(self, enabled=True, color="blue", alpha=0):
        try:
            self._color = color if color in self._COLS else "blue"
            self._alpha = max(0, min(100, int(alpha)))
            self.setVisible(bool(enabled) and self._alpha > 0)
            if self.isVisible():
                self.raise_(); self.update()
        except Exception:
            self.hide()

    def paintEvent(self, e):
        if self._alpha <= 0:
            return
        from PySide6.QtGui import QColor, QPainter, QRadialGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        rgb = self._COLS.get(self._color, self._COLS["blue"])
        a = int(self._alpha * 0.32)
        for cx, cy, rr in ((w * 0.12, h * 0.06, max(w, h) * 0.55),
                           (w * 0.90, h * 0.94, max(w, h) * 0.48)):
            g = QRadialGradient(QPointF(cx, cy), rr)
            g.setColorAt(0.0, QColor(*rgb, a))
            g.setColorAt(0.55, QColor(*rgb, int(a * 0.35)))
            g.setColorAt(1.0, QColor(*rgb, 0))
            p.fillRect(self.rect(), g)
        p.end()


class GridPage(QWidget):
    bucketFilterChanged = Signal(str)
    roomChipChanged = Signal(str)
    recordRequested = Signal()
    floatsCleared = Signal()
    hiddenRequested = Signal()        # 设备页「已隐藏」入口
    """滚动区 + FlowLayout（一行 2~3 张卡）"""
    scrollStarted = Signal()          # 滚动开始 → 让主窗关闭悬浮弹窗
    dragDropped = Signal(str, str)    # (源 did, 目标 did) 拖拽换位
    showAllRequested = Signal()       # 点了「看全部」

    def __init__(self, title: str, object_name: str, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        bg = "#1E1F22" if isDarkTheme() else "#F7F8FA"
        self.setStyleSheet(f"background:{bg};")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(24, 18, 24, 6)
        self.title = TitleLabel(title, self)
        self.title.setStyleSheet(f"font-size:18px;font-weight:600;background:transparent;"
                                 f"color:{'#E5E7EB' if isDarkTheme() else '#111827'};")
        head.addWidget(self.title)
        self.record_btn = PushButton("记录", self)
        self.record_btn.setFixedHeight(26)
        self.record_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.record_btn.setFixedWidth(54)
        self.record_btn.setToolTip("查看本机操作记录")
        self.record_btn.setStyleSheet(
            "QPushButton{background:%s;border:none;border-radius:8px;"
            "padding:0 10px;font-size:11px;color:%s;}"
            "QPushButton:hover{background:%s;color:%s;}"
            % ("#223047" if isDarkTheme() else "#EEF3FF",
               "#9CC0FF" if isDarkTheme() else "#1D4ED8",
               "#2A3B59" if isDarkTheme() else "#E3ECFF",
               "#FFFFFF" if isDarkTheme() else "#1D4ED8"))
        self.record_btn.clicked.connect(self.recordRequested.emit)
        self.record_btn.setVisible(object_name == "pageDevices")
        head.addWidget(self.record_btn)
        head.addSpacing(8)
        head.addStretch(1)
        self.room_combo = QComboBox(self)
        self.room_combo.setFixedHeight(28)
        self.room_combo.setMinimumWidth(116)
        self.room_combo.setStyleSheet(
            "QComboBox{background:%s;border:1px solid %s;border-radius:9px;"
            "padding:0 10px;font-size:11px;color:%s;}"
            "QComboBox::drop-down{border:none;width:18px;}"
            % ("#262A31" if isDarkTheme() else "#FFFFFF",
               "#34373C" if isDarkTheme() else "#E7EAF0",
               "#E5E7EB" if isDarkTheme() else "#374151"))
        self.room_combo.addItem("全部房间", "")
        self.room_combo.currentIndexChanged.connect(
            lambda _i: self.roomChipChanged.emit(str(self.room_combo.currentData() or "")))
        self.room_combo.hide()
        # 顶部放设备类型，底部放房间（和原来位置对调）
        self.type_combo = QComboBox(self)
        self.type_combo.setFixedHeight(28)
        self.type_combo.setMinimumWidth(112)
        self.type_combo.setStyleSheet(
            "QComboBox{background:%s;border:1px solid %s;border-radius:9px;"
            "padding:0 10px;font-size:11px;color:%s;}"
            "QComboBox::drop-down{border:none;width:18px;}"
            % ("#262A31" if isDarkTheme() else "#FFFFFF",
               "#34373C" if isDarkTheme() else "#E7EAF0",
               "#E5E7EB" if isDarkTheme() else "#374151"))
        self.type_combo.addItem("全部类型", "")
        self.type_combo.currentIndexChanged.connect(
            lambda _i: self.bucketFilterChanged.emit(str(self.type_combo.currentData() or "")))
        self.type_combo.hide()
        self.type_btn = PushButton("全部类型  ▾", self)
        self.type_btn.setFixedHeight(28)
        self.type_btn.setMinimumWidth(118)
        self.type_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.type_btn.setStyleSheet(
            "QPushButton{background:%s;border:1px solid %s;border-radius:9px;"
            "padding:0 12px;text-align:left;font-size:11px;color:%s;}"
            "QPushButton:hover{border-color:#C9D8FF;color:#2F6BFF;}"
            % ("#262A31" if isDarkTheme() else "#FFFFFF",
               "#34373C" if isDarkTheme() else "#E7EAF0",
               "#E5E7EB" if isDarkTheme() else "#374151"))
        self.type_btn.clicked.connect(self._show_type_menu)
        self.type_btn.hide()
        head.addWidget(self.type_btn)
        head.addSpacing(8)

        self.env_chip = QLabel("", self)
        self.env_chip.setFixedHeight(28)
        self.env_chip.setStyleSheet(
            "background:%s;border:1px solid %s;border-radius:9px;"
            "padding:0 12px;font-size:11px;color:%s;"
            % ("#262A31" if isDarkTheme() else "#FFFFFF",
               "#34373C" if isDarkTheme() else "#E7EAF0",
               "#C7CEDB" if isDarkTheme() else "#4B5563"))
        self.env_chip.hide()
        head.addWidget(self.env_chip)
        head.addSpacing(8)
        self.stats = StatsChip(self)
        head.addWidget(self.stats)
        head.addSpacing(10)
        self.hint = CaptionLabel("", self)
        self.hint.setMaximumWidth(180)
        self.hint.setToolTip("")
        self.hint.setStyleSheet(f"background:transparent;color:{'#9CA3AF' if isDarkTheme() else TEXT_SUB};")
        head.addWidget(self.hint)

        self.all_btn = PushButton("清除筛选", self)
        self.all_btn.setFixedHeight(28)
        self.all_btn.setVisible(False)
        head.addWidget(self.all_btn)

        self.online_only = PushButton("只看在线", self)
        self.online_only.setCheckable(True)
        self.online_only.setFixedHeight(28)
        self.all_btn.clicked.connect(self.showAllRequested.emit)
        self.online_only.toggled.connect(
            lambda on: self.online_only.setText("显示全部设备" if on else "只看在线"))
        head.addWidget(self.online_only)

        self.refresh_btn = PushButton("刷新", self)
        self.refresh_btn.setFixedHeight(28)
        self.refresh_btn.setMinimumWidth(72)
        head.addWidget(self.refresh_btn)
        self.hidden_btn = PushButton("已隐藏 0", self)
        self.hidden_btn.setFixedHeight(28)
        self.hidden_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hidden_btn.setToolTip("查看并恢复被隐藏的设备")
        self.hidden_btn.clicked.connect(self.hiddenRequested.emit)
        self.hidden_btn.setVisible(False)
        head.addWidget(self.hidden_btn)
        if object_name != "pageDevices":          # 工具栏只属于设备页
            self.online_only.setVisible(False)
            self.refresh_btn.setVisible(False)
            self.hidden_btn.setVisible(False)

        # 可选页头控件允许被压缩：否则窗口一窄，布局最小宽度会把整个页面
        # 顶到 875px 以上，右侧「只看在线/刷新/已隐藏」直接被挤出屏幕。
        # 隐藏/显示由 _apply_header_density 按宽度负责，窗口变宽会全部恢复。
        for _opt in (self.env_chip, self.stats, self.hint, self.record_btn,
                     self.hidden_btn, self.all_btn):
            try:
                _opt.setMinimumWidth(0)
                _opt.setSizePolicy(QSizePolicy.Policy.Ignored,
                                   QSizePolicy.Policy.Fixed)
            except Exception:
                pass

        _btn_qss = (
            "QPushButton{background:%s;border:1px solid %s;border-radius:9px;"
            "padding:0 12px;font-size:11px;color:%s;}"
            "QPushButton:hover{border-color:#C9D8FF;color:#2F6BFF;}"
            "QPushButton:checked{background:#E8EFFF;border-color:#C9D8FF;color:#2F6BFF;}"
            % ("#FFFFFF" if not isDarkTheme() else "#262A31",
               "#E7EAF0" if not isDarkTheme() else "#34373C",
               "#4B5563" if not isDarkTheme() else "#C7CEDB"))
        for _b in (self.all_btn, self.online_only, self.refresh_btn, self.hidden_btn):
            _b.setStyleSheet(_btn_qss)
        head.addSpacing(12)                              # 与计数拉开距离
        self.watermark = CaptionLabel("", self)
        self.watermark.hide()
        root.addLayout(head)

        self._chip_row = QHBoxLayout()
        self._chip_row.setSpacing(8)
        self._chip_row.setContentsMargins(24, 2, 24, 2)
        self._bucket_chips = {}
        for key, label in (("", "全部"), ("light", "灯"), ("switch", "开关"),
                           ("plug", "插座"), ("ac", "空调"),
                           ("curtain", "窗帘"), ("sensor", "传感器"),
                           ("camera", "摄像头")):
            b = PushButton(label, self)
            b.setCheckable(True)
            b.setChecked(key == "")
            b.setFixedHeight(28)
            b.setStyleSheet(
                "QPushButton{background:transparent;border:none;border-radius:14px;"
                "padding:0 14px;font-size:11.5px;color:#6B7280;}"
                "QPushButton:hover{background:#F2F4F7;color:#111827;}"
                "QPushButton:checked{background:#2F6BFF;color:#FFFFFF;}")
            b.clicked.connect(lambda _=False, k=key: self.bucketFilterChanged.emit(k))
            self._chip_row.addWidget(b)
            self._bucket_chips[key] = b
        self.more_btn = PushButton("更多", self)
        self.more_btn.setCheckable(False)
        self.more_btn.setFixedHeight(28)
        self.more_btn.setStyleSheet(
            "QPushButton{background:transparent;border:none;border-radius:14px;"
            "padding:0 14px;font-size:11.5px;color:#6B7280;}"
            "QPushButton:hover{background:#F2F4F7;color:#111827;}")
        self.more_btn.clicked.connect(self._show_more_buckets)
        self._chip_row.addWidget(self.more_btn)
        self.more_btn.hide()
        self._chip_row.addStretch(1)
        root.addLayout(self._chip_row)
        self._pinned_rooms = set()
        self._hidden_rooms = set()
        self._room_holder = QWidget(self)
        self._room_row = QHBoxLayout(self._room_holder)
        self._room_row.setSpacing(8)
        self._room_row.setContentsMargins(24, 0, 24, 2)
        self._room_lbl = CaptionLabel("", self)
        self._room_lbl.hide()
        self._room_row.addStretch(1)
        self.room_scroll = QScrollArea(self)
        self.room_scroll.setWidgetResizable(False)
        self.room_scroll.setFixedHeight(38)
        self.room_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.room_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.room_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.room_scroll.setStyleSheet(
            "QScrollArea{background:transparent;border:none;}"
            "QScrollBar:horizontal{height:4px;background:transparent;}"
            "QScrollBar::handle:horizontal{background:#D8DEE8;border-radius:2px;min-width:36px;}"
            "QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0;}")
        self.room_scroll.viewport().setStyleSheet("background:transparent;")
        self.room_scroll.setWidget(self._room_holder)
        root.addWidget(self.room_scroll)

        self._room_flow = None
        # 分类胶囊只属于设备页，房间/智能/类型页不显示
        if self.objectName() != "pageDevices":
            self.room_combo.hide()
            self._room_lbl.hide()
            self.type_combo.hide()
            self.type_btn.hide()
            for _b in self._bucket_chips.values():
                _b.hide()
            self.more_btn.hide()

        _accent = "#60A5FA" if isDarkTheme() else "#1D4ED8"
        try:
            import api as _A
            _dots_on = bool((_A.load_cfg().get("personalization") or {}).get("dots", False))
        except Exception:
            _dots_on = False
        body = _AuroraBody(self, bg, _accent, fast=(object_name == "pageDevices"),
                           dots=_dots_on)
        self.body = body
        body_box = QVBoxLayout(body)
        body_box.setContentsMargins(0, 0, 0, 0)
        body_box.setSpacing(0)

        self.flow_host = _DropHost(body)
        self.flow_host.setStyleSheet("background:transparent;")
        self.flow = SimpleFlow(self.flow_host, gap=12, margins=(20, 10, 20, 84))
        self.flow.setSpacing(16)                 # 卡片间距 16
        self.flow.setContentsMargins(24, 12, 24, 12)
        def _on_drop(did, local_pos):
            if getattr(self, "_swapping", False):
                return                       # 动画中不接受新的拖放
            global_pos = self.flow_host.mapToGlobal(local_pos)
            cards = self.cards()
            best, best_d = None, 1e9
            for c in cards:
                if str(c.did) == str(did):
                    continue
                gp = self.flow_host.mapToGlobal(c.geometry().center())
                d = abs(gp.x() - global_pos.x()) * 0.6 + abs(gp.y() - global_pos.y())
                if d < best_d:
                    best, best_d = str(c.did), d
            if best:
                self.dragDropped.emit(str(did), best)
        self.flow_host.dropped = _on_drop
        self.flow_host.setAcceptDrops(True)
        body_box.addWidget(self.flow_host, 1)

        self.empty = EmptyState(body)
        self.empty.setVisible(False)
        body_box.addWidget(self.empty, 1)
        # 原生 QScrollArea：不用 qfluentwidgets 的 SmoothScrollDelegate
        # （它会接管滚轮、每格滚动跑动画，是"卡成 PPT"的元凶）
        scroll = QScrollArea(self)
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        self._edge_blur = None
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            f"QScrollArea{{background:transparent;border:none;}}"
            f"QScrollBar:vertical{{background:transparent;width:10px;margin:2px;}}"
            f"QScrollBar::handle:vertical{{background:#C9CFD8;border-radius:4px;min-height:36px;}}"
            f"QScrollBar::handle:vertical:hover{{background:#9AA3B0;}}"
            f"QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{{height:0;}}"
            f"QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{{background:transparent;}}")
        scroll.viewport().setStyleSheet(f"background:{bg};")
        self.scroll = scroll
        self._install_zoom()
        # 页脚小游戏区（独立一行，不覆盖卡片）
        self.dock_host = QWidget(self)
        self.dock_host.setFixedHeight(112)
        self.dock_host.setStyleSheet("background:transparent;")
        _dl = QHBoxLayout(self.dock_host)
        _dl.setContentsMargins(24, 4, 24, 12)
        _dl.addStretch(1)
        try:
            from minigame import FillerBox
            card = QFrame(self.dock_host)
            card.setObjectName("miniDock")
            card.setFixedSize(438, 100)
            card.setStyleSheet(
                "#miniDock{background:#FFFFFF;border:1px solid #EEF1F5;"
                "border-radius:14px;}")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(4, 4, 4, 4)
            self._dock = FillerBox(card)
            self._dock.setFixedSize(430, 92)
            cl.addWidget(self._dock)
            _dl.addWidget(card, 0, Qt.AlignmentFlag.AlignRight)
        except Exception:
            self._dock = None
        self.dock_host.hide()
        # 不启用 QScroller：它会拦截鼠标左键拖拽，和卡片拖拽排序冲突
        # 滚轮/滚动条用 Qt 原生行为，最跟手
        # 滚动防抖：每像素不发信号，停 120ms 才通知一次（关闭弹窗用）
        # 加载遮罩（盖在滚动区上，解决重开页面白屏）
        self.loading = LoadingOverlay(scroll.viewport())
        # 硬超时：任何时候显示遮罩，最多 1.2 秒自动撤（防"一直转圈"）
        self._load_guard = QTimer(self)
        self._load_guard.setSingleShot(True)
        self._load_guard.timeout.connect(self.set_loading_false)
        # 宽度轮询兜底：窗口尺寸变化没触发 resizeEvent 时也能跟上
        self._last_w = 0
        self._watch_w = QTimer(self)
        self._watch_w.setInterval(650)
        self._watch_w.timeout.connect(self._check_width)
        self._watch_w.start()

        self._scroll_debounce = QTimer(self)
        self._scroll_debounce.setSingleShot(True)
        self._scroll_debounce.setInterval(120)
        self._scroll_debounce.timeout.connect(self.scrollStarted.emit)
        self._fast_scroll = False
        self._floats = []
        try:
            self._ctx_widgets = [scroll.viewport(), body,
                                 getattr(self, "flow_host", None)]
            for _w in self._ctx_widgets:
                if _w is not None:
                    _w.installEventFilter(self)
                    _w.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                    _w.customContextMenuRequested.connect(
                        lambda pos, _src=_w: self._on_ctx_menu(_src, pos))
        except Exception:
            self._ctx_widgets = []
        self._fast_timer = QTimer(self)
        self._fast_timer.setSingleShot(True)
        self._fast_timer.setInterval(260)
        self._fast_timer.timeout.connect(lambda: setattr(self, "_fast_scroll", False))
        try:
            scroll.verticalScrollBar().valueChanged.connect(self._on_scroll_value)
        except Exception:
            log.debug("滚动信号连接失败")
        root.addWidget(scroll, 1)
        root.addWidget(self.dock_host, 0)

    # ================= 拖拽换位：冻结布局 + 并行动画 =================
    def swap_cards_animated(self, card_a, card_b, on_commit=None):
        """两张卡片平滑换位，全程不打扰其它卡片。

        之前用 takeAt 从布局摘掉会立刻触发 FlowLayout 重排，
        导致后面所有卡片瞬间位移（看起来就是"不连贯 + 闪一下"）。

        现在改为：临时冻结布局（setGeometry 变空操作），
        动画期间只有这两张卡在动，结束后交换它们在 _items 里的顺序，
        再解冻并只重排一次 —— 终点正好等于新槽位，不会有任何跳变。
        """
        if getattr(self, "_swapping", False):
            return False
        if card_a is None or card_b is None or card_a is card_b:
            return False
        flow = self.flow
        try:
            items = flow._items
            ia = next(i for i, it in enumerate(items) if it.widget() is card_a)
            ib = next(i for i, it in enumerate(items) if it.widget() is card_b)
        except (AttributeError, StopIteration):
            return False

        self._swapping = True
        import time as _t
        self._swap_ts = _t.time()
        for c in (card_a, card_b):
            c._no_click = True          # 只挡点击，不改外观（用 _busy 会让开关变灰闪一下）
            c._no_click_ts = __import__("time").time()

        ga, gb = card_a.geometry(), card_b.geometry()

        # 1) 冻结布局：这期间谁都不许动
        real_set_geom = flow.setGeometry
        frozen_rect = flow.geometry()

        def _frozen(_rect):
            return
        try:
            flow.setGeometry = _frozen
        except Exception:
            pass

        # 2) 并行动画（A→B 槽位，B→A 槽位）
        group = QParallelAnimationGroup(self)
        for w, g0, g1 in ((card_a, ga, gb), (card_b, gb, ga)):
            anim = QPropertyAnimation(w, b"geometry", self)
            anim.setDuration(320)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(g0)
            anim.setEndValue(g1)
            group.addAnimation(anim)
        card_a.raise_()
        card_b.raise_()

        def _finished():
            self._swapping = False
            try:
                from PySide6.QtCore import QTimer as _T
                _T.singleShot(40, self._place_filler)
                _T.singleShot(260, self._place_filler)
            except Exception:
                pass
            try:
                # 3) 交换它们在布局里的顺序（纯列表操作，不触发重排）
                items[ia], items[ib] = items[ib], items[ia]
            except Exception:
                log.exception("交换布局顺序失败")
            # 4) 解冻 + 只重排一次：终点与新槽位一致，视觉无跳变
            try:
                flow.setGeometry = real_set_geom
                flow.setGeometry(frozen_rect)
                flow.invalidate()
                self.flow_host.update()
            except Exception:
                log.exception("解冻布局失败")
            for c in (card_a, card_b):
                c._no_click = False
            self._swapping = False
            if on_commit:
                try:
                    on_commit()
                except Exception:
                    log.exception("换位提交失败")
            group.deleteLater()

        group.finished.connect(_finished)
        self._swap_group = group
        group.start()
        return True

    def is_swapping(self):
        if not getattr(self, "_swapping", False):
            return False
        import time as _t
        if _t.time() - getattr(self, "_swap_ts", 0) > 1.5:
            # 动画被打断（切页/最小化/异常）→ 自动解除，否则之后所有拖拽都被吞
            log.warning("换位动画超时，自动解除锁")
            self._swapping = False
            return False
        return True

    def showEvent(self, e):
        super().showEvent(e)
        try:
            if self._watch_w is not None and not self._watch_w.isActive():
                self._watch_w.start()
        except Exception:
            pass
        from PySide6.QtCore import QTimer as _T
        _T.singleShot(320, self.restore_floats)
        _T.singleShot(40, self._intro_cards)
        try:
            self._resize_freeze = False
            self.scroll.viewport().setUpdatesEnabled(True)
        except Exception:
            pass
        try:
            _T.singleShot(0, self._force_flow)
            _T.singleShot(120, self._force_flow)
        except Exception:
            pass

    def hideEvent(self, e):
        # 隐藏的页面不再需要 650ms 的宽度轮询；切回来时 showEvent 再启动。
        try:
            if self._watch_w is not None:
                self._watch_w.stop()
        except Exception:
            pass
        super().hideEvent(e)

    def play_intro(self):
        from PySide6.QtCore import QTimer as _T
        _T.singleShot(30, self._intro_cards)

    def _intro_cards(self):
        # 不再给场景卡套 QGraphicsOpacityEffect：离屏半透明渲染会让中文发糊，
        # 主题重建/切页时动画未完成还会留下半透明残影。
        self._intro_done = True

    def resizeEvent(self, e):
        super().resizeEvent(e)
        try:
            self._apply_header_density()
            self.loading.setGeometry(self.scroll.viewport().rect())
            self._layout_fade()
            try:
                from PySide6.QtCore import QTimer as _T
                _T.singleShot(0, self._fit_room_scroll)
            except Exception:
                pass
            # 窗口尺寸变化 → 60ms 防抖后重排（拖拽缩放时既跟手又不卡）
            if not getattr(self, "_resize_freeze", False):
                self._resize_freeze = True
                try:
                    self.scroll.viewport().setUpdatesEnabled(False)
                except Exception:
                    pass
            if getattr(self, "_reflow_timer", None) is None:
                from PySide6.QtCore import QTimer as _T
                self._reflow_timer = _T(self)
                self._reflow_timer.setSingleShot(True)
                self._reflow_timer.timeout.connect(self._after_resize)
            self._reflow_timer.start(150)
        except Exception:
            pass

    def _apply_header_density(self):
        """窄窗口时按优先级收起页头次要信息，避免筛选按钮被挤出屏幕。

        宽度足够时全部恢复；文字始终保留在属性里，不会因为临时隐藏而丢失筛选状态。
        """
        try:
            w = int(self.width())
            self.hint.setVisible(bool((self.hint.text() or "").strip()) and w >= 1040)
            self.env_chip.setVisible(bool((self.env_chip.text() or "").strip()) and w >= 800)
            self.record_btn.setVisible(self.objectName() == "pageDevices" and w >= 690)
            self.stats.setVisible(w >= 680)
        except Exception:
            pass

    def _after_resize(self):
        self._resize_freeze = False
        try:
            self.scroll.viewport().setUpdatesEnabled(True)
            self.scroll.viewport().update()
        except Exception:
            pass
        self._force_flow()

    def _find_gap(self):
        """找空白区；同一行相邻的空档合并成一条（长卡片用）"""
        try:
            items = [it.widget() for it in self.flow._items if it.widget()]
            rects = [(w.x(), w.y(), w.width(), w.height()) for w in items
                     if w.isVisible() and w.width() > 50]
            if len(rects) < 3:
                return None
            rows = []
            for r in sorted(rects, key=lambda t: t[1]):
                if rows and abs(r[1] - rows[-1][0][1]) <= 10:
                    rows[-1].append(r)
                else:
                    rows.append([r])
            cands = []
            for row in rows:
                row_h = max(r[3] for r in row)
                for x, y, w, h in row:
                    free_h = row_h - h - 8
                    if free_h < 56 or w < 180:
                        continue
                    fx, fy, fw, fh = x + 4, y + h + 4, w - 8, free_h
                    blocked = False
                    for rx, ry, rw, rh in rects:
                        if (rx, ry) == (x, y):
                            continue
                        if (rx < fx + fw and fx < rx + rw
                                and ry < fy + fh and fy < ry + rh):
                            blocked = True
                            break
                    if blocked:
                        continue
                    cands.append([fx, fy, fw, fh])
            if not cands:
                return None
            # 合并同一行、x 相接的空档 → 长条
            cands.sort(key=lambda c: (c[1], c[0]))
            merged = []
            for c in cands:
                if (merged and abs(c[1] - merged[-1][1]) <= 6
                        and c[0] - (merged[-1][0] + merged[-1][2]) <= 24):
                    right = max(merged[-1][0] + merged[-1][2], c[0] + c[2])
                    merged[-1][2] = right - merged[-1][0]
                    merged[-1][3] = max(merged[-1][3], c[3])
                else:
                    merged.append(list(c))
            merged.sort(key=lambda c: c[2] * c[3], reverse=True)
            return merged
        except Exception:
            log.debug("找空档失败")
            return None

    def _fade(self, w, show, then_hide=None):
        """小游戏卡的淡入淡出（只作用于它自己，不碰卡片）"""
        try:
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            from PySide6.QtCore import QPropertyAnimation, QEasingCurve, QAbstractAnimation
            old = getattr(w, "_fade_anim", None)
            if old is not None:
                try:
                    same_dir = getattr(w, "_fade_dir", None) == bool(show)
                    if old.state() == QAbstractAnimation.State.Running and same_dir:
                        return
                    if old.state() == QAbstractAnimation.State.Running:
                        old.stop()
                except Exception:
                    pass
            w._fade_dir = bool(show)
            eff = QGraphicsOpacityEffect(w)
            eff.setOpacity(0.0 if show else 1.0)
            w.setGraphicsEffect(eff)
            a = QPropertyAnimation(eff, b"opacity", w)
            a.setDuration(200)
            a.setStartValue(0.0 if show else 1.0)
            a.setEndValue(1.0 if show else 0.0)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            if show:
                w.show()
            else:
                a.finished.connect(w.hide)
            a.finished.connect(lambda: w.setGraphicsEffect(None))
            w._fade_anim = a
            a.start()
        except Exception:
            if show:
                w.show()
            else:
                w.hide()

    def ensure_filler_ok(self):
        """布局稳定后检查一次：填坑卡只要压到任何卡片就隐藏（不递归、不再放）"""
        try:
            w = getattr(self, "_pill", None)
            if w is None or not w.isVisible():
                return
            for c in self.cards():
                if w.geometry().intersects(c.geometry()):
                    self._fade(w, show=False)
                    return
        except Exception:
            pass

    def _verify_fillers(self, tries=3):
        """布局稳定后再校验一次：填坑卡绝不能压在卡片上"""
        try:
            cards = self.cards()
            bad = []
            for w in (getattr(self, "_pill", None), getattr(self, "_pill2", None)):
                if w is None or not w.isVisible():
                    continue
                for c in cards:
                    if w.geometry().intersects(c.geometry()):
                        bad.append(w)
                        break
            if bad:
                if tries > 0:
                    from PySide6.QtCore import QTimer as _T
                    _T.singleShot(200, lambda: self._verify_fillers(tries - 1))
                else:
                    for w in bad:
                        self._fade(w, show=False)
                self._place_filler()
        except Exception:
            pass

    def _ask_end_game_mode(self):
        if getattr(self, "_ask_open", False):
            return
        self._ask_open = True
        try:
            dlg = EndGameModeDialog(self.window())
            self._mode_dlg = dlg
            dlg.setModal(True)
            dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            dlg.finished.connect(lambda _=0, d=dlg: self._on_mode_done(d))
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
        except Exception:
            self._ask_open = False
            log.exception("小游戏模式选择失败")

    def _on_mode_done(self, dlg):
        try:
            mode = getattr(dlg, "mode", None)
            if mode:
                self._end_game_mode = mode
                if getattr(dlg, "remember", False):
                    import api as A
                    cfg = A.load_cfg(); cfg["end_game_mode"] = mode; A.save_cfg(cfg)
                self.add_end_game(mode)
        except Exception:
            log.debug("保存小游戏模式失败", exc_info=True)
        finally:
            self._ask_open = False

    def add_end_game(self, mode="float"):
        """mode: float=悬浮卡片；pin=固定进列表"""
        try:
            if getattr(self, "_end_game", None) is not None:
                return
            if not mode:
                dlg = EndGameModeDialog(self.window())
                self._mode_dlg = dlg
                dlg.finished.connect(lambda _=0, d=dlg: self._on_mode_done(d))
                dlg.show(); dlg.raise_(); dlg.activateWindow()
                return
            if mode == "pin":
                from minigame import FillerBox
                g = FillerBox(self.flow_host, variant="game")
                g.setFixedSize(260, 104)
                self.flow.addWidget(g)
                self._end_game = g
                self._wire_filler_menu(g)
                self.enable_end_game(g)
                self._force_flow()
                return
            from floating_game import FloatingGame
            w = FloatingGame("game", self, QPoint(0, 0))
            w.move(max(20, self.width() - 280), max(20, self.height() - 130))
            w.show(); w.raise_()
            self._floats.append(w)
            self._end_game = w
        except Exception:
            log.debug("末尾悬浮小游戏失败", exc_info=True)

    def pin_float(self, w):
        """把悬浮小卡片固定到列表：之后可与设备卡换位置"""
        try:
            import api as A
            cfg = A.load_cfg(); cfg["end_game_mode"] = "pin"; A.save_cfg(cfg)
        except Exception:
            pass
        try:
            inner = w.inner
            w.hide(); w.setParent(None); w.deleteLater()
            if w in self._floats:
                self._floats.remove(w)
            inner.setParent(self.flow_host)
            inner.setFixedSize(260, 104)
            self.flow.addWidget(inner)
            self._end_game = inner
            try: inner._pinned_variant = getattr(w, "variant", "game")
            except Exception: pass
            self._wire_filler_menu(inner)
            self.enable_end_game(inner)
            self._force_flow()
        except Exception:
            log.debug("固定小卡片失败", exc_info=True)

    def unpin_end_game(self, w):
        """列表里的小游戏改回悬浮卡片"""
        try:
            import api as A
            cfg = A.load_cfg(); cfg["end_game_mode"] = "float"; A.save_cfg(cfg)
        except Exception:
            pass
        try:
            pos = w.mapToGlobal(QPoint(0, 0))
            w.hide(); w.setParent(None); w.deleteLater()
            from floating_game import FloatingGame
            f = FloatingGame(str(getattr(w, "_pinned_variant", "game")), self,
                             self.mapFromGlobal(pos))
            f.show(); f.raise_()
            self._floats.append(f)
            self._end_game = f
        except Exception:
            log.debug("取消固定失败", exc_info=True)

    def enable_end_game(self, widget):
        try:
            if getattr(widget, "_end_drag", None) is not None:
                return
            widget._end_drag = _EndGameDrag(widget, self)
        except Exception:
            log.debug("末尾小游戏拖拽安装失败", exc_info=True)

    def _hide_fillers(self):
        for w in (getattr(self, "_pill", None), getattr(self, "_pill2", None)):
            if w is not None and w.isVisible():
                w.hide()

    def begin_drag(self):
        """开始拖卡片：小游戏立即消失（不补间）"""
        if getattr(self, "_applying", False):
            return                      # 正在重建卡片：拒绝拖拽，避免半成品状态下重排
        try:
            if getattr(self, "loading", None) is not None and self.loading.isVisible():
                return                  # 还在加载：别拖
        except Exception:
            pass
        self._dragging = True
        try:
            if getattr(self, "_reflow_timer", None) is not None:
                self._reflow_timer.stop()
        except Exception:
            pass
        # 淡出消失（不是瞬间 hide）
        try:
            if getattr(self, "_pill", None) is not None and self._pill.isVisible():
                self._fade(self._pill, show=False, then_hide=True)
        except Exception:
            pass
        try:
            from PySide6.QtCore import QTimer as _T
            # 兜底：拖动被系统打断（切窗/重进软件）时，10 秒后自动复位
            if getattr(self, "_drag_watch", None) is None:
                self._drag_watch = _T(self)
                self._drag_watch.setSingleShot(True)
                self._drag_watch.timeout.connect(self.end_drag)
            self._drag_watch.start(10000)
        except Exception:
            pass

    def end_drag(self):
        """放下卡片：立即把长卡片放回空档（多帧重试，等换位动画收尾）"""
        self._dragging = False
        for delay in (0, 80, 200, 400):
            try:
                from PySide6.QtCore import QTimer as _T
                _T.singleShot(delay, self._place_filler)
            except Exception:
                break
        try:
            if getattr(self, "_drag_watch", None) is not None:
                self._drag_watch.stop()
        except Exception:
            pass
        self._place_filler(animate=False)


    def _gaps_simple(self):
        """按卡片实际几何算空档：行内短卡下方的空白 + 行尾空白"""
        try:
            cards = [(c.x(), c.y(), c.width(), c.height()) for c in self.cards()
                     if c.isVisible()]
            if not cards:
                log.debug("空档：没有卡片")
                return []
            if len(cards) and not getattr(self, "_gap_logged", False):
                self._gap_logged = True
                log.info("空档：卡片 %d 张 W=%d 示例=%r",
                         len(cards), self.flow_host.width(), cards[:3])
            rows = {}
            for x, y, w, h in cards:
                key = None
                for k in rows:
                    if abs(k - y) <= 6:
                        key = k
                        break
                rows.setdefault(key if key is not None else y, []).append((x, y, w, h))
            W = self.flow_host.width()
            gaps = []
            for top, items in sorted(rows.items()):
                bottom = max(y + h for _x, y, _w, h in items)
                items = sorted(items, key=lambda t: t[0])
                cursor = 24
                for x, y, w, h in items:
                    if x > cursor + 8:
                        gaps.append((cursor, top, x - cursor, bottom - top))
                    cursor = max(cursor, x + w)
                    if y + h < bottom - 8:
                        gaps.append((x, y + h, w, bottom - (y + h)))
                if cursor < W - 24 - 8:
                    gaps.append((cursor, top, W - 24 - cursor, bottom - top))
            # 同一行里水平相邻的空档合并成一整条（大卡在边上时只留一个长条）
            merged = []
            for g in sorted(gaps, key=lambda t: (t[1], t[0])):
                if merged:
                    last = merged[-1]
                    same_row = abs(g[1] - last[1]) <= 2 and abs(g[3] - last[3]) <= 6
                    # 卡片之间本身有 16px 间距，空档边界会相差 2 倍间距，给到 48
                    touching = abs(g[0] - (last[0] + last[2])) <= 48
                    if same_row and touching:
                        merged[-1] = (last[0], last[1],
                                      g[0] + g[2] - last[0], max(last[3], g[3]))
                        continue
                merged.append(tuple(g))
            out = [g for g in merged if g[2] >= 200 and g[3] >= 60]
            out.sort(key=lambda g: (g[1], g[0]))
            return out
        except Exception:
            return []

    def _place_filler(self, animate=True):
        """把猜拳/骰子卡放进布局空档：一条空档放一张（拉满），两块分开的空档放两张"""
        try:
            if self.objectName() == "pageDevices":
                return
            from minigame import FillerBox
            from PySide6.QtCore import QPropertyAnimation, QEasingCurve
            for name, variant in (("_pill", "game"), ("_pill2", "clock")):
                if getattr(self, name, None) is None:
                    w = FillerBox(self.flow_host, variant=variant)
                    w.hide()
                    self._wire_filler_menu(w)
                    setattr(self, name, w)
            if getattr(self, "_dragging", False) or getattr(self, "is_swapping", lambda: False)():
                self._hide_fillers()
                return
            if len([c for c in self.cards() if c.isVisible()]) < 6:
                self._hide_fillers()
                return
            gaps = self._gaps_simple()
            log.debug("填坑空档 %d", len(gaps))
            if not gaps:
                self._hide_fillers()
                return
            for idx, widget in enumerate((self._pill, self._pill2)):
                if idx >= len(gaps):
                    widget.hide()
                    continue
                x, y, w, h = gaps[idx][:4]
                target = QRect(x, y, max(240, w), max(64, h))
                if any(target.intersects(c.geometry()) for c in self.cards()):
                    widget.hide()
                    continue
                if not widget.isVisible() or not animate:
                    widget.setGeometry(target)
                    widget.show()
                    try:
                        widget.setWindowOpacity(1.0)
                    except Exception:
                        pass
                else:
                    anim = QPropertyAnimation(widget, b"geometry", self)
                    anim.setDuration(240)
                    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                    anim.setStartValue(widget.geometry())
                    anim.setEndValue(target)
                    anim.start()
                    widget._move_anim = anim
                widget.raise_()
        except Exception:
            log.exception("填坑失败")

    def _hit_filler(self, pos):
        w = self.scroll.viewport().childAt(pos)
        while w is not None:
            if type(w).__name__ == "FillerBox":
                return w
            w = w.parent()
        return None

    def _on_ctx_menu(self, src, pos):
        gp = src.mapToGlobal(pos)
        vp = self.scroll.viewport().mapFromGlobal(gp)
        filler = self._hit_filler(vp)
        if filler is not None:
            self._simple_filler_menu(filler, gp)
            return
        if not self._hit_card(vp):
            self._float_menu(gp)

    def _simple_filler_menu(self, filler, gp):
        import app_menu
        menu = app_menu.menu(self)
        if getattr(self, "_end_game", None) is filler:
            menu.addAction("取消固定（改回悬浮）",
                           lambda: self.unpin_end_game(filler))
            menu.addSeparator()
        menu.addAction("删除小部件", lambda: self._remove_filler(filler))
        menu.addSeparator()
        menu.addAction("添加其他小部件…", lambda: self._float_menu(gp))
        menu.exec(gp)

    def _remove_filler(self, filler):
        try:
            if getattr(self, "_end_game", None) is filler:
                self._end_game = None
            if getattr(self, "_pill", None) is filler:
                self._pill = None
            if getattr(self, "_pill2", None) is filler:
                self._pill2 = None
            filler.hide()
            filler.setParent(None)
            filler.deleteLater()
        except Exception:
            pass

    def _float_menu(self, global_pos):
        import app_menu
        menu = app_menu.menu(self)
        for _label, _kind in (("猜拳 / 骰子（自动轮播）", "game"), ("语录 / 轮播", "quote"),
                              ("电子时钟", "digital"), ("设备概览", "status"), ("番茄钟", "pomodoro"),
                              ("计数器", "counter"), ("便签", "note")):
            if _kind == "game":
                menu.addAction("添加" + _label,
                               lambda _=False: self._add_game(global_pos))
            else:
                menu.addAction("添加" + _label,
                               lambda _=False, k=_kind: self._add_float(k, global_pos))
        menu.addSeparator()
        menu.addAction("清空所有小部件", self._clear_floats)
        menu.exec(global_pos)

    def _add_game(self, global_pos):
        """新增猜拳/骰子：跟随用户选的固定/悬浮布局"""
        try:
            import api as A
            mode = str(A.load_cfg().get("end_game_mode") or "")
            if not mode:
                mode = getattr(self, "_end_game_mode", "")
            if not mode:
                dlg = EndGameModeDialog(self.window())
                self._mode_dlg = dlg
                dlg.finished.connect(lambda _=0, d=dlg: self._on_mode_done(d))
                dlg.show(); dlg.raise_(); dlg.activateWindow()
                return
            if mode == "pin":
                from minigame import FillerBox
                g = FillerBox(self.flow_host, variant="game")
                g.setFixedSize(260, 104)
                self.flow.addWidget(g)
                self._end_game = g
                self._wire_filler_menu(g)
                self.enable_end_game(g)
                self._force_flow()
                return
        except Exception:
            pass
        self._add_float("game", global_pos)

    def _add_float(self, variant, global_pos):
        try:
            from floating_game import FloatingGame
            pt = self.mapFromGlobal(global_pos)
            w = FloatingGame(variant, self, pt)
            w.move(max(10, min(pt.x() - 30, self.width() - 270)),
                   max(10, min(pt.y() - 20, self.height() - 114)))
            w.show(); w.raise_()
            self._floats.append(w)
            self.save_float_positions()
        except Exception:
            log.debug("添加小部件失败", exc_info=True)

    def _home_end_game(self):
        w = getattr(self, "_end_game", None)
        if w is None or getattr(w, "_user_moved", False):
            return
        try:
            if type(w).__name__ != "FloatingGame":
                return
            vp = self.scroll.viewport()
            x = max(18, vp.width() - w.width() - 26)
            y = max(18, vp.height() - w.height() - 96)
            w.move(self.mapFromGlobal(vp.mapToGlobal(QPoint(x, y))))
        except Exception:
            pass

    def _raise_floats(self):
        for w in getattr(self, "_floats", []) or []:
            try:
                w.raise_()
            except Exception:
                pass

    def save_float_positions(self):
        try:
            import api as A
            cfg = A.load_cfg()
            page = self.objectName()
            out = [x for x in (cfg.get("float_widgets") or [])
                   if isinstance(x, dict) and x.get("page") != page]
            for w in getattr(self, "_floats", []) or []:
                if type(w).__name__ != "FloatingGame":
                    continue
                out.append({"page": page, "variant": getattr(w, "variant", "game"),
                            "x": int(w.x()), "y": int(w.y())})
            cfg["float_widgets"] = out
            A.save_cfg(cfg)
        except Exception:
            pass

    def restore_floats(self):
        if getattr(self, "_floats_restored", False) or getattr(self, "_floats", None):
            return
        self._floats_restored = True
        try:
            import api as A
            from floating_game import FloatingGame
            page = self.objectName()
            for rec in A.load_cfg().get("float_widgets") or []:
                if not isinstance(rec, dict) or rec.get("page") != page:
                    continue
                w = FloatingGame(str(rec.get("variant") or "game"), self,
                                 QPoint(int(rec.get("x", 40)), int(rec.get("y", 40))))
                w._user_moved = True
                w.move(max(10, min(int(rec.get("x", 40)), self.width() - 270)),
                       max(10, min(int(rec.get("y", 40)), self.height() - 114)))
                w.show(); w.raise_()
                self._floats.append(w)
        except Exception:
            pass

    def remove_float(self, w):
        try:
            if w in self._floats:
                self._floats.remove(w)
        except Exception:
            pass
        try:
            w.hide(); w.setParent(None); w.deleteLater()
        except Exception:
            pass
        self.save_float_positions()

    def _wire_filler_menu(self, filler):
        try:
            if getattr(filler, "_filler_menu_wired", False):
                return
            filler._filler_menu_wired = True
            filler._grid_page = self
            targets = [filler] + list(filler.findChildren(QWidget))
            for w in targets:
                try:
                    w.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                    w.customContextMenuRequested.connect(
                        lambda pos, f=filler, ww=w: self._simple_filler_menu(
                            f, ww.mapToGlobal(pos)))
                except Exception:
                    pass
        except Exception:
            pass

    def clear_all_floats(self, notify=True):
        for w in list(getattr(self, "_floats", []) or []):
            try:
                w.hide(); w.setParent(None); w.deleteLater()
            except Exception:
                pass
        self._floats = []
        for name in ("_end_game", "_pill", "_pill2"):
            w = getattr(self, name, None)
            if w is not None:
                try:
                    w.hide(); w.setParent(None); w.deleteLater()
                except Exception:
                    pass
                setattr(self, name, None)
        try:
            import api as A
            cfg = A.load_cfg(); cfg["end_game_mode"] = ""; A.save_cfg(cfg)
        except Exception:
            pass
        try:
            self.save_float_positions()
        except Exception:
            pass
        if notify:
            self.floatsCleared.emit()

    def _clear_floats(self):
        self.clear_all_floats(True)

    def _hit_card(self, pos):
        w = self.scroll.viewport().childAt(pos)
        while w is not None:
            if type(w).__name__ in ("DeviceCard", "GroupCard", "SceneCard",
                                    "RoomCard", "CardWidget"):
                return True
            w = w.parent()
        return False

    def _blur_prepare(self):
        """截图前清掉悬停/光晕，避免把蓝圈定格进毛玻璃"""
        self._fast_scroll = True
        for c in self.cards():
            try:
                c._hover = False
                c._hov = 0.0
                c.repaint()
            except Exception:
                pass

    def _on_scroll_value(self, *_):
        # 滚动期间禁掉卡片悬停光晕动画，减少整卡重绘
        self._fast_scroll = True
        self._fast_timer.start(260)
        self._scroll_debounce.start()
        self._raise_floats()

    def _check_width(self):
        try:
            w = self.scroll.viewport().width()
            if w > 80 and abs(w - self._last_w) > 4:
                self._last_w = w
                self._force_flow()
        except Exception:
            pass

    def _force_flow(self):
        """按当前视口宽度重排；窗口缩放时也要立刻跟着变"""
        self._raise_floats()
        self._home_end_game()
        try:
            self.restore_floats()
        except Exception:
            pass
        try:
            w = self.scroll.viewport().width()
            if w < 80:
                return
            # 关键：不要锁最小宽度，否则窗口缩小时卡片还按旧宽度排 → 叠在一起
            self.flow_host.setMinimumWidth(0)
            h = self.flow.heightForWidth(w)
            if h is None or h <= 0:
                h = self.flow_host.height()
            self.flow_host.setMinimumHeight(max(10, h))
            try:
                self.body.setMinimumHeight(max(10, h) + 20)
            except Exception:
                pass
            self.flow.setGeometry(QRect(0, 0, w, max(10, h)))
            self.flow.invalidate()
            self.flow.activate()
            self._place_filler()          # 布局刚算完，立即放一次（最可靠）
            from PySide6.QtCore import QTimer as _T
            # 排版可能晚一两帧才稳定，多试几次确保小游戏卡能落位
            _T.singleShot(30, self._place_filler)
            _T.singleShot(140, self._place_filler)
            _T.singleShot(360, self._place_filler)
        except Exception:
            log.debug("强制排版失败")

    def set_refreshing(self, busy):
        """刷新中：按钮显示「刷新中…」且不可点；不碰页头统计"""
        try:
            from qfluentwidgets import FluentIcon
            self.refresh_btn.setEnabled(not busy)
            self.refresh_btn.setText("刷新中…" if busy else "刷新")
            self.refresh_btn.setIcon(QIcon())   # 只用文字，彻底避免图标压字
            self.refresh_btn.setMinimumWidth(86 if busy else 72)
        except Exception:
            pass

    def set_loading_false(self):
        try:
            self.loading.hide_overlay()
        except Exception:
            pass

    def set_hidden_count(self, n: int):
        try:
            n = max(0, int(n))
            self.hidden_btn.setText("已隐藏 %d" % n)
            self.hidden_btn.setVisible(n > 0 and self.objectName() == "pageDevices")
            self._apply_header_density()
        except Exception:
            pass

    def set_loading(self, on: bool):
        """显示/隐藏加载动画；显示时挂一个 1.2s 兜底定时器"""
        try:
            if on:
                self.loading.setGeometry(self.scroll.viewport().rect())
                self._layout_fade()
                self.loading.show_overlay()
                self._load_guard.start(1200)
            else:
                self._load_guard.stop()
                self.loading.hide_overlay()
        except Exception:
            log.debug("加载遮罩切换失败")

    def _relayout_page(self, pg):
        try:
            w = pg.scroll.viewport().width() if hasattr(pg, "scroll") else pg.flow_host.width()
            if w > 100:
                pg.flow_host.setMinimumWidth(w)
                pg.flow.setGeometry(QRect(0, 0, w, pg.flow_host.height()))
                pg.flow.invalidate()
                pg.flow_host.update()
        except Exception:
            log.debug("重排失败")

    def card_at_global(self, gpos):
        """全局坐标下命中的卡片：从鼠标下的控件往上找（比坐标换算可靠）"""
        try:
            from PySide6.QtWidgets import QApplication
            w = QApplication.widgetAt(gpos)
            while w is not None:
                if hasattr(w, "did") and hasattr(w, "caps"):
                    return w
                w = w.parentWidget()
        except Exception:
            pass
        # 兜底：坐标换算
        try:
            for c in self.cards():
                if c.rect().contains(c.mapFromGlobal(gpos)):
                    return c
        except Exception:
            pass
        return None

    def fade_in(self):
        """不再给整页加半透明 effect —— 动画被打断会留下"一层雾"挡着页面"""
        try:
            self.setGraphicsEffect(None)
        except Exception:
            pass

    def set_rooms(self, rooms):
        try:
            _want = [("全部房间", "")] + [(str(r), str(r)) for r in (rooms or [])]
            _have = [(self.room_combo.itemText(i), str(self.room_combo.itemData(i) or ""))
                     for i in range(self.room_combo.count())]
            if _have == _want and getattr(self, "_room_chips", None):
                # 房间没变且按钮已在：不动；若按钮被清空过，必须重建
                self.room_combo.setVisible(False)
                return
            _cur = str(self.room_combo.currentData() or "")
            self.room_combo.blockSignals(True)
            self.room_combo.clear()
            self.room_combo.addItem("全部房间", "")
            for r in rooms:
                self.room_combo.addItem(str(r), str(r))
            _idx = self.room_combo.findData(_cur) if _cur else 0
            self.room_combo.setCurrentIndex(_idx if _idx >= 0 else 0)
            self.room_combo.blockSignals(False)
            self.room_combo.setVisible(False)
            # 底部一排房间按钮：先彻底清空，避免重复刷新把按钮挤到右边
            while self._room_row.count():
                _item = self._room_row.takeAt(0)
                _w = _item.widget()
                if _w is not None and _w is not self._room_lbl:
                    _w.hide(); _w.deleteLater()
            self._room_chips = {}
            self._room_more = None
            self._room_group = QButtonGroup(self)
            self._room_group.setExclusive(True)
            _seen = {""}
            names = [("全部房间", "")]
            for r in (rooms or []):
                rr = str(r)
                if rr and rr not in _seen:
                    _seen.add(rr); names.append((rr, rr))
            show_n = 8
            self._room_all = [str(x[1]) for x in names[1:]]
            _hidden = getattr(self, "_hidden_rooms", set())
            visible = [(l, k) for l, k in names[:show_n] if k not in _hidden]
            for _pn in getattr(self, "_pinned_rooms", set()):
                if _pn in _hidden:
                    continue
                if not any(k == _pn for _, k in visible) and any(k == _pn for _, k in names):
                    visible.append((_pn, _pn))
            for label, key in visible:
                b = PushButton(label, self)
                b.setCheckable(True); b.setFixedHeight(28)
                b.setChecked(str(_cur) == str(key))
                b.setStyleSheet(
                    "QPushButton{background:transparent;border:none;border-radius:14px;"
                    "padding:0 14px;font-size:11.5px;color:#6B7280;}"
                    "QPushButton:hover{background:#F2F4F7;color:#111827;}"
                    "QPushButton:pressed{background:#E9EDF2;}"
                    "QPushButton:checked{background:#2F6BFF;color:#FFFFFF;}")
                b.clicked.connect(lambda _=False, k=key: self._room_chip_clicked(k))
                self._room_row.addWidget(b)
                self._room_group.addButton(b)
                b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                b.customContextMenuRequested.connect(
                    lambda pos, k=key, n=label, btn=b: self._room_ctx(k, n, btn, pos))
                self._room_chips[key] = b
            self._room_row.addStretch(1)
            more = PushButton("更多", self)
            more.setFixedHeight(28)
            more._base_qss = b.styleSheet()
            more.setStyleSheet(more._base_qss)
            def _menu(_=False):
                import app_menu
                m = _MoreRoomMenu(self)
                m.setStyleSheet(app_menu.qss())
                shown = {k for k in getattr(self, "_room_chips", {})}
                hidden = [(label, key) for label, key in names if key and key not in shown]
                hint = m.addAction("左键切换 · 右键加入快捷栏")
                hint.setEnabled(False)
                m.addSeparator()
                for label, key in hidden:
                    act = m.addAction(label)
                    act.setData(key)
                    act.triggered.connect(
                        lambda _=False, k=key: self._room_chip_clicked(k))
                if not hidden:
                    a = m.addAction("没有更多房间")
                    a.setEnabled(False)
                m.pinRequested.connect(lambda k: self._pin_room(k))
                m.exec(more.mapToGlobal(more.rect().bottomLeft()))
            more.clicked.connect(_menu)
            self._room_row.addWidget(more)
            self._room_more = more
            try:
                self._room_row.invalidate()
                self._room_row.activate()
                _rw = max(1, self._room_row.sizeHint().width())
                _vw = max(1, self.room_scroll.viewport().width())
                self._room_holder.setFixedSize(max(_rw, _vw), 36)
            except Exception:
                pass
            self._update_room_visibility()
            try:
                self._set_room_visual(getattr(self, "_room_chip", ""))
            except Exception:
                pass
            try:
                from PySide6.QtCore import QTimer as _T
                _T.singleShot(0, self._fit_room_scroll)
            except Exception:
                pass
        except Exception:
            log.exception("房间行构建失败")

    def _pin_room(self, key, label=None):
        self._hidden_rooms.discard(str(key))
        self._pinned_rooms.add(str(key))
        # 强制重建房间行，再把新按钮淡入
        self._room_chips = {}
        rooms = list(getattr(self, "_room_all", []) or [])
        self.set_rooms(rooms)
        self._set_room_visual(str(key))
        btn = getattr(self, "_room_chips", {}).get(str(key))
        if btn is not None:
            try:
                from PySide6.QtWidgets import QGraphicsOpacityEffect
                from PySide6.QtCore import QPropertyAnimation, QEasingCurve
                eff = QGraphicsOpacityEffect(btn)
                eff.setOpacity(0.0); btn.setGraphicsEffect(eff)
                a = QPropertyAnimation(eff, b"opacity", btn)
                a.setDuration(200); a.setStartValue(0.0); a.setEndValue(1.0)
                a.setEasingCurve(QEasingCurve.Type.OutCubic)
                a.finished.connect(lambda: btn.setGraphicsEffect(None))
                a.start(); btn._pin_anim = a
            except Exception:
                pass
        self.roomChipChanged.emit(str(key))

    def _room_ctx(self, key, label, btn, pos):
        if str(key) == "":
            return
        import app_menu
        m = app_menu.menu(btn)
        app_menu.add(m, "只看这个房间", None,
                     lambda: self._room_chip_clicked(key))
        app_menu.add(m, "从房间栏移除", "DELETE",
                     lambda: self._remove_room(key, label, btn))
        m.exec(btn.mapToGlobal(pos))

    def _remove_room(self, key, label, btn):
        key = str(key)
        try:
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            from PySide6.QtCore import QPropertyAnimation, QEasingCurve
            eff = QGraphicsOpacityEffect(btn)
            eff.setOpacity(1.0); btn.setGraphicsEffect(eff)
            a = QPropertyAnimation(eff, b"opacity", btn)
            a.setDuration(140); a.setStartValue(1.0); a.setEndValue(0.0)
            a.setEasingCurve(QEasingCurve.Type.InCubic)
            def _done():
                self._hidden_rooms.add(key)
                self._pinned_rooms.discard(key)
                self._room_chips = {}
                self.set_rooms(list(getattr(self, "_room_all", []) or []))
                if str(getattr(self, "_room_chip", "")) == key:
                    self._room_chip = ""
                    self.roomChipChanged.emit("")
            a.finished.connect(_done)
            a.start(); btn._remove_anim = a
        except Exception:
            self._hidden_rooms.add(key)
            self._pinned_rooms.discard(key)
            self._room_chips = {}
            self.set_rooms(list(getattr(self, "_room_all", []) or []))

    def _room_chip_clicked(self, key):
        self._set_room_visual(key)
        self.roomChipChanged.emit(str(key or ""))

    def _set_room_visual(self, key):
        k = str(key or "")
        self._room_chip = k
        grp = getattr(self, "_room_group", None)
        _excl = grp.exclusive() if grp is not None else False
        if grp is not None:
            grp.setExclusive(False)
        for key2, b in getattr(self, "_room_chips", {}).items():
            b.blockSignals(True)
            b.setChecked(str(key2) == k)
            b.blockSignals(False)
        if grp is not None:
            grp.setExclusive(_excl)
        more = getattr(self, "_room_more", None)
        if more is not None:
            hidden_sel = bool(k) and k not in getattr(self, "_room_chips", {})
            if hidden_sel:
                more.setStyleSheet(
                    "QPushButton{background:#2F6BFF;border:none;border-radius:14px;"
                    "padding:0 14px;font-size:11.5px;color:#FFFFFF;}"
                    "QPushButton:hover{background:#2F6BFF;color:#FFFFFF;}")
                try:
                    more.setToolTip("当前：" + k)
                except Exception:
                    pass
            else:
                more.setStyleSheet(getattr(more, "_base_qss", more.styleSheet()))
                try:
                    more.setToolTip("")
                except Exception:
                    pass

    def _fit_room_scroll(self):
        try:
            rw = max(1, self._room_row.sizeHint().width())
            vw = max(1, self.room_scroll.viewport().width())
            self._room_holder.setFixedSize(max(rw, vw), 36)
        except Exception:
            pass

    def _update_room_visibility(self):
        vis = self.objectName() == "pageDevices"
        try:
            self.room_scroll.setVisible(vis)
        except Exception:
            pass
        try:
            self._room_lbl.hide()
        except Exception:
            pass
        try:
            self.record_btn.setVisible(vis)
        except Exception:
            pass
        for b in getattr(self, "_room_chips", {}).values():
            b.setVisible(vis)
        more = getattr(self, "_room_more", None)
        if more is not None:
            more.setVisible(vis)

    def set_room_mode(self, active):
        want = not bool(active)
        for c in self.cards():
            try:
                # 每 10 秒的 _apply_view 都会调用这里；旧逻辑让全部卡片
                # 反复 set_show_room→_update_sub。没变化就跳过，新卡照常设置。
                if getattr(c, "_show_room", None) == want:
                    continue
                c.set_show_room(want)
            except Exception:
                pass

    def set_room_chip(self, key):
        k = str(key or "")
        try:
            idx = self.room_combo.findData(k)
            if idx >= 0:
                self.room_combo.blockSignals(True)
                self.room_combo.setCurrentIndex(idx)
                self.room_combo.blockSignals(False)
        except Exception:
            pass
        self._set_room_visual(k)

    def set_env_status(self, text):
        _text = str(text or "")
        if getattr(self, "_env_status_cache", None) == _text:
            return
        self._env_status_cache = _text
        try:
            self.env_chip.setText(_text)
            self.env_chip.setVisible(bool(_text))
            self._apply_header_density()
        except Exception:
            pass

    def set_bucket_chip(self, key):
        combo = getattr(self, "type_combo", None)
        if combo is not None:
            idx = combo.findData(str(key or ""))
            if idx >= 0:
                combo.blockSignals(True)
                combo.setCurrentIndex(idx)
                combo.blockSignals(False)
                self._sync_type_btn()
        for k, b in getattr(self, "_bucket_chips", {}).items():
            b.setChecked(str(k) == str(key))

    def set_room_label(self, label):
        """房间筛选：显示「房间：X」并在头部给出「看全部」"""
        _label = str(label or "")
        _state = ("room", _label)
        if getattr(self, "_filter_header_state", None) == _state:
            return
        self._filter_header_state = _state
        try:
            self.all_btn.setVisible(bool(_label))
            self.hint.setText(("房间：%s" % _label) if _label else "")
            self._apply_header_density()
        except Exception:
            pass

    def _sync_type_btn(self):
        try:
            txt = self.type_combo.currentText() or "全部类型"
            self.type_btn.setText(txt + "  ▾")
        except Exception:
            pass

    def _show_type_menu(self):
        import app_menu
        m = app_menu.menu(self)
        cur = self.type_combo.currentIndex()
        for i in range(self.type_combo.count()):
            label = self.type_combo.itemText(i)
            act = m.addAction(("✓  " if i == cur else "    ") + label)
            act.setData(i)
        picked = m.exec(self.type_btn.mapToGlobal(self.type_btn.rect().bottomLeft()))
        if picked is not None:
            self.type_combo.setCurrentIndex(int(picked.data()))

    def _show_more_buckets(self):
        import app_menu
        menu = app_menu.menu(self)
        for k, b in self._bucket_chips.items():
            if k and not b.isVisible():
                menu.addAction(b.text(), lambda _=False, key=k: self.bucketFilterChanged.emit(key))
        if menu.actions():
            menu.exec(self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft()))

    def set_bucket_options(self, keys):
        """顶部收缩类型下拉：按实际存在的类型动态生成"""
        try:
            from device_catalog import bucket_label
            wanted = []
            for k in keys or []:
                k = str(k or "")
                if k and k not in wanted:
                    wanted.append(k)
            cur = str(self.type_combo.currentData() or "")
            self.type_combo.blockSignals(True)
            self.type_combo.clear()
            self.type_combo.addItem("全部类型", "")
            for k in wanted:
                self.type_combo.addItem(bucket_label(k), k)
            idx = self.type_combo.findData(cur) if cur else 0
            self.type_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.type_combo.blockSignals(False)
            self.type_btn.setVisible(self.objectName() == "pageDevices")
            self._sync_type_btn()
            for b in self._bucket_chips.values():
                b.hide()
            self.more_btn.hide()
        except Exception:
            pass

    def set_type_filter(self, label):
        """显示当前类型筛选（空 = 全部）"""
        _label = str(label or "")
        _state = ("type", _label)
        if getattr(self, "_filter_header_state", None) == _state:
            return
        self._filter_header_state = _state
        try:
            self._type_label = _label
            try:
                self.all_btn.setVisible(bool(_label))
            except Exception:
                pass
            if _label:
                self.hint.setText("类型：%s · 点「看全部」返回" % _label)
            else:
                self.hint.setText("")
        except Exception:
            pass

    def cards(self):
        from PySide6.QtWidgets import QWidget
        return [w for w in self.findChildren(QWidget)
                if isinstance(w, (DeviceCard, GroupCard))]

    def _animate_zoom(self, target, pct=None):
        if self.objectName() != "pageDevices":
            return
        """卡片宽度平滑过渡，不再瞬间跳变"""
        try:
            if not getattr(self, "_zoom_base", 0):
                _cards = self.cards()
                self._zoom_base = int(_cards[0].width()) if _cards else 300
            if pct is None:
                pct = int(round(target / max(1, self._zoom_base) * 100))
            self._zoom_pct = max(40, min(200, int(pct)))
            if pct is not None:
                try:
                    self._zoom_save_timer.start(350)
                except Exception:
                    pass
            try:
                self._zoom_badge.setText("%d%%" % self._zoom_pct)
                self._zoom_badge.adjustSize()
                _vp = self.scroll.viewport()
                self._zoom_badge.move(max(8, (_vp.width() - self._zoom_badge.width()) // 2), 10)
                self._zoom_badge.raise_(); self._zoom_badge.show()
                self._zoom_badge_timer.start()
            except Exception:
                pass
        except Exception:
            pass
        from PySide6.QtCore import QVariantAnimation, QEasingCurve
        a = getattr(self, "_zoom_anim", None)
        if a is not None:
            a.stop()
        a = QVariantAnimation(self)
        a.setDuration(130)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        fixed = int(getattr(self.flow, "fixed_w", 0) or 0)
        if not fixed:
            cards = self.cards()
            fixed = cards[0].width() if cards else int(getattr(self.flow, "min_w", 250))
        self.flow.fixed_w = max(220, min(520, fixed))
        a.setStartValue(float(self.flow.fixed_w))
        a.setEndValue(float(target))
        last = [int(self.flow.fixed_w)]

        def _step(v):
            try:
                w = int(round(v))
                if w == last[0]:
                    return
                last[0] = w
                self.flow.min_w = w
                self.flow.fixed_w = w
                self._force_flow()
            except Exception:
                pass

        a.valueChanged.connect(_step)
        a.finished.connect(self._force_flow)
        self._zoom_anim = a
        a.start()

    def _save_zoom_state(self):
        """记住用户调过的卡片大小，下次启动不丢。"""
        try:
            if self.objectName() != "pageDevices":
                return
            import api as _AS
            cfg = _AS.load_cfg()
            _w = int(getattr(self.flow, "fixed_w", 0) or 0)
            if 220 <= _w <= 520 and int(getattr(self, "_zoom_base", 0) or 0) >= 200:
                cfg["device_card_width"] = _w
                cfg["device_card_base"] = int(self._zoom_base)
                cfg["device_card_pct"] = int(getattr(self, "_zoom_pct", 100))
            else:
                for _k in ("device_card_width", "device_card_base", "device_card_pct"):
                    cfg.pop(_k, None)
            _AS.save_cfg(cfg)
        except Exception:
            log.debug("保存卡片缩放失败", exc_info=True)

    def reset_card_zoom(self):
        """恢复默认自适应卡片大小（也清掉已保存的缩放）。"""
        try:
            self._zoom_anim.stop()
        except Exception:
            pass
        try:
            self.flow.fixed_w = 0
            self.flow.min_w = 300
            self._zoom_base = 0
            self._zoom_pct = 100
            self._force_flow()
            self._save_zoom_state()
            self._zoom_badge.setText("100%")
        except Exception:
            log.debug("重置卡片缩放失败", exc_info=True)

    def _install_zoom(self):
        """Ctrl + 滚轮：放大/缩小卡片（普通滚轮保持上下滚动）"""
        try:
            self._fade = _BottomFade(self.scroll.viewport())
            self._fade.hide()
            self.scroll.viewport().installEventFilter(self)
            self._zoom_base = 0
            self._zoom_pct = 100
            self._zoom_badge = QLabel("100%", self.scroll.viewport())
            self._zoom_badge.setStyleSheet(
                "QLabel{background:rgba(17,24,39,190);color:#FFFFFF;"
                "border-radius:10px;padding:4px 10px;font-size:11px;font-weight:600;}")
            self._zoom_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self._zoom_badge.hide()
            self._zoom_badge_timer = QTimer(self)
            self._zoom_badge_timer.setSingleShot(True)
            self._zoom_badge_timer.setInterval(900)
            self._zoom_badge_timer.timeout.connect(self._zoom_badge.hide)
            self._zoom_save_timer = QTimer(self)
            self._zoom_save_timer.setSingleShot(True)
            self._zoom_save_timer.setInterval(350)
            self._zoom_save_timer.timeout.connect(self._save_zoom_state)
            # 缩放卡片大小跨启动保留（只在设备页生效；没有保存时按默认自适应宽度）。
            try:
                if self.objectName() == "pageDevices":
                    import api as _AZ
                    _zc = _AZ.load_cfg()
                    _zw = int(_zc.get("device_card_width") or 0)
                    _zb = int(_zc.get("device_card_base") or 0)
                    _zp = int(_zc.get("device_card_pct") or 100)
                    if 220 <= _zw <= 520 and 200 <= _zb <= 520 and 40 <= _zp <= 200:
                        self.flow.fixed_w = _zw
                        self.flow.min_w = _zw
                        self._zoom_base = _zb
                        self._zoom_pct = _zp
                        self._zoom_badge.setText("%d%%" % _zp)
            except Exception:
                pass
            try:
                self.scroll.verticalScrollBar().valueChanged.connect(
                    lambda _v: self._fade.raise_())
            except Exception:
                pass
        except Exception:
            pass

    def eventFilter(self, obj, ev):
        try:
            if (ev.type() == QEvent.Type.ContextMenu
                    and obj in getattr(self, "_ctx_widgets", [])):
                _vp = self.scroll.viewport().mapFromGlobal(ev.globalPos())
                filler = self._hit_filler(_vp)
                if filler is not None:
                    self._simple_filler_menu(filler, ev.globalPos())
                    return True
                if not self._hit_card(_vp):
                    self._float_menu(ev.globalPos())
                    return True
            if obj is self.scroll.viewport() and ev.type() == QEvent.Type.Wheel:
                if self.objectName() != "pageDevices":
                    return super().eventFilter(obj, ev)
                # Ctrl + 滚轮 = 缩放卡片；普通滚轮仍然上下滚动（不抢）
                if ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    if not getattr(self, "_zoom_base", 0):
                        _cards = self.cards()
                        self._zoom_base = int(_cards[0].width()) if _cards else 300
                        self._zoom_pct = 100
                    step = 8 if ev.angleDelta().y() > 0 else -8
                    pct = max(40, min(200, int(getattr(self, "_zoom_pct", 100)) + step))
                    new_w = max(220, min(520, int(round(self._zoom_base * pct / 100.0))))
                    self._animate_zoom(new_w, pct)
                    return True
                # 滚轮直接跟手（之前的动画叠加会"慢半拍"）
                bar = self.scroll.verticalScrollBar()
                if bar.maximum() <= 0:
                    self._force_flow()
                step = ev.angleDelta().y() or ev.angleDelta().x()
                bar.setValue(bar.value() - int(step * 0.9))
                return True
        except Exception:
            pass
        return super().eventFilter(obj, ev)

    def _layout_fade(self):
        try:
            if getattr(self, "_fade", None) is not None:
                self._fade.hide()
        except Exception:
            pass

    def set_empty_placeholder(self, visible: bool, text: str = "这里还没有设备"):
        self.empty.setText(text)
        self.empty.setVisible(visible)
        self.flow_host.setVisible(not visible)
        self.body.update()

    def add_hotkey_row(self, label: str, combo: str, on_captured):
        """快捷键行：说明 + 可录制按钮（复用已实现的 HotkeyBox 录制逻辑）"""
        from PySide6.QtWidgets import QWidget as _W
        from ui import HotkeyBox
        row = _W(self)
        row.setFixedHeight(56)
        row.setFixedWidth(380)
        row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row.setStyleSheet(f"background:{theme_colors()['card']};border-radius:12px;")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(16, 10, 16, 10)
        lb = BodyLabel(label, row)
        lb.setStyleSheet(f"background:transparent;color:{theme_colors()['text']};")
        lay.addWidget(lb, 1)
        box = HotkeyBox(combo, row)
        box.captured.connect(on_captured)
        lay.addWidget(box)
        self.flow.addWidget(row)
        return box


class EndGameModeDialog(QDialog):
    """小游戏落位选择：固定进设备列表，或作为悬浮卡片。

    以前这个类被三处引用但从未定义，点“添加猜拳/骰子”只会抛 NameError，
    然后被外层 except 吞掉，表现为按钮完全没反应。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = None
        self.remember = False
        self.setWindowTitle("添加小游戏")
        self.setModal(True)
        self.setMinimumWidth(430)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        c = theme_colors()
        self.setStyleSheet(
            f"QDialog{{background:{c['card']};}}"
            f"QLabel{{background:transparent;color:{c['text']};"
            "font-family:'Microsoft YaHei UI';}"
            f"QRadioButton,QCheckBox{{background:transparent;color:{c['text']};"
            "font-family:'Microsoft YaHei UI';font-size:13px;spacing:8px;}"
            "QRadioButton::indicator{width:16px;height:16px;}"
            "QCheckBox::indicator{width:16px;height:16px;}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(10)
        title = QLabel("猜拳 / 骰子放在哪里？", self)
        title.setStyleSheet(
            f"color:{c['text']};font-family:'Microsoft YaHei UI';"
            "font-size:17px;font-weight:700;background:transparent;")
        lay.addWidget(title)
        sub = QLabel("固定卡会占一个设备列表空位；悬浮卡可以拖到桌面任意位置。",
                     self)
        sub.setWordWrap(True)
        sub.setStyleSheet(
            f"color:{c['sub']};font-family:'Microsoft YaHei UI';"
            "font-size:11px;background:transparent;")
        lay.addWidget(sub)
        lay.addSpacing(6)
        self.pin_radio = QRadioButton("固定到设备列表（推荐）", self)
        self.float_radio = QRadioButton("悬浮在桌面上，可拖动", self)
        self.pin_radio.setChecked(True)
        lay.addWidget(self.pin_radio)
        lay.addWidget(self.float_radio)
        lay.addSpacing(4)
        self.remember_cb = QCheckBox("记住选择，下次不再询问", self)
        self.remember_cb.setChecked(True)
        lay.addWidget(self.remember_cb)
        lay.addSpacing(8)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = PushButton("取消", self)
        ok = PushButton("确定", self)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        ok.setDefault(True)

    def _accept(self):
        self.mode = "pin" if self.pin_radio.isChecked() else "float"
        self.remember = bool(self.remember_cb.isChecked())
        self.accept()


class MainWindow(FluentWindow):
    typeSelected = Signal(str)
    windowActivated = Signal()
    # 卡片 → 业务层：开关、滑块占用、滑块提交
    toggleRequested = Signal(object, str, str, bool)  # (卡片, 设备did, 属性键, 目标状态)
    feedback = Signal(str)                          # 卡片控制过忙/被拒提示
    sliderBusy = Signal(str, bool)                # (did, 是否正在拖)
    sliderCommitted = Signal(object, str, int)    # (卡片, 属性键, 数值)
    aboutRequested = Signal()                      # 左下角品牌名 / 查看版本与安全说明

    def __init__(self, on_toggle=None, on_open=None, on_logout=None, on_theme=None):
        super().__init__()
        # 原生 QComboBox 的弹出列表在部分 Windows 主题下会变成全黑，统一补一套弹层配色
        try:
            _qa = QApplication.instance()
            if isDarkTheme():
                _pop = ("QComboBox QAbstractItemView{background:#1E2228;color:#F2F5FA;"
                        "border:1px solid #3A404C;selection-background-color:#2F6BFF;"
                        "selection-color:#FFFFFF;outline:0;padding:4px;}"
                        "QComboBox QAbstractItemView::item{min-height:28px;padding:4px 8px;}")
            else:
                _pop = ("QComboBox QAbstractItemView{background:#FFFFFF;color:#111827;"
                        "border:1px solid #E5E7EB;selection-background-color:#2F6BFF;"
                        "selection-color:#FFFFFF;outline:0;padding:4px;}"
                        "QComboBox QAbstractItemView::item{min-height:28px;padding:4px 8px;}")
            _qa.setStyleSheet(_pop)
        except Exception:
            pass
        # 右键只走卡片自己的 contextMenuEvent，全局兜底过滤器会重复弹菜单
        self._ctx_router = None
        try:
            self._cursor_glow = CursorGlow(self.stackedWidget.currentWidget())
            import api as _A
            _pc = (_A.load_cfg().get("personalization") or {})
            self._pers_cache = dict(_pc)
            self._cursor_glow.set_options(
                bool(_pc.get("glow", True)),
                int(_pc.get("glow_size") or 180),
                int(_pc.get("glow_alpha") or 100),
                int(_pc.get("glow_interval") or 24),
                _pc.get("glow_color") or "blue",
                int(_pc.get("glow_soft") or 100),
                bool(_pc.get("glow_breath", False)),
                float(_pc.get("glow_breath_speed") or 2.0),
                int(_pc.get("glow_breath_depth") or 22))
            try:
                if getattr(self, "page_dashboard", None) is not None:
                    self.page_dashboard.set_motion(bool(_pc.get("motion", True)))
            except Exception:
                pass
            from PySide6.QtCore import QTimer as _T
            _T.singleShot(0, lambda: self._cursor_glow.attach(
                self.stackedWidget.currentWidget()))
        except Exception:
            pass
        # 关掉 qfluentwidgets 自带的整页切换动画：大页面叠加动画会明显卡顿
        try:
            self.stackedWidget.setAnimationEnabled(False)
        except Exception:
            pass
        from PySide6.QtCore import QTimer as _T2
        _T2.singleShot(0, self._ensure_aura)
        self.on_toggle = on_toggle       # 卡片开关回调（由数据层注入）
        self.on_open = on_open           # 空调/摄像卡片点击回调
        self.on_logout = on_logout       # 退出登录（清 keyring 后重新扫码）
        self.on_theme = on_theme         # 主题切换后重建窗口
        self.setWindowTitle(APP_NAME)
        try:
            _scr = QApplication.primaryScreen().availableGeometry()
            self.resize(min(1100, max(760, _scr.width() - 40)),
                        min(750, max(420, _scr.height() - 40)))
            self.setMinimumSize(min(900, max(640, _scr.width() - 40)),
                                min(600, max(360, _scr.height() - 40)))
        except Exception:
            self.resize(1100, 750)
            self.setMinimumSize(900, 600)
        try:
            self.setMicaEffectEnabled(False)
        except Exception:
            pass

        try:
            from dashboard_page import DashboardPage
            self.page_dashboard = DashboardPage(self)
            self.addSubInterface(self.page_dashboard, FluentIcon.VIEW, "总览")
            if self.stackedWidget.indexOf(self.page_dashboard) < 0:
                self.stackedWidget.addWidget(self.page_dashboard)
        except Exception:
            log.exception("仪表盘页面加载失败")
            self.page_dashboard = None
        self.page_devices = GridPage("设备", "pageDevices")
        self.page_rooms = GridPage("房间", "pageRooms")
        self.page_smart = GridPage("智能", "pageScenes")
        self.page_build = None

        from type_page import TypePage
        self.page_types = TypePage(self)
        self.page_types.hide()
        self._nav_mask = None
        self._nav_timer = QTimer(self)
        self._nav_timer.setInterval(200)
        self._nav_timer.timeout.connect(self._nav_tick)

        # 页面切换：横向轻推动画（移动而非透明度特效，避免整页重绘卡顿）
        try:
            self.stackedWidget.currentChanged.connect(self._slide_current)
        except Exception:
            pass

        nav = self.navigationInterface
        try:
            nav.panel.expandAni.setDuration(0)
            nav.setIndicatorAnimationEnabled(False)
        except Exception:
            pass
        nav.setExpandWidth(220)
        # titlebar 按钮不抢焦点：点过最小化后按空格会再次最小化，看起来像回到桌面
        try:
            from PySide6.QtWidgets import QAbstractButton
            for _b in self.titleBar.findChildren(QAbstractButton):
                _b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        except Exception:
            pass                  # 原生导航，选中态由组件自带圆角高亮
        nav.addItemHeader(APP_NAME)
        self.addSubInterface(self.page_devices, FluentIcon.HOME, "设备")
        from nav_icons import nav_icon
        self.addSubInterface(self.page_rooms, nav_icon("rooms", isDarkTheme()), "房间")
        self.addSubInterface(self.page_smart, FluentIcon.PLAY, "智能")
        self.addSubInterface(self.page_types, nav_icon("types", isDarkTheme()), "类型")
        try:
            from tools_page import ToolsPage
            self.page_tools = ToolsPage(self)
            self.addSubInterface(self.page_tools, nav_icon("tools", isDarkTheme()), "工具")
        except Exception:
            log.exception("工具页加载失败")
            self.page_tools = None

        try:
            self.page_types.typeSelected.connect(self.typeSelected.emit)
        except Exception:
            log.exception("类型页信号连接失败")
        try:
            # 主题切换（深色/浅色）
            nav.addWidget("theme", NavigationPushButton(
                FluentIcon.BRIGHTNESS,
                "浅色模式" if isDarkTheme() else "深色模式", False),
                onClick=self._toggle_theme, position=NavigationItemPosition.BOTTOM)
            nav.addWidget("logout", NavigationPushButton(FluentIcon.POWER_BUTTON, "退出登录", False),
                          onClick=self._on_logout, position=NavigationItemPosition.BOTTOM)
            from pathlib import Path as _Path
            _nav_logo = _Path(__file__).with_name("assets") / (
                "logo_nav_white.png" if isDarkTheme() else "logo_nav.png")
            _user_icon = QIcon(str(_nav_logo)) if _nav_logo.exists() else getattr(
                FluentIcon, "FINGERPRINT", FluentIcon.HOME)
            _user_nav = NavigationPushButton(_user_icon, "嘉米智控", False)
            _user_nav.setToolTip("关于与安全 · 版本信息、安全边界、许可声明")
            nav.addWidget("user", _user_nav,
                          onClick=lambda: self.aboutRequested.emit(),
                          position=NavigationItemPosition.BOTTOM)
            nav.expand(useAni=False)             # 默认展开，显示文字
        except Exception:
            log.exception("底部导航添加失败")

    def _toggle_theme(self):
        """深色/浅色切换：立即生效并重建当前页样式"""
        from qfluentwidgets import setTheme, Theme
        try:
            new = Theme.LIGHT if isDarkTheme() else Theme.DARK
            setTheme(new)
            # 刷新导航按钮文字
            btn = self.navigationInterface.widget("theme")
            if btn is not None:
                btn.setText("深色模式" if new == Theme.LIGHT else "浅色模式")
            # 持久化主题选择
            try:
                import api as A
                cfg = A.load_cfg()
                cfg["theme"] = "dark" if new == Theme.DARK else "light"
                A.save_cfg(cfg)
            except Exception:
                log.exception("保存主题失败")
            log.info("主题切换到 %s", new.name)
            if self.on_theme:
                self.on_theme()          # 重建窗口以应用新主题配色
        except Exception:
            log.exception("主题切换失败")

    def resizeEvent(self, e):
        """主窗口缩放：通知外部重算抽屉位置"""
        super().resizeEvent(e)
        try:
            _o = getattr(self, "_pers_cache", {}) or {}
            for _pg in (getattr(self, "page_devices", None), getattr(self, "page_types", None)):
                try:
                    if _pg is not None and getattr(_pg, "body", None) is not None:
                        _pg.body.set_dots(bool(_o.get("dots", False)))
                except Exception:
                    pass
            try:
                if getattr(self, "page_dashboard", None) is not None:
                    self.page_dashboard.set_dots(bool(_o.get("dots", False)))
            except Exception:
                pass
            if getattr(self, "_aura", None) is not None:
                self._aura.setGeometry(self.stackedWidget.rect())
                self._aura.raise_()
            if getattr(self, "_flow", None) is not None:
                self._flow.setGeometry(0, 0, self.stackedWidget.width(), 4)
                self._flow.raise_()
                self._flow.pulse()
        except Exception:
            pass
        cb = getattr(self, "on_resize", None)
        if cb:
            try:
                cb()
            except Exception:
                pass

    def moveEvent(self, e):
        super().moveEvent(e)
        cb = getattr(self, "on_move", None)
        if cb:
            try:
                cb()
            except Exception:
                pass

    def play_start_splash(self):
        return

    def _ensure_aura(self):
        if getattr(self, "_aura", None) is not None:
            return
        try:
            import api as A
            _pc = (A.load_cfg().get("personalization") or {})
            self._aura = AmbientAura(self.stackedWidget)
            self._aura.setGeometry(self.stackedWidget.rect())
            self._aura.set_options(
                bool(_pc.get("ambient", False)),
                str(_pc.get("ambient_color") or "blue"),
                int(_pc.get("ambient_alpha") or 0))
            self._aura.raise_()
            self._flow = FlowLight(self.stackedWidget)
            self._flow.setGeometry(0, 0, self.stackedWidget.width(), 4)
            self._flow.set_options(bool(_pc.get("flow", True)),
                                   str(_pc.get("glow_color") or "blue"))
            self._flow.raise_()
        except Exception:
            import traceback; traceback.print_exc()

    def apply_personalization(self, opts):
        try:
            _o = dict(opts or {})
            self._pers_cache = dict(_o)
            if getattr(self, "_cursor_glow", None) is not None:
                self._cursor_glow.attach(self.stackedWidget.currentWidget())
                self._cursor_glow.raise_()
                self._cursor_glow.set_options(
                    bool(_o.get("glow", True)),
                    int(_o.get("glow_size") or 180),
                    int(_o.get("glow_alpha") or 100),
                    int(_o.get("glow_interval") or 24),
                    _o.get("glow_color") or "blue",
                    int(_o.get("glow_soft") or 100),
                    bool(_o.get("glow_breath", False)),
                    float(_o.get("glow_breath_speed") or 2.0),
                    int(_o.get("glow_breath_depth") or 22))
            for _pg in (getattr(self, "page_devices", None), getattr(self, "page_types", None)):
                try:
                    if _pg is not None and getattr(_pg, "body", None) is not None:
                        _pg.body.set_dots(bool(_o.get("dots", False)))
                except Exception:
                    pass
            try:
                if getattr(self, "page_dashboard", None) is not None:
                    self.page_dashboard.set_dots(bool(_o.get("dots", False)))
            except Exception:
                pass
            if getattr(self, "_aura", None) is not None:
                self._aura.setGeometry(self.stackedWidget.rect())
                self._aura.set_options(
                    bool(_o.get("ambient", False)),
                    str(_o.get("ambient_color") or "blue"),
                    int(_o.get("ambient_alpha") or 0))
                self._aura.raise_()
            if getattr(self, "_flow", None) is not None:
                self._flow.setGeometry(0, 0, self.stackedWidget.width(), 4)
                self._flow.set_options(bool(_o.get("flow", True)),
                                       str(_o.get("glow_color") or "blue"))
                self._flow.raise_()
            if getattr(self, "page_dashboard", None) is not None:
                self.page_dashboard.set_motion(bool(_o.get("motion", True)))
        except Exception:
            pass

    def switchTo(self, interface):
        """切页：用旧页面截图做轻量交叉淡出，不动画整页控件，避免卡顿。

        只抓一张当前页面静帧、做 170ms 透明度收尾；不重建、不挂每张卡片的动画，
        所以重页面也只是一次 QPixmap 贴图。快速连续切页会先掐掉上一张遮罩，
        不会出现旧遮罩压住新页面或动画结束后误隐藏新页的问题。
        """
        try:
            old = self.stackedWidget.currentWidget()
            if old is None or old is interface or not old.isVisible():
                self._kill_switch_overlay()
                return super().switchTo(interface)
        except Exception:
            return super().switchTo(interface)
        self._kill_switch_overlay()
        _shot = None
        try:
            # 总览/设备/房间/智能页全页 grab() 实测 46-70ms（轻页只有 10ms），
            # 每次切页都同步渲染会明显顿一下；这些重页直接切，跳过截图过渡。
            _skip_grab = (old is getattr(self, "page_dashboard", None)
                          or isinstance(old, GridPage))
            if (not _skip_grab and self.isVisible()
                    and self.stackedWidget.width() > 160):
                _shot = old.grab()
        except Exception:
            _shot = None
        super().switchTo(interface)
        # 光球必须跟着当前页重新挂载；否则切页后它还留在旧页里，
        # 看起来就像“必须先点一下别的页再点回来才有光效”。
        try:
            if getattr(self, "_cursor_glow", None) is not None:
                self._cursor_glow.attach(interface)
                self._cursor_glow.raise_()
        except Exception:
            pass
        try:
            _o = getattr(self, "_pers_cache", {}) or {}
            for _pg in (getattr(self, "page_devices", None), getattr(self, "page_types", None)):
                try:
                    if _pg is not None and getattr(_pg, "body", None) is not None:
                        _pg.body.set_dots(bool(_o.get("dots", False)))
                except Exception:
                    pass
            try:
                if getattr(self, "page_dashboard", None) is not None:
                    self.page_dashboard.set_dots(bool(_o.get("dots", False)))
            except Exception:
                pass
            if getattr(self, "_aura", None) is not None:
                self._aura.setGeometry(self.stackedWidget.rect())
                self._aura.raise_()
            if getattr(self, "_flow", None) is not None:
                self._flow.setGeometry(0, 0, self.stackedWidget.width(), 4)
                self._flow.raise_()
                self._flow.pulse()
        except Exception:
            pass
        # 旧页面静帧淡出：叠在内容区最上层但不吃鼠标事件。
        if _shot is not None and not _shot.isNull():
            try:
                from PySide6.QtCore import QEasingCurve as _EC, QPropertyAnimation as _PA
                from PySide6.QtWidgets import QGraphicsOpacityEffect as _GOE
                overlay = QLabel(self.stackedWidget)
                overlay.setPixmap(_shot)
                overlay.setGeometry(self.stackedWidget.rect())
                overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                overlay.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                overlay.setStyleSheet("background:transparent;border:none;")
                self._switch_overlay = overlay
                overlay.show(); overlay.raise_()
                eff = _GOE(overlay)
                overlay.setGraphicsEffect(eff)
                anim = _PA(eff, b"opacity", self)
                anim.setDuration(175)
                anim.setStartValue(1.0)
                anim.setEndValue(0.0)
                anim.setEasingCurve(_EC.Type.OutCubic)

                def _done(_ov=overlay):
                    try:
                        if getattr(self, "_switch_overlay", None) is _ov:
                            self._switch_overlay = None
                        _ov.hide()
                        _ov.deleteLater()
                    except Exception:
                        pass

                anim.finished.connect(_done)
                self._switch_anim = anim
                anim.start()
            except Exception:
                self._kill_switch_overlay()

    def _kill_switch_overlay(self):
        old = getattr(self, "_switch_overlay", None)
        if old is not None:
            try:
                _a = getattr(self, "_switch_anim", None)
                if _a is not None:
                    _a.stop()
                old.hide(); old.deleteLater()
            except Exception:
                pass
            self._switch_overlay = None
        self._switch_anim = None

    def _slide_current(self, *_):
        """切页只归位，不做整页特效；卡片的错峰淡入已足够"""
        try:
            page = self.stackedWidget.currentWidget()
            if page is not None:
                page.move(0, 0)
                try:
                    self._cursor_glow.attach(page)
                except Exception:
                    pass
        except Exception:
            pass

    def showEvent(self, e):
        super().showEvent(e)
        try:
            if getattr(self, "_cursor_glow", None) is not None:
                self._cursor_glow.attach(self.stackedWidget.currentWidget())
                self._cursor_glow.raise_()
        except Exception:
            pass
        try:
            if self.isMaximized():
                return
            scr = QApplication.screenAt(self.frameGeometry().center())
            if scr is None:
                scr = QApplication.primaryScreen()
            if scr is None:
                return
            av = scr.availableGeometry()
            fg = self.frameGeometry()
            if not av.intersects(fg) or fg.center().x() < -5000 or fg.center().y() < -5000:
                w = min(1560, max(900, av.width() - 80))
                h = min(900, max(620, av.height() - 80))
                self.resize(w, h)
                self.move(av.x() + 40, av.y() + 40)
        except Exception:
            pass

    def focusInEvent(self, e):
        super().focusInEvent(e)
        try:
            self.windowActivated.emit()
        except Exception:
            pass

    def closeEvent(self, e):
        """点 X 收进托盘；无托盘环境则真正退出，避免关不掉的幽灵进程"""
        from PySide6.QtWidgets import QSystemTrayIcon
        if not QSystemTrayIcon.isSystemTrayAvailable():
            e.accept()
            QApplication.instance().quit()
            return
        e.ignore()
        self.hide()
        # 第一次收起时告诉用户程序在哪（不然很多人以为关掉了）
        cb = getattr(self, "on_hide_to_tray", None)
        if cb:
            try:
                cb()
            except Exception:
                log.debug("托盘提示失败")

    def _ensure_nav_mask(self):
        """导航栏展开时压暗内容，避免直接盖在卡片上"""
        try:
            if getattr(self, "_nav_mask", None) is None:
                m = QWidget(self.stackedWidget)
                m.setStyleSheet("background:rgba(15,18,22,110);")
                m.hide()
                self._nav_mask = m
        except Exception:
            pass

    def _nav_tick(self):
        """轮询导航宽度：展开→显示遮罩；收起→隐藏"""
        try:
            self._ensure_nav_mask()
            nav = self.navigationInterface
            expanded = nav.width() > 120
            m = self._nav_mask
            host = self.stackedWidget
            # 只有当内容区被导航盖住（overlay 模式）才压暗，正常展开不遮
            # 用窗口坐标真实求交：导航和内容区重叠才算被压住
            from PySide6.QtCore import QPoint as _QPoint, QRect as _QRect
            nav_r = _QRect(nav.mapTo(self, _QPoint(0, 0)), nav.size())
            host_r = _QRect(host.mapTo(self, _QPoint(0, 0)), host.size())
            covered = nav_r.intersects(host_r)
            if expanded and covered and host.width() > 0:
                m.setGeometry(host.rect())
                m.raise_()
                m.show()
            else:
                m.hide()
            # 导航栏展开/收起会改变内容区宽度，顶部光条跟着宽度动画
            if getattr(self, "_flow", None) is not None:
                _w = self.stackedWidget.width()
                if abs(self._flow.width() - _w) > 2:
                    from PySide6.QtCore import QPropertyAnimation, QRect
                    _a = QPropertyAnimation(self._flow, b"geometry", self._flow)
                    _a.setDuration(180)
                    _a.setStartValue(self._flow.geometry())
                    _a.setEndValue(QRect(0, 0, _w, 4))
                    _a.start()
                    self._flow_w_anim = _a
                self._flow.raise_()
        except Exception:
            pass

    def _hide_nav(self):
        try:
            nav = self.navigationInterface
            for fn in ("collapse", "close"):
                f = getattr(nav, fn, None)
                if callable(f):
                    try:
                        f()
                        return
                    except TypeError:
                        f(True)
                        return
        except Exception:
            pass

    def _on_logout(self):
        """退出登录：必须走真正的回调（清凭据 + 回扫码），而不是只关窗口"""
        cb = getattr(self, "on_logout", None)
        if cb is not None:
            try:
                log.info("退出登录：清凭据并回到扫码页")
                cb()
                return
            except Exception:
                log.exception("退出登录失败，仅关闭窗口")
        else:
            log.warning("未注入 on_logout 回调，仅关闭窗口")
        self.close()

    # ---------- 数据入口：首次建卡，之后只改属性 ----------
    def apply_devices(self, devices: list, values: dict = None, bindings: dict = None,
                      groups: list = None, force: bool = False):
        """devices: 设备 dict 列表；values: {did: {"on":bool,"temp":x,"hum":y}}（增量）"""
        bindings = dict(bindings or {})
        by_did = {str(d.get("did")): d for d in devices}
        targets = {}
        for sw_did, tgt_did in bindings.items():
            if str(sw_did) in by_did and str(tgt_did) in by_did:
                targets.setdefault(str(tgt_did), []).append(str(sw_did))
        bound_sw = {str(k) for k in bindings}
        # 联动组合并：主设备 + 成员，成员不再单独出卡
        merged = {}
        hidden = set()
        for main_did, member_dids in (groups or []):
            ms = [str(x) for x in member_dids if str(x) in by_did]
            if ms:
                merged[str(main_did)] = ms
                hidden.update(ms)
        # 卡片级 did：合并主设备 + 未绑定的设备
        want = [str(d.get("did")) for d in devices
                if str(d.get("did")) not in bound_sw
                and str(d.get("did")) not in hidden]
        # 可控的排前面，其次在线；同类内保持原顺序
        def _rank(did):
            d = by_did.get(did) or {}
            try:
                import device_spec as _S
                ctrl = 0 if _S.parse(d).has_power else 1
            except Exception:
                ctrl = 1
            try:
                import api as _A
                online = 0 if _A.is_online(d) else 1
            except Exception:
                online = 0 if d.get("isOnline") else 1
            return (ctrl, online)
        want.sort(key=_rank)
        existing = {c.did: c for c in self.page_devices.cards()}
        if any(getattr(c, "_ctx_open", False) for c in existing.values()):
            try:
                from PySide6.QtCore import QTimer as _T
                _T.singleShot(260, lambda: self.apply_devices(
                    devices, values, bindings, groups, force))
            except Exception:
                pass
            return
        if force or set(existing) != set(want):
            _pinned_game = getattr(self.page_devices, "_end_game", None)
            _pinned = False
            try:
                _pinned = (_pinned_game is not None
                           and type(_pinned_game).__name__ == "FillerBox"
                           and _pinned_game.parent() is self.page_devices.flow_host)
            except Exception:
                _pinned = False
            self.page_devices._end_game = None if _pinned else _pinned_game
            try:
                self.page_devices._hide_fillers()   # 重建前先撤掉小游戏，避免压新卡
            except Exception:
                pass
            while self.page_devices.flow.count():
                item = self.page_devices.flow.takeAt(0)
                w = item.widget() if hasattr(item, "widget") else item
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            self.page_devices._applying = True
            self._card_by_did = {}
            _n_built = 0
            for did in want:
                _n_built += 1
                d = by_did.get(did)
                if d is None:
                    continue
                members = [by_did[m] for m in targets.get(did, []) if m in by_did]
                link_members = [by_did[m] for m in merged.get(did, []) if m in by_did]
                if link_members:
                    members = link_members + [m for m in members
                                              if str(m.get("did")) not in
                                              {str(x.get("did")) for x in link_members}]
                try:
                    if members:
                        card = GroupCard(d, members, values=(values or {}).get(str(d.get("did"))))

                        card.clicked.connect(lambda _x, c=card: self.on_open(c))
                        card.toggleRequested.connect(
                            lambda d, key, on, c=card: self.toggleRequested.emit(c, str(d), key, bool(on)))
                        try:
                            card.feedback.connect(self.feedback)
                        except Exception:
                            pass
                        for m in members:
                            self._card_by_did[str(m.get("did"))] = card
                    else:
                        card = DeviceCard(d, values=(values or {}).get(str(d.get("did"))))
                        card.clicked.connect(lambda _x, c=card: self.on_open(c))
                        card.toggleRequested.connect(
                            lambda d, key, on, c=card: self.toggleRequested.emit(c, str(d), key, bool(on)))
                        try:
                            card.feedback.connect(self.feedback)
                        except Exception:
                            pass
                        card.sliderBusy.connect(self.sliderBusy.emit)
                        card.sliderCommitted.connect(
                            lambda _d, key, val, c=card: self.sliderCommitted.emit(c, key, int(val)))
                    self._card_by_did[str(did)] = card
                    self.page_devices.flow.addWidget(card)
                except Exception:
                    log.exception("构建设备卡片失败 %s", did)
                    continue

                # （已移除蓝框脉冲：会让整张卡看起来被选中）


            # 小游戏不再自动出现：用户在右键菜单里添加时才创建

            # 重建后必须让 FlowLayout 重新算一遍（否则会全部挤成一列）。
            # 此刻页面可能还没显示、宽度是旧值，所以推迟到下一轮事件循环再排。
            try:
                from PySide6.QtCore import QTimer as _T
                pg = self.page_devices
                pg._force_flow()
                _T.singleShot(0, pg._force_flow)
                _T.singleShot(80, pg._force_flow)
            except Exception:
                log.debug("重排排程失败")
            if _pinned:
                try:
                    from minigame import FillerBox
                    _g = FillerBox(self.page_devices.flow_host, variant="game")
                    _g.setFixedSize(260, 104)
                    self.page_devices.flow.addWidget(_g)
                    self.page_devices._end_game = _g
                    self.page_devices.enable_end_game(_g)
                except Exception:
                    log.debug("恢复固定小游戏失败", exc_info=True)
            try:
                self.page_devices.play_intro()
            except Exception:
                pass
            self.page_devices._applying = False
            try:
                pgd = self.page_devices
                if getattr(pgd, "_dock", None) is not None:
                    pgd.dock_host.hide()
            except Exception:
                pass
            self.page_devices.flow_host.update()
            existing = {c.did: c for c in self.page_devices.cards()}
        if not values:
            return
        # 刷新只读：整卡 blockSignals，绝不让状态回写触发控制指令
        index = getattr(self, "_card_by_did", {}) or existing
        for did, patch in values.items():
            card = index.get(str(did)) or existing.get(did)
            if card is None:
                continue
            try:
                if "online" in patch:
                    card.set_state(bool(patch["online"]))
                if isinstance(card, GroupCard):
                    card.set_values(patch, did=str(did))
                else:
                    card.set_values(patch)
            except Exception:
                log.debug("刷新卡片失败 %s", did)
