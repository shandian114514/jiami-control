# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 全部界面（JiaMi Control UI）

Apple 风：无边框圆角 + 毛玻璃（Mica）+ 连贯动画（弹性入场/淡入/推拉/悬浮上浮）。
安全：设备名一律 QLabel.textFormat=PlainText 渲染（防富文本注入）；
      所有网络在 daemon 线程执行，结果经 Signal 回主线程，绝不跨线程碰 UI。
"""
import io
import logging
import os
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")   # PySide6 6.12 不带字体

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation,
                            QRect, QTimer, QUrl, Qt, Signal)
from PySide6.QtGui import (QColor, QIcon, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPalette, QPixmap)
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGraphicsBlurEffect,
                               QGraphicsDropShadowEffect, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QLineEdit, QScroller, QSlider,
                               QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CardWidget, CaptionLabel, FluentIcon,
                            FluentWindow, FlowLayout, NavigationItemPosition,
                            NavigationPushButton, PushButton, ScrollArea,
                            SubtitleLabel, SwitchButton, TitleLabel, isDarkTheme)

try:                                  # 摄像头真画面：QtMultimedia（Win 上走 ffmpeg 后端，支持 RTSP/HTTP）
    from PySide6.QtMultimedia import QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    MEDIA_OK = True
except Exception:
    QMediaPlayer = QVideoWidget = None
    MEDIA_OK = False

import api as A
import qrcode
from ac_panel import AcPanel
from mijiaAPI import mijiaAPI

log = logging.getLogger("ui")

ICON_PATH = Path(__file__).with_name("assets") / "app.ico"


def app_icon() -> QIcon:
    """窗口图标：优先 assets/app.ico"""
    if ICON_PATH.exists():
        ic = QIcon(str(ICON_PATH))
        if not ic.isNull():
            return ic
    return QIcon()


# ---------------- 通用小工具 ----------------
def plain_label(text="", parent=None, cls=BodyLabel):
    """统一出口：禁用富文本，防设备名注入（要求：setPlainText 语义）"""
    lb = cls(text, parent)
    lb.setTextFormat(Qt.TextFormat.PlainText)
    return lb


def shadow(widget, blur=26, dy=6, alpha=60):
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    eff.setColor(QColor(15, 23, 42, alpha))
    widget.setGraphicsEffect(eff)
    return eff


def fade_widget(widget, start=0.0, end=1.0, ms=260):
    eff = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


def elastic_in(widget, ms=460):
    """登录窗：由中心弹性放大 + 淡入（OutBack）"""
    geo = widget.geometry()
    small = QRect(geo.center().x() - int(geo.width() * 0.86 / 2),
                  geo.center().y() - int(geo.height() * 0.86 / 2),
                  int(geo.width() * 0.86), int(geo.height() * 0.86))
    anim = QPropertyAnimation(widget, b"geometry", widget)
    anim.setDuration(ms)
    anim.setStartValue(small)
    anim.setEndValue(geo)
    anim.setEasingCurve(QEasingCurve.Type.OutBack)
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    fade_widget(widget, 0.0, 1.0, ms)
    return anim


def enable_smooth_scroll(scroll: ScrollArea):
    """桌面端只用系统滚轮滚动；QScroller 的手势会抢鼠标、造成拖动粘滞/拖影，故不启用"""
    try:
        scroll.setWidgetResizable(True)
        scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    except Exception:
        log.debug("滚动区优化不可用")


def clear_layout(layout):
    """清空布局：兼容 QLayoutItem 与 qfluentwidgets FlowLayout.takeAt 直接返回控件两种情况"""
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget() if hasattr(item, "widget") else item
        if w is not None:
            w.deleteLater()


class Bridge(QObject):
    qr = Signal(str)                 # 登录页：出码
    ok = Signal()                    # 登录页：登录成功
    loaded = Signal(object)
    set_done = Signal(str, bool)
    set_fail = Signal(str, str)
    scene_done = Signal(str)
    scene_fail = Signal(str, str)
    err = Signal(str)


bridge = Bridge()

# 库只把二维码打印到终端：截住 loginUrl 交给登录页
QR_URL: list = []
mijiaAPI._print_qr = staticmethod(
    lambda loginurl, box_size=10: (QR_URL.append(loginurl), bridge.qr.emit(loginurl)))


def toast(win, text, ok=True):
    try:
        from qfluentwidgets import InfoBar, InfoBarPosition
        (InfoBar.success if ok else InfoBar.error)(
            "嘉米智控", text, duration=1800, position=InfoBarPosition.TOP_RIGHT, parent=win)
    except Exception:
        log.info("%s", text)


# ==================== 登录页 ====================
class LoginWindow(QWidget):
    done = Signal()
    DBJ = "JiaMiControl"                     # objectName（便于样式）

    def __init__(self, api: mijiaAPI):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)   # 无边框圆角窗
        self.api = api
        self.setObjectName("loginWin")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowIcon(app_icon())
        self.setFixedSize(470, 710)
        self._drag = None
        self._expire = QTimer(self)
        self._expire.setSingleShot(True)
        self._expire.timeout.connect(self._on_expired)
        self._build()
        self._center()
        bridge.qr.connect(self._show_qr)
        bridge.ok.connect(self._on_ok)
        bridge.err.connect(self._on_err)
        QTimer.singleShot(120, lambda: (elastic_in(self), self.start()))

    # ---- 背景：圆角渐变 + 手绘卡片投影（不用 QGraphicsEffect，避免半透明窗合成丢图） ----
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(0, 0, -1, -1), 22, 22)
        g = QLinearGradient(0, 0, 0, self.height())
        if isDarkTheme():
            g.setColorAt(0, QColor("#1B1C22"))
            g.setColorAt(1, QColor("#242634"))
        else:
            g.setColorAt(0, QColor("#F6F8FC"))
            g.setColorAt(1, QColor("#E8EDF6"))
        p.fillPath(path, g)
        # 卡片柔和投影（多层半透明圆角矩形模拟 blur）
        if getattr(self, "card", None) is not None:
            r = self.card.geometry()
            for i in range(16, 0, -1):
                alpha = max(3, int(26 * (1 - i / 16)))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(15, 23, 42, alpha))
                p.drawRoundedRect(r.adjusted(-i, -i + 10, i, i + 10), 18 + i, 18 + i)
        p.end()

    # ---- 无边框拖拽 ----
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            wh = self.windowHandle()
            if wh is not None and hasattr(wh, "startSystemMove"):
                wh.startSystemMove()          # 交给系统拖动：无拖影、跟手
                return
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(46, 22, 46, 18)
        outer.setSpacing(0)

        top = QHBoxLayout()
        top.addStretch(1)
        close = PushButton("✕", self)
        close.setFixedSize(34, 34)
        close.setStyleSheet("PushButton{border:none;background:transparent;font-size:15px;}")
        close.clicked.connect(self.close)
        top.addWidget(close)
        outer.addLayout(top)
        outer.addStretch(1)

        badge = QLabel("🏠", self)
        badge.setFixedSize(88, 88)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet("font-size:42px;background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
                            "stop:0 #3B82F6,stop:1 #60A5FA);border-radius:26px;")
        outer.addWidget(badge, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(22)

        title = TitleLabel("嘉米智控", self)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size:44px;font-weight:bold;letter-spacing:6px;")
        outer.addWidget(title, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(8)

        sub = SubtitleLabel("米家设备桌面控制端", self)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(sub, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(4)

        tag = CaptionLabel("第三方非官方开源工具", self)
        tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tag.setStyleSheet("color:#9CA3AF;")
        outer.addWidget(tag, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(24)

        # 二维码白卡
        self.card = CardWidget(self)
        self.card.setFixedSize(322, 314)
        self.card.setStyleSheet("CardWidget{background:#FFFFFF;border:1px solid #E5E7EB;"
                                "border-radius:18px;}")
        self._card_shadow = None       # 阴影改由父窗 paintEvent 手绘（见上），此处留空避免特效合成问题
        outer.addWidget(self.card, 0, Qt.AlignmentFlag.AlignCenter)

        self.qr_label = QLabel(self.card)
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setGeometry(0, 0, 322, 314)
        self.qr_label.setStyleSheet("background:transparent;border-radius:18px;")

        # 过期遮罩（半透明毛玻璃 + 大号“点击刷新”）
        self.mask = QWidget(self.card)
        self.mask.setGeometry(0, 0, 322, 314)
        self.mask.setStyleSheet("background:rgba(17,24,39,150);border-radius:18px;")
        self.mask.hide()
        mv = QVBoxLayout(self.mask)
        mv.setContentsMargins(20, 20, 20, 20)
        mv.addStretch(1)
        tip = plain_label("二维码已失效", self.mask, SubtitleLabel)
        tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tip.setStyleSheet("color:#F9FAFB;font-size:20px;font-weight:600;background:transparent;")
        mv.addWidget(tip)
        mv.addSpacing(16)
        refresh = PushButton("点击刷新", self.mask)
        refresh.setFixedSize(160, 42)
        refresh.clicked.connect(self.start)
        mv.addWidget(refresh, 0, Qt.AlignmentFlag.AlignCenter)
        mv.addStretch(1)

        outer.addSpacing(16)
        self.hint = plain_label("请使用米家 App 扫码登录", self, BodyLabel)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addStretch(1)

        foot = CaptionLabel("开源项目 · 第三方非官方工具", self)
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        foot.setStyleSheet("color:#9CA3AF;font-size:12px;")
        outer.addWidget(foot, 0, Qt.AlignmentFlag.AlignCenter)

    def _center(self):
        geo = QApplication.primaryScreen().geometry()
        self.move((geo.width() - self.width()) // 2, (geo.height() - self.height()) // 2)

    # ---- 登录流程 ----
    def start(self):
        self.mask.hide()
        try:
            self.qr_label.setGraphicsEffect(None)
        except Exception:
            pass
        self.hint.setStyleSheet("")
        self.hint.setText("请使用米家 App 扫码登录")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            if self.api.available and self.api.auth_data:
                bridge.ok.emit()
            elif self.api.auth_data:
                self.api.login()
                bridge.ok.emit()
            else:
                self.api.QRlogin()
                bridge.ok.emit()
        except Exception as e:
            log.exception("登录失败")
            bridge.err.emit(str(e))

    def _show_qr(self, url: str):
        try:
            buf = io.BytesIO()
            qrcode.make(url, box_size=6, border=2).save(buf, "PNG")
            pix = QPixmap.fromImage(QImage.fromData(buf.getvalue())).scaled(
                248, 248, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            self.mask.hide()
            self.qr_label.setPixmap(pix)
            self.hint.setText("请使用米家 App 扫码登录（约 2 分钟内有效）")
            self._expire.start(120_000)              # 2 分钟后自动进入失效态
        except Exception:
            log.exception("二维码渲染失败")
            self._on_expired()

    def _on_expired(self):
        self.mask.show()
        blur = QGraphicsBlurEffect(self.qr_label)
        blur.setBlurRadius(9)
        self.qr_label.setGraphicsEffect(blur)
        self.hint.setText("二维码已失效，请在卡片上点击刷新")

    def _on_ok(self):
        self._expire.stop()
        self.hint.setStyleSheet("color:#16A34A;font-weight:600;")
        self.hint.setText("✓ 扫描成功，正在登录...")
        # 卡片缩小淡出 -> 通知主窗口
        eff = QGraphicsOpacityEffect(self.card)
        self.card.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", self)
        anim.setDuration(260)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)
        anim.finished.connect(self.done.emit)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _on_err(self, msg: str):
        self.hint.setStyleSheet("color:#DC2626;")
        self.hint.setText(f"登录失败：{msg}")
        if "超时" in msg or "timeout" in msg.lower():
            self._on_expired()


# ==================== 设备卡片 ====================
# ==================== 简笔画图标（1.6px 细线，不用 emoji） ====================
def line_icon(kind: str, size: int = 20, color: str = "#6B7280") -> QIcon:
    from PySide6.QtGui import QPen
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    s = float(size)

    def r(x1, y1, x2, y2, rad=2.0):
        p.drawRoundedRect(int(s * x1), int(s * y1), int(s * (x2 - x1)),
                          int(s * (y2 - y1)), rad, rad)

    if kind == "light":                       # 灯泡 + 灯座
        p.drawEllipse(int(s * .28), int(s * .16), int(s * .44), int(s * .40))
        p.drawLine(int(s * .40), int(s * .68), int(s * .60), int(s * .68))
        p.drawLine(int(s * .44), int(s * .80), int(s * .56), int(s * .80))
    elif kind == "switch":                    # 插头
        r(.24, .30, .76, .70, 3)
        p.drawLine(int(s * .38), int(s * .30), int(s * .38), int(s * .16))
        p.drawLine(int(s * .62), int(s * .30), int(s * .62), int(s * .16))
        p.drawLine(int(s * .50), int(s * .70), int(s * .50), int(s * .86))
    elif kind == "ac":                        # 空调横条
        r(.14, .30, .86, .56, 2)
        for x in (.28, .50, .72):
            p.drawLine(int(s * x), int(s * .66), int(s * x), int(s * .82))
    elif kind == "camera":                    # 摄像机
        r(.14, .34, .66, .72, 2)
        p.drawPolyline([QPoint(int(s * .66), int(s * .40)), QPoint(int(s * .86), int(s * .26)),
                        QPoint(int(s * .86), int(s * .80)), QPoint(int(s * .66), int(s * .66))])
    elif kind == "speaker":                   # 音箱
        r(.34, .12, .66, .88, 3)
        p.drawEllipse(int(s * .44), int(s * .30), int(s * .12), int(s * .12))
    elif kind == "router":                    # 路由器 + 信号
        r(.16, .62, .84, .82, 2)
        p.drawArc(int(s * .30), int(s * .18), int(s * .40), int(s * .40), 200 * 16, 140 * 16)
        p.drawArc(int(s * .40), int(s * .30), int(s * .20), int(s * .20), 200 * 16, 140 * 16)
    elif kind == "sensor":                    # 传感器 + 波纹
        p.drawEllipse(int(s * .26), int(s * .38), int(s * .26), int(s * .26))
        p.drawArc(int(s * .50), int(s * .22), int(s * .30), int(s * .58), 300 * 16, 120 * 16)
    elif kind == "curtain":                   # 窗帘
        p.drawLine(int(s * .16), int(s * .16), int(s * .84), int(s * .16))
        p.drawLine(int(s * .30), int(s * .16), int(s * .24), int(s * .84))
        p.drawLine(int(s * .70), int(s * .16), int(s * .76), int(s * .84))
        p.drawLine(int(s * .24), int(s * .84), int(s * .76), int(s * .84))
    elif kind == "watch":                     # 手表
        r(.34, .30, .66, .70, 3)
        p.drawLine(int(s * .42), int(s * .30), int(s * .42), int(s * .12))
        p.drawLine(int(s * .58), int(s * .30), int(s * .58), int(s * .12))
        p.drawLine(int(s * .42), int(s * .70), int(s * .42), int(s * .88))
        p.drawLine(int(s * .58), int(s * .70), int(s * .58), int(s * .88))
    elif kind == "scale":                     # 体脂秤
        r(.14, .30, .86, .74, 3)
        p.drawEllipse(int(s * .42), int(s * .44), int(s * .16), int(s * .16))
    else:                                     # 兜底盒子
        r(.18, .26, .82, .76, 2)
        p.drawLine(int(s * .18), int(s * .50), int(s * .82), int(s * .50))
    p.end()
    return QIcon(pm)


class DeviceCard(CardWidget):
    """极简单列细行：细线图标 + 名称 + 状态 + 控件（无阴影特效，滚动不卡、不重叠）"""

    def __init__(self, d, on_toggle, on_open, parent=None):
        super().__init__(parent)
        self.did = d["did"]
        self.name = A.zh_name(d)
        self.kind = A.bucket(d)
        self.on_toggle = on_toggle
        self.on_open = on_open
        self.vals = {}
        self.setFixedHeight(64)
        self.setStyleSheet(
            "CardWidget{background:#FFFFFF;border:1px solid #EAEDF2;border-radius:10px;}"
            "CardWidget:hover{background:#F7F9FB;border-color:#D8E0E8;}")

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(12)

        ic = QLabel(self)
        ic.setFixedSize(22, 22)
        ic.setPixmap(line_icon(self.kind).pixmap(20, 20))
        ic.setStyleSheet("background:transparent;")
        lay.addWidget(ic)

        self.title = plain_label(self.name, self, BodyLabel)
        lay.addWidget(self.title, 1)
        self.status = plain_label("在线" if d.get("isOnline") else "离线",
                                  self, CaptionLabel)
        self.status.setStyleSheet("color:#9CA3AF;")
        lay.addWidget(self.status)

        self.switch = None
        self.value = None
        if self.kind in ("light", "switch"):
            self.switch = SwitchButton(self)
            if hasattr(self.switch, "setOnText"):
                self.switch.setOnText("开")
                self.switch.setOffText("关")
            self.switch.checkedChanged.connect(lambda v: self.on_toggle(self, v))
            lay.addWidget(self.switch)
        elif self.kind == "sensor":
            self.value = SubtitleLabel("—", self)
            self.value.setStyleSheet("font-size:16px;font-weight:600;color:#0EA5E9;")
            lay.addWidget(self.value)
        elif self.kind == "camera":
            tag = CaptionLabel("● LIVE", self)
            tag.setStyleSheet("color:#EF4444;font-weight:600;background:transparent;")
            lay.addWidget(tag)
        elif self.kind == "ac":
            self.value = SubtitleLabel("…", self)
            self.value.setStyleSheet("font-size:15px;font-weight:600;color:#0284C7;")
            lay.addWidget(self.value)

        if self.kind in ("ac", "camera"):
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if self.kind in ("ac", "camera"):
            self.on_open(self)
        super().mouseReleaseEvent(e)

    # 刷新只改这些
    def set_online(self, online):
        txt = "在线" if online else "离线"
        if self.status.text() != txt:
            self.status.setText(txt)
            self.status.setStyleSheet("color:#9CA3AF;" if online else "color:#D1D5DB;")

    def set_on(self, on):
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
            txt = f"{t}°C" if t is not None else "…"
        else:
            txt = f"{t}°C" if t is not None else (f"{h}%" if h is not None else "—")
        if self.value.text() != txt:
            self.value.setText(txt)


class RoomCard(CardWidget):
    def __init__(self, name, count, on_click=None, parent=None):
        super().__init__(parent)
        self._on_click = on_click
        self.setFixedHeight(56)
        self.setStyleSheet(
            "CardWidget{background:#FFFFFF;border:1px solid #EAEDF2;border-radius:10px;}"
            "CardWidget:hover{background:#F7F9FB;border-color:#D8E0E8;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.addWidget(plain_label(name, self, BodyLabel), 1)
        lay.addWidget(CaptionLabel(f"{count} 台设备", self))
        if on_click:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if self._on_click:
            self._on_click()
        super().mouseReleaseEvent(e)


class SceneRow(CardWidget):
    def __init__(self, s, on_run, parent=None):
        super().__init__(parent)
        self.setFixedHeight(78)
        shadow(self, 18, 3, 40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 10, 14, 10)
        lay.addWidget(plain_label(str(s.get("name", "场景")), self, BodyLabel), 1)
        btn = PushButton("▶ 执行", self)
        btn.setFixedWidth(96)
        btn.clicked.connect(lambda: on_run(s))
        lay.addWidget(btn)


# ==================== 空调抽屉 ====================
# ==================== 摄像头大窗（真画面） ====================
class CameraDialog(QDialog):
    """优先播放用户配置的流（RTSP/HTTP-MJPEG，QtMultimedia/ffmpeg 后端）；
    未配置时给出输入框，保存后立即播放；无多媒体后端则优雅降级为说明面板。"""

    def __init__(self, parent, card: DeviceCard, cfg: dict):
        super().__init__(parent)
        self.card = card
        self.cfg = cfg
        self.player = None
        self.video = None
        self.setWindowTitle(card.name)
        self.resize(820, 560)
        self.setStyleSheet("background:#0B0F14;")

        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        head.addWidget(plain_label(card.name, self, SubtitleLabel))
        head.addStretch(1)
        self.live = QLabel("● LIVE", self)
        self.live.setStyleSheet("color:#EF4444;font-weight:700;font-size:15px;")
        head.addWidget(self.live)
        lay.addLayout(head)

        self.video = QVideoWidget(self) if MEDIA_OK else None
        if self.video is not None:
            self.video.setMinimumHeight(380)
            self.video.setStyleSheet("background:#000000;border-radius:12px;")
            lay.addWidget(self.video, 1)
        else:
            panel = QLabel("当前环境缺少 QtMultimedia，无法播放视频流。\n请在米家 App 内查看。", self)
            panel.setAlignment(Qt.AlignmentFlag.AlignCenter)
            panel.setStyleSheet("color:#9CA3AF;font-size:15px;background:#111827;"
                                "border-radius:12px;")
            panel.setMinimumHeight(360)
            lay.addWidget(panel, 1)

        row = QHBoxLayout()
        self.url = QLineEdit(self.cfg.get("streams", {}).get(card.did, ""), self)
        self.url.setPlaceholderText("粘贴 RTSP / HTTP 流地址（如 rtsp://… 或 http://…/mjpeg）")
        self.url.setMinimumHeight(36)
        row.addWidget(self.url, 1)
        play = PushButton("保存并播放", self)
        play.clicked.connect(self._apply_url)
        row.addWidget(play)
        replay = PushButton("重连", self)
        replay.clicked.connect(self._start)
        row.addWidget(replay)
        lay.addLayout(row)

        tip = CaptionLabel("米家摄像头不开放桌面直连拉流；可先用 go2rtc / Home Assistant 转出 RTSP 再填入这里", self)
        tip.setStyleSheet("color:#6B7280;")
        lay.addWidget(tip)
        QTimer.singleShot(150, self._start)

    # ---- 播放控制 ----
    def _apply_url(self):
        url = self.url.text().strip()
        self.cfg.setdefault("streams", {})[self.card.did] = url
        A.save_cfg(self.cfg)
        self._start()

    def _start(self):
        if not MEDIA_OK or self.video is None:
            return
        url = self.cfg.get("streams", {}).get(self.card.did, "").strip()
        if not url:
            self.live.setText("● 未配置流")
            self.live.setStyleSheet("color:#9CA3AF;font-weight:700;font-size:15px;")
            return
        try:
            if self.player is not None:
                self.player.stop()
                self.player.deleteLater()
            self.player = QMediaPlayer(self)
            self.player.setVideoOutput(self.video)
            self.player.errorOccurred.connect(self._on_error)
            self.player.setSource(QUrl(url))
            self.player.play()
            self.live.setText("● LIVE")
            self.live.setStyleSheet("color:#EF4444;font-weight:700;font-size:15px;")
        except Exception:
            log.exception("摄像头流播放失败")
            self._on_error()

    def _on_error(self, *_):
        self.live.setText("● 连接失败")
        self.live.setStyleSheet("color:#F59E0B;font-weight:700;font-size:15px;")

    def closeEvent(self, e):
        if self.player is not None:
            try:
                self.player.stop()
            except Exception:
                pass
        super().closeEvent(e)


# ==================== 快捷键设置页 ====================
class HotkeyBox(PushButton):
    """点一下开始录制，下一个按键组合被捕获"""
    captured = Signal(str)

    def __init__(self, combo: str, parent=None, width: int = 220, height: int = 38,
                 placeholder: str = "点击录制"):
        super().__init__(parent)
        self.setFixedSize(width, height)
        try:
            from qfluentwidgets import isDarkTheme as _idt
            _fg = "#F2F5FA" if _idt() else "#0B0F17"
        except Exception:
            _fg = "#F2F5FA"
        self.setStyleSheet(
            f"PushButton{{font-size:11px;border-radius:8px;color:{_fg};}}"
            f"QPushButton{{color:{_fg};}}"
            f"PushButton:hover{{color:{_fg};}}")
        try:
            _pal = self.palette()
            _pal.setColor(QPalette.ColorRole.ButtonText, QColor(_fg))
            self.setPalette(_pal)
        except Exception:
            pass
        self._orig = combo or ""
        self._placeholder = placeholder
        self.setText(combo or placeholder)
        self._recording = False
        self._keys = []
        self.clicked.connect(self._start_record)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _start_record(self):
        self._recording = True
        self._keys = []
        self.setText("请按下快捷键…")
        self.setFocus()

    def _cancel(self):
        """Esc / 失焦：退回原值，别卡在录制态"""
        self._recording = False
        self._keys = []
        self.setText(self._orig or self._placeholder)

    def focusOutEvent(self, e):
        if self._recording:
            self._cancel()
        super().focusOutEvent(e)

    def keyPressEvent(self, e):
        if not self._recording:
            return super().keyPressEvent(e)
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self._cancel()
            return
        mods = e.modifiers()
        parts = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")
        name = self._key_name(k)
        if name and name not in ("Ctrl", "Alt", "Shift", "Win"):
            parts.append(name)
            combo = "+".join(parts)
            self._recording = False
            self.setText(combo)
            self.captured.emit(combo)
        else:
            self.setText("+".join(parts + ["…"]))

    @staticmethod
    def _key_name(k):
        if 65 <= k <= 90:
            return chr(k)
        if 48 <= k <= 57:
            return chr(k)
        m = {Qt.Key.Key_F1: "F1", Qt.Key.Key_F2: "F2", Qt.Key.Key_F3: "F3",
             Qt.Key.Key_F4: "F4", Qt.Key.Key_F5: "F5", Qt.Key.Key_F6: "F6",
             Qt.Key.Key_F7: "F7", Qt.Key.Key_F8: "F8", Qt.Key.Key_F9: "F9",
             Qt.Key.Key_F10: "F10", Qt.Key.Key_F11: "F11", Qt.Key.Key_F12: "F12",
             Qt.Key.Key_Space: "Space", Qt.Key.Key_Return: "Enter",
             Qt.Key.Key_Tab: "Tab", Qt.Key.Key_Escape: "Esc"}
        return m.get(k, "")


# ==================== 主窗口 ====================
class MainWindow(FluentWindow):
    def __init__(self, api: mijiaAPI, ctrl: A.Controller, cfg: dict,
                 on_logout, on_hotkeys_changed):
        super().__init__()
        self.api = api
        self.ctrl = ctrl
        self.cfg = cfg
        self.on_logout = on_logout
        self.on_hotkeys_changed = on_hotkeys_changed
        self.cards = {}
        self.PROPS = {}
        self.is_refreshing = False
        self._sig = ""
        self._static = False
        self._scenes = []
        self._all_devs = []
        self._room = None                 # 当前房间筛选（None=全部）
        self._room_dids = set()
        self._net_lock = threading.Lock()  # 串行化网络调用（requests.Session 非线程安全）
        self._prop_fail = {}              # did -> 下次重试时间戳（规格拉取失败冷却，防刷接口）
        self._wraps = []                  # 各页居中内容容器（resizeEvent 统一算宽）

        self.setWindowTitle("嘉米智控")
        self.resize(1100, 750)
        self.setObjectName("mainWin")
        self.setWindowIcon(app_icon())
        # Mica 在部分显卡/远程桌面下会导致拖动与滚动拖影，这里直接关掉，用纯色背景
        try:
            self.setMicaEffectEnabled(False)
        except Exception:
            pass

        self._build_pages()
        self._build_nav()
        try:
            bg = "#1F1F22" if isDarkTheme() else "#F5F7FA"
            self.stackedWidget.setStyleSheet(f"background:{bg};")
            self.stackedWidget.setAutoFillBackground(True)
        except Exception:
            pass
        self._drawer = None

        bridge.loaded.connect(self._on_loaded)
        bridge.set_done.connect(self._on_set_done)
        bridge.set_fail.connect(lambda n, e: (toast(self, f"{n} 失败：{e}", False),
                                              self.refresh()))
        bridge.scene_done.connect(lambda n: toast(self, f"✔ 已执行场景：{n}"))
        bridge.scene_fail.connect(lambda n, e: toast(self, f"场景失败：{n}｜{e}", False))
        bridge.err.connect(lambda e: toast(self, f"刷新失败：{e}", False))

        self.timer = QTimer(self)
        self.timer.setInterval(5000)                 # 5 秒状态同步
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(200, self.refresh)

    # ---- 页面 ----
    def _scroll_page(self, builder, name):
        page = QWidget()
        page.setObjectName(name)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        builder(body)
        sa = ScrollArea(page)
        sa.setWidget(body)
        sa.setWidgetResizable(True)
        bg = "#1F1F22" if isDarkTheme() else "#F5F7FA"
        page.setStyleSheet(f"background:{bg};")
        body.setStyleSheet(f"background:{bg};")
        sa.setStyleSheet(f"ScrollArea{{background:{bg};border:none;}}")
        sa.viewport().setStyleSheet(f"background:{bg};")
        sa.viewport().setAutoFillBackground(True)
        enable_smooth_scroll(sa)
        lay.addWidget(sa)
        return page

    def _build_pages(self):
        def centered(box, width=760):
            """居中的定宽内容区：宽度由 resizeEvent 按窗口重算，绝不被拉伸挤歪"""
            wrap = QWidget()
            wrap.setFixedWidth(width)
            self._wraps.append(wrap)
            row = QHBoxLayout()
            row.setContentsMargins(28, 0, 28, 0)
            row.addStretch(1)
            row.addWidget(wrap)
            row.addStretch(1)
            box.addLayout(row)
            return wrap

        def page_head(box, body, title, right_widget=None):
            head = QHBoxLayout()
            head.setContentsMargins(28, 18, 28, 4)
            lb = BodyLabel(title, body)
            lb.setStyleSheet("font-size:16px;font-weight:600;")
            head.addWidget(lb)
            head.addStretch(1)
            if right_widget is not None:
                head.addWidget(right_widget)
            tiny = CaptionLabel(A.ANTI_RESALE, body)
            tiny.setStyleSheet("color:#D9DEE5;font-size:9px;")
            head.addWidget(tiny)
            box.addLayout(head)
            return lb

        def home(body):
            box = QVBoxLayout(body)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            self.filter_btn = PushButton("", body)
            self.filter_btn.setVisible(False)
            self.filter_btn.clicked.connect(self._clear_filter)
            self.page_title = page_head(box, body, "设备", self.filter_btn)
            self.loading = CaptionLabel("加载中…", body)
            self.loading.setStyleSheet("color:#9CA3AF;")
            box.addWidget(self.loading, 0, Qt.AlignmentFlag.AlignCenter)
            wrap = centered(box)
            self.list_box = QVBoxLayout(wrap)
            self.list_box.setSpacing(6)
            self.list_box.setContentsMargins(0, 6, 0, 6)
            box.addStretch(1)

        def rooms(body):
            box = QVBoxLayout(body)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            self.room_title = page_head(box, body, "房间")
            wrap = centered(box)
            self.room_flow = QVBoxLayout(wrap)
            self.room_flow.setSpacing(6)
            self.room_flow.setContentsMargins(0, 6, 0, 6)
            box.addStretch(1)

        def scenes(body):
            box = QVBoxLayout(body)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            self.scene_title = page_head(box, body, "手动场景")
            wrap = centered(box)
            self.scene_box = QVBoxLayout(wrap)
            self.scene_box.setContentsMargins(0, 6, 0, 6)
            self.scene_box.setSpacing(8)
            self.scene_hint = CaptionLabel("加载中…", body)
            self.scene_box.addWidget(self.scene_hint)
            self.scene_box.addStretch(1)
            box.addStretch(1)

        def hotkeys(body):
            box = QVBoxLayout(body)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            page_head(box, body, "全局快捷键")
            wrap = centered(box)
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(0, 8, 0, 8)
            lay.setSpacing(14)
            lay.addWidget(CaptionLabel("点击右侧按钮后直接按下组合键即可录制（保存后立即生效）", body))
            self.hk_boxes = {}
            for action, combo in self.cfg["hotkeys"].items():
                row = QHBoxLayout()
                row.addWidget(plain_label(A.ACTION_CN.get(action, action), body, BodyLabel), 1)
                box_ = HotkeyBox(combo, body)
                box_.captured.connect(lambda c, a=action: self._set_hotkey(a, c))
                row.addWidget(box_)
                self.hk_boxes[action] = box_
                lay.addLayout(row)
            lay.addStretch(1)
            lay.addWidget(CaptionLabel("热键需要系统允许全局钩子；若被安全软件拦截，界面会提示", body))
            box.addStretch(1)

        self.home_page = self._scroll_page(home, "homePage")
        self.room_page = self._scroll_page(rooms, "roomPage")
        self.scene_page = self._scroll_page(scenes, "scenePage")
        self.hotkey_page = self._scroll_page(hotkeys, "hotkeyPage")

    def _build_nav(self):
        nav = self.navigationInterface
        nav.setExpandWidth(228)
        nav.addItemHeader("嘉米智控")
        self.addSubInterface(self.home_page, FluentIcon.HOME, "设备首页")
        self.addSubInterface(self.room_page, FluentIcon.FOLDER, "房间分类")
        self.addSubInterface(self.scene_page, FluentIcon.PLAY, "手动场景")
        self.addSubInterface(self.hotkey_page, FluentIcon.SETTING, "快捷键设置")
        try:
            nav.addWidget("logout", NavigationPushButton(FluentIcon.POWER_BUTTON, "退出登录", False),
                          onClick=self.logout, position=NavigationItemPosition.BOTTOM)
            nav.addUserCard("user", FluentIcon.PEOPLE, "本地账号", "嘉米智控",
                            position=NavigationItemPosition.BOTTOM)
            nav.expand(useAni=False)
        except Exception:
            log.exception("导航底部控件添加失败")
        # 切页：横向轻推动画（移动而非透明度特效，避免整页重绘卡顿）
        try:
            self.stackedWidget.currentChanged.connect(self._slide_current)
        except Exception:
            pass
        self._net_lock = threading.Lock()          # 串行化网络调用：requests.Session 非线程安全

    def _slide_current(self, *_):
        try:
            w = self.stackedWidget.currentWidget()
            if not w:
                return
            w.move(36, 0)
            a = QPropertyAnimation(w, b"pos", w)
            a.setDuration(200)
            a.setStartValue(QPoint(36, 0))
            a.setEndValue(QPoint(0, 0))
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
            w._slide_anim = a
        except Exception:
            pass

    def _fade_current(self, *_):
        try:
            w = self.stackedWidget.currentWidget()
            if w:
                fade_widget(w, 0.0, 1.0, 240)
        except Exception:
            pass

    # ---- 数据同步 ----
    def refresh(self):
        if self.is_refreshing:
            return
        self.is_refreshing = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            with self._net_lock:                       # 先把设备列表拿到，界面立刻有内容
                devs = self.api.get_devices_list()
            bridge.loaded.emit({"devs": devs, "keys": [], "vals": []})

            keys, batch = [], []
            with self._net_lock:                       # 再补 siid/piid 并批量读值
                now = time.time()
                for d in devs:
                    if A.bucket(d) not in ("light", "switch", "sensor", "ac"):
                        continue
                    if self._prop_fail.get(d["did"], 0) > now:
                        continue                       # 规格失败冷却中，跳过
                    m = self.PROPS.get(d["did"])
                    if m is None:
                        m = self._build_props(d)
                        if not m:
                            self._prop_fail[d["did"]] = now + 600   # 10 分钟后再试
                            continue
                        self.PROPS[d["did"]] = m
                    for tag, param in m.items():
                        keys.append((d["did"], tag))
                        batch.append(param)
                vals = self.api.get_devices_prop(batch) if batch else []
            payload = {"devs": devs, "keys": keys, "vals": vals}
            if not self._static:
                payload["rooms"] = self.api.get_homes_list()
                payload["scenes"] = self.api.get_scenes_list()
            bridge.loaded.emit(payload)
        except Exception as e:
            log.exception("刷新失败")
            bridge.err.emit(str(e))
            bridge.loaded.emit(None)

    def _build_props(self, d):
        try:
            dev = self.ctrl.dev(d["did"])
        except Exception:
            log.exception("设备规格获取失败: %s", A.zh_name(d))
            return None
        pl = dev.prop_list
        m = {}

        def put(tag, key):
            if key in pl and "siid" in pl[key].method and "piid" in pl[key].method:
                m[tag] = {"did": dev.did, "siid": pl[key].method["siid"],
                          "piid": pl[key].method["piid"]}

        put("on", "on")
        if "on" not in m:
            k = A.first_on_key(pl)
            if k:
                put("on", k)
        put("temp", "temperature")
        put("hum", "relative-humidity")
        if "hum" not in m:
            put("hum", "relative_humidity")
        return m

    def _on_loaded(self, payload):
        self.is_refreshing = False
        if not payload:
            return
        if "ac" in payload:                      # 空调面板回读
            did, t, on, mode, fan = payload["ac"]
            if self._drawer and self._drawer.card.did == did:
                self._drawer.apply_state(t, on, mode, fan)
            return
        devs = payload["devs"]
        self._all_devs = devs
        shown = self._shown_devs(devs)                 # 房间筛选在此生效
        sig = (self._room or "") + "|" + "|".join(d["did"] for d in shown)
        if sig != self._sig:
            self._rebuild(shown)
            self._sig = sig
        else:
            for d in devs:
                c = self.cards.get(d["did"])
                if c:
                    c.set_online(A.is_online(d))
        for (did, tag), item in zip(payload.get("keys", []), payload.get("vals", []) or []):
            c = self.cards.get(did)
            if not c or not isinstance(item, dict) or item.get("code", 0) != 0:
                continue
            v = item.get("value")
            if tag == "on":
                c.set_on(bool(v))
            else:
                c.vals[tag] = v
        for c in self.cards.values():
            c.set_temp()
        if "rooms" in payload:
            self._homes = payload["rooms"] or []
            self._build_rooms(self._homes)
        if "scenes" in payload:
            self._scenes = payload["scenes"] or []
            self._build_scenes()
            if not self._static:
                self._static = True

    def _rebuild(self, devs):
        if self._drawer is not None:              # 重建前先收掉抽屉，避免引用已删除卡片
            self._drawer.hide()
            self._drawer.deleteLater()
            self._drawer = None
        clear_layout(self.list_box)
        self.cards.clear()
        for d in devs:
            card = DeviceCard(d, self._toggle, self._open_card)
            self.list_box.addWidget(card)
            self.cards[d["did"]] = card
        self.list_box.addStretch(1)
        if hasattr(self, "loading"):
            self.page_title.setText(f"设备 · {len(devs)}" if devs else "设备")
            self.loading.setVisible(not devs)
            if not devs:
                self.loading.setText("没有设备（或该房间暂无设备）")

    def _build_rooms(self, homes):
        clear_layout(self.room_flow)
        try:
            self.room_title.setText("房间 · " + str(sum(len((r.get('dids') or [])) for h in (homes or []) for r in (h.get('roomlist') or []) if isinstance(r, dict))) + " 台设备")
        except Exception:
            pass
        for h in homes or []:
            for r in (h.get("roomlist") or []):
                if isinstance(r, dict):
                    name = str(r.get("name", "房间"))
                    dids = r.get("dids") or []
                    self.room_flow.addWidget(
                        RoomCard(name, len(dids),
                                 on_click=lambda n=name, d=list(dids): self._filter_room(n, d)))

    # ---- 房间筛选 ----
    def _shown_devs(self, devs):
        """在线设备排最前，其余按名称排序（顺序稳定，避免刷新跳动）"""
        ordered = sorted(devs, key=lambda d: (not d.get("isOnline"), A.zh_name(d)))
        if self._room is None:
            return ordered
        return [d for d in ordered if d["did"] in self._room_dids]

    def _filter_room(self, name, dids):
        self._room = name
        self._room_dids = set(dids)
        self.filter_btn.setText(f"房间：{name}　✕ 显示全部")
        self.filter_btn.setVisible(True)
        self.switchTo(self.home_page)
        self._rebuild(self._shown_devs(self._all_devs))
        self._sig = (name or "") + "|" + "|".join(d["did"] for d in self._all_devs)
        toast(self, f"已筛选：{name}（{len(dids)} 台）")

    def _clear_filter(self):
        self._room = None
        self._room_dids = set()
        self.filter_btn.setVisible(False)
        self._rebuild(self._all_devs)
        self._sig = "|".join(d["did"] for d in self._all_devs)
        toast(self, "已显示全部设备")

    def _build_scenes(self):
        # 只清场景行（索引 0 是提示标签、末尾是 stretch），绝不删提示本身
        while self.scene_box.count() > 2:
            item = self.scene_box.takeAt(1)
            if item and item.widget():
                item.widget().deleteLater()
        if not self._scenes:
            self.scene_hint.setText("（暂无手动场景）")
            self.scene_hint.setVisible(True)
            return
        self.scene_hint.setVisible(False)      # 有场景就藏掉“加载中”，避免常驻
        try:
            self.scene_title.setText(f"手动场景 · {len(self._scenes)}")
        except Exception:
            pass
        for s in self._scenes:
            self.scene_box.insertWidget(self.scene_box.count() - 1,
                                        SceneRow(s, self._run_scene))

    # ---- 操作 ----
    def _open_card(self, card: DeviceCard):
        if card.kind == "ac":
            self._open_ac(card)
        elif card.kind == "camera":
            CameraDialog(self, card, self.cfg).exec()

    def _open_ac(self, card):
        if self._drawer is not None:                 # 防止重复点击堆叠抽屉
            self._drawer.hide()
            self._drawer.deleteLater()
        self._drawer = AcPanel(self, card, self.ctrl, self._net_lock,
                               toast=lambda t, ok=True: toast(self, t, ok),
                               on_state=lambda d: bridge.loaded.emit(d))
        self._drawer.open_panel()

    def _toggle(self, card, value):
        if "on" not in (self.PROPS.get(card.did) or {}):
            card.set_on(not value)
            toast(self, f"{card.name} 没有可控制的开关", False)
            return
        threading.Thread(target=self._do_set, args=(card, value), daemon=True).start()

    def _do_set(self, card, value):
        try:
            with self._net_lock:
                real = self.ctrl.switch(card.did, value)
            bridge.set_done.emit(card.did, bool(real))
        except Exception as e:
            log.exception("控制失败: %s", card.name)
            bridge.set_fail.emit(card.name, str(e))

    def _on_set_done(self, did, value):
        c = self.cards.get(did)
        if c:
            c.set_on(value)
            toast(self, f"{'✔ 已开' if value else '✔ 已关'}：{c.name}")

    def _run_scene(self, s):
        threading.Thread(target=self._do_scene, args=(s,), daemon=True).start()

    def _do_scene(self, s):
        try:
            with self._net_lock:
                self.ctrl.run_scene(s)
            bridge.scene_done.emit(str(s.get("name", "场景")))
        except Exception as e:
            log.exception("场景执行失败")
            bridge.scene_fail.emit(str(s.get("name", "场景")), str(e))

    def _set_hotkey(self, action, combo):
        self.cfg["hotkeys"][action] = combo
        A.save_cfg(self.cfg)
        toast(self, f"{A.ACTION_CN.get(action, action)} → {combo}")
        self.on_hotkeys_changed(self.cfg["hotkeys"])

    # ---- 热键动作（由 main.py 注册的全局钩子调用） ----
    def hot_all_lights(self, on: bool):
        def work():
            n = 0
            for did, card in list(self.cards.items()):
                if card.kind == "light":
                    try:
                        self.ctrl.switch(did, on)
                        n += 1
                    except Exception:
                        log.exception("热键开灯失败: %s", card.name)
            bridge.set_done.emit("", False)
            toast(self, f"{'已点亮' if on else '已关闭'} {n} 盏灯")
        threading.Thread(target=work, daemon=True).start()

    def hot_scene(self):
        s = next((x for x in self._scenes if "离家" in str(x.get("name", ""))), None)
        if not s and self._scenes:
            s = self._scenes[0]
        if s:
            self._run_scene(s)

    # ---- 退出登录 ----
    def logout(self):
        self.timer.stop()
        for sig in (bridge.loaded, bridge.set_done, bridge.set_fail):
            try:
                sig.disconnect()
            except Exception:
                pass
        A.clear_auth(self.api)                   # keyring + 内存 token 双清
        self.hide()
        if self.on_logout:
            self.on_logout()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        try:
            avail = max(360, self.stackedWidget.width() - 96)
            w = min(760, avail)
            for wrap in self._wraps:
                wrap.setFixedWidth(w)
        except Exception:
            pass

    def closeEvent(self, e):
        """点 X 收进托盘；若系统没有托盘（否则会变成关不掉的幽灵进程）就直接退出"""
        from PySide6.QtWidgets import QSystemTrayIcon
        if not QSystemTrayIcon.isSystemTrayAvailable():
            e.accept()
            QApplication.instance().quit()
            return
        e.ignore()
        self.hide()
