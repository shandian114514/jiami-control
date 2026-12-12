# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 (JiaMi Control) · 扫码登录页（PySide6 + qfluentwidgets）

运行：python login.py
视觉：微渐变背景（深浅色自适应）/ 顶部渐变图标徽章 / 加粗大标题 + 灰色副标题 /
      纯白圆角二维码卡 + 柔和投影 / 动态提示（成功转绿）/ 底部“开源项目”小字（不显示作者）。
安全：Token 只进系统凭据管理器（keyring），禁止明文落盘；旧 auth.json 自动迁移后删除。
保命：网络全在 daemon 线程，结果走 Signal 回主线程；异常全兜底 logging，绝不闪退。
"""
import io
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

# pythonw（无控制台）下 stdout/stderr 是 None：qfluentwidgets 一 import 就 print，会直接崩
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = sys.stdout

# PySide6 6.12 不再自带字体：不指明系统字体目录，所有文字会渲染成豆腐块（实测）
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

import keyring
import qrcode
from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QGraphicsDropShadowEffect,
                               QGraphicsOpacityEffect, QLabel, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CardWidget, CaptionLabel, PushButton,
                            SubtitleLabel, TitleLabel, isDarkTheme)

from mijiaAPI import mijiaAPI

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("login")

# ---- 指纹/暗号（不在 UI 显示） ----
FINGERPRINT = "Created by Lightning - JiaMi Control"
ANTI_RESALE = "本程序由闪电开源首发，严禁倒卖"
SERVICE, ACCOUNT = "JiaMiControl", "mijia_auth"     # keyring 服务名/账户名

# ---- 凭据：系统凭据管理器（keyring），禁止明文落盘 ----
def auth_path() -> str:
    base = Path(os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))) / "JiaMiControl"
    return str(base / "auth.json")                  # 只作规格缓存目录锚点，永不落明文


def make_api() -> mijiaAPI:
    return mijiaAPI(auth_path())


def save_auth(api):
    """库每次保存凭据都写进 keyring（替代默认 auth.json）"""
    try:
        keyring.set_password(SERVICE, ACCOUNT, json.dumps(api.auth_data, ensure_ascii=False))
    except Exception:
        log.exception("写入系统凭据失败")


def _keyring_save(self):                            # 替换 mijiaAPI._save_auth_data
    self.auth_data["saveTime"] = int(time.time() * 1000)
    save_auth(self)


mijiaAPI._save_auth_data = _keyring_save            # 全局生效：之后刷新/回落都只进 keyring


def load_auth(api):
    """启动时从 keyring 取 token；顺手把旧版明文凭据迁移进 keyring（绝不删别人的文件）"""
    blob = None
    try:
        blob = keyring.get_password(SERVICE, ACCOUNT)
    except Exception:
        log.exception("读取系统凭据失败")

    # 我们自己的旧文件：迁移后删除；mijiaAPI 默认位置的旧文件：只迁移、保留（别的工具还在用）
    own = Path(api.auth_data_path)
    legacy = Path(os.path.expanduser("~")) / ".config" / "mijia-api" / "auth.json"
    for p, can_delete in ((own, True), (legacy, False)):
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text("utf-8"))
            if data and not blob:
                blob = json.dumps(data, ensure_ascii=False)
                keyring.set_password(SERVICE, ACCOUNT, blob)
                log.info("已把明文凭据迁移到系统凭据管理器: %s", p)
        except Exception:
            log.exception("迁移旧凭据失败: %s", p)
        finally:
            if can_delete:
                try:
                    p.unlink()
                    log.info("已删除明文 auth.json: %s", p)
                except OSError:
                    log.exception("删除明文 auth.json 失败: %s", p)

    if blob:
        try:
            api.auth_data = json.loads(blob)
            api._init_session()                     # 用新 token 重建请求头
        except Exception:
            log.exception("加载系统凭据失败")


def clear_auth():
    """退出登录：清除 keyring 中的 token"""
    try:
        keyring.delete_password(SERVICE, ACCOUNT)
    except Exception:
        log.info("keyring 中无凭据可清（忽略）")


# ---- 二维码：库只打印到终端，这里截住 loginUrl ----
QR_URL: list = []


class Bridge(QObject):
    """后台线程 -> 主线程 信号桥（Qt 自动跨线程排队，线程安全）"""
    qr = Signal(str)
    ok = Signal()
    already = Signal()          # 已登录（无需扫码）
    err = Signal(str)


bridge = Bridge()
mijiaAPI._print_qr = staticmethod(
    lambda loginurl, box_size=10: (QR_URL.append(loginurl), bridge.qr.emit(loginurl)))


def qr_pixmap(url: str, size: int = 248) -> QPixmap:
    buf = io.BytesIO()
    qrcode.make(url, box_size=6, border=2).save(buf, "PNG")
    img = QImage.fromData(buf.getvalue())
    return QPixmap.fromImage(img).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)


class LoginWindow(QWidget):
    done = Signal()                                 # 登录成功 -> 主窗口

    def __init__(self, api=None):
        super().__init__()
        # __init__ 元信息（隐蔽指纹，不显示在界面）
        self.app_meta = {"name": "JiaMi Control", "brand": "嘉米智控",
                         "author": "Lightning", "fingerprint": FINGERPRINT,
                         "notice": ANTI_RESALE}
        log.debug("Fingerprint: %s", FINGERPRINT)

        if api is None:
            api = make_api()
            load_auth(api)
        self.api = api
        self._gen = 0                 # 每次重试 +1，旧线程的结果一律丢弃
        self.setWindowTitle("嘉米智控")
        _av = QApplication.primaryScreen().availableGeometry()
        self._tiny = _av.height() < 430
        self._compact = self._tiny or _av.height() < 700 or _av.width() < 520
        _w = min(470, max(340, _av.width() - 32))
        _h = min(700, max(330, _av.height() - 32))
        if self._tiny:
            _w, _h = min(_w, 430), min(_h, 360)
        self.setFixedSize(_w, _h)
        self._build()
        self._center()
        bridge.qr.connect(self._show_qr)
        bridge.ok.connect(self._on_ok)
        bridge.already.connect(self._on_already)
        bridge.err.connect(self._on_err)
        self.start()

    # ---------------- UI ----------------
    def _build(self):
        outer = QVBoxLayout(self)
        if self._tiny:
            outer.setContentsMargins(12, 10, 12, 8)
        elif self._compact:
            outer.setContentsMargins(24, 18, 24, 12)
        else:
            outer.setContentsMargins(44, 30, 44, 20)
        outer.setSpacing(0)
        outer.addStretch(1)

        badge = QLabel(self)                        # 顶部图标：用应用图标，不用 emoji
        _b = 40 if self._tiny else (64 if self._compact else 88)
        badge.setFixedSize(_b, _b)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_name = "logo_icon_white.png" if isDarkTheme() else "logo_icon.png"
        icon_path = Path(__file__).with_name("assets") / icon_name
        if icon_path.exists():
            badge.setPixmap(QPixmap(str(icon_path)).scaled(
                max(34, _b - 8), max(34, _b - 8), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
            badge.setStyleSheet("background:transparent;")
        else:
            badge.setStyleSheet("background:#EAF2FF;border-radius:24px;")
        outer.addWidget(badge, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(4 if self._tiny else (12 if self._compact else 24))

        title = TitleLabel("嘉米智控", self)         # 加粗大标题
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _fs = 24 if self._tiny else (32 if self._compact else 44)
        title.setStyleSheet(f"background:transparent;font-size: {_fs}px; font-weight: bold; letter-spacing: {2 if self._compact else 6}px; color:{'#E5E7EB' if isDarkTheme() else '#111827'};")
        outer.addWidget(title, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(4 if self._tiny else (6 if self._compact else 10))

        subtitle = SubtitleLabel("米家设备桌面控制端", self)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet(f"background:transparent;color:{'#E5E7EB' if isDarkTheme() else '#111827'};")
        outer.addWidget(subtitle, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(2 if self._compact else 6)

        tagline = CaptionLabel("第三方非官方开源工具", self)   # 更浅的小字，避免长句被裁
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tagline.setStyleSheet(f"background:transparent;color: {'#6B7280' if isDarkTheme() else '#9CA3AF'};")
        if self._tiny:
            tagline.hide()
        outer.addWidget(tagline, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(6 if self._tiny else (10 if self._compact else 26))

        card = CardWidget(self)                     # 纯白二维码卡 + 柔和阴影
        _card = 150 if self._tiny else (200 if self._compact else 312)
        card.setFixedSize(min(320, max(150, self.width() - 40)), _card)
        card.setStyleSheet(
            "CardWidget { background: #FFFFFF; border: none; border-radius: 18px; }")
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(48)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(15, 23, 42, 46))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(6 if self._compact else 18)

        self.hint = BodyLabel("请使用米家 App 扫码登录", self)
        self.hint.setStyleSheet(f"background:transparent;color:{'#E5E7EB' if isDarkTheme() else '#111827'};")   # 动态提示
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(4 if self._compact else 14)

        self.btn = PushButton("重新获取二维码", self)
        self.btn.setFixedWidth(160 if self._compact else 200)
        self.btn.clicked.connect(self.start)
        outer.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignCenter)

        outer.addStretch(1)
        footer = CaptionLabel("开源项目 · 第三方非官方工具", self)
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setStyleSheet(f"background:transparent;color: {'#6B7280' if isDarkTheme() else '#9CA3AF'}; font-size: 12px;")
        if self._tiny:
            footer.hide()
        outer.addWidget(footer, 0, Qt.AlignmentFlag.AlignCenter)

        self.qr_label = QLabel(card)                # 二维码画进白卡
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._qr_px = 126 if self._tiny else (168 if self._compact else 248)
        self.qr_label.setFixedSize(card.width(), card.height())
        self.qr_label.setStyleSheet("background: transparent; border-radius: 18px;")

    def paintEvent(self, event):                    # 微渐变背景（深浅自适应，不用死白）
        painter = QPainter(self)
        grad = QLinearGradient(0, 0, 0, self.height())
        if isDarkTheme():
            grad.setColorAt(0.0, QColor("#1B1C1F"))
            grad.setColorAt(1.0, QColor("#232530"))
        else:
            grad.setColorAt(0.0, QColor("#F5F7FB"))
            grad.setColorAt(1.0, QColor("#E9EDF4"))
        painter.fillRect(self.rect(), grad)
        painter.end()

    def _center(self):
        geo = QApplication.primaryScreen().geometry()
        self.move((geo.width() - self.width()) // 2,
                  (geo.height() - self.height()) // 2)

    # ---------------- 登录 ----------------
    def start(self):
        self._gen += 1                     # 作废旧线程
        gen = self._gen
        self.btn.setEnabled(False)
        self.hint.setStyleSheet("")
        self.hint.setText("请使用米家 App 扫码登录")
        self.qr_label.clear()              # 清掉上一张码，避免"旧码还在"
        QR_URL.clear()
        threading.Thread(target=self._worker, args=(gen,), daemon=True).start()

    @staticmethod
    def _has_real_token(auth) -> bool:
        """mijiaAPI 初始化会塞一个骨架 {pass_o, ua, deviceId}，它是非空的！
        必须只看真正的令牌，否则退登后会被误判成"已登录"直接进主界面。"""
        if not isinstance(auth, dict):
            return False
        return bool(str(auth.get("serviceToken") or "").strip()
                    or str(auth.get("passToken") or "").strip())

    def _worker(self, gen):
        try:
            if self._gen != gen:            # 已被新的重试取代
                return
            has_token = self._has_real_token(self.api.auth_data)
            if not has_token:
                log.info("无有效令牌 → 走二维码登录")
            elif self.api.available:        # 令牌有效且网络通：直接进
                bridge.already.emit()
                return
            elif has_token:                 # 旧 token：先试着刷新
                try:
                    self.api.login()
                    bridge.already.emit()
                    return
                except Exception:
                    log.info("token 刷新失败，转二维码登录")
            # 真正的二维码流程（mijiaAPI.QRlogin 只把码打到终端，这里用底层接口拿 URL 自己画）
            data = self.api._get_qr_login_data()
            if self._gen != gen:
                return
            if data.get("refreshed"):
                bridge.already.emit()
                return
            url = data.get("loginUrl") or data.get("qr") or ""
            if url:
                bridge.qr.emit(url)
            self.api._complete_qr_login(data)
            if self._gen == gen:
                bridge.ok.emit()
        except Exception as e:                              # 超时/网络错误全兜住
            log.exception("登录失败")
            if self._gen == gen:
                bridge.err.emit(str(e))

    def _show_qr(self, url: str):
        try:
            self.qr_label.setPixmap(qr_pixmap(url, self._qr_px))
            self.hint.setStyleSheet("")
            self.hint.setText("请使用米家 App 扫码登录（约 2 分钟内有效）")
            # 二维码出来就放开重取按钮：码过期/没扫上时用户能立刻重来，
            # 不用干等长轮询超时（旧线程结果由 _gen 保证丢弃）
            self.btn.setEnabled(True)
        except Exception:
            log.exception("二维码渲染失败")
            self.hint.setText("二维码渲染失败，点下方按钮重试")
            self.btn.setEnabled(True)

    def _success(self, text):
        if getattr(self, "_finishing", False):
            return
        self._finishing = True
        self.hint.setStyleSheet("color: #16A34A; font-weight: 600;")
        self.hint.setText(text)
        try:
            self.qr_label.clear()
            self.qr_label.setText("✓")
            self.qr_label.setStyleSheet(
                "background:transparent;color:#12B886;font-size:%dpx;font-weight:600;" % (48 if self._tiny else 64))
            self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fx = QGraphicsOpacityEffect(self.qr_label)
            fx.setOpacity(0.0)
            self.qr_label.setGraphicsEffect(fx)
            a = QPropertyAnimation(fx, b"opacity", self.qr_label)
            a.setDuration(300)
            a.setStartValue(0.0); a.setEndValue(1.0)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            a.start(); self._ok_anim = a
        except Exception:
            pass
        # 成功反馈停留一下，再把窗口交给主界面；避免扫码后突然闪成主窗口
        QTimer.singleShot(620, self.done.emit)

    def _on_ok(self):
        self._success("✓ 扫描成功，正在登录…")

    def _on_already(self):
        """keyring 里已有有效 token：不显示二维码，也不谎报扫码"""
        self._success("✓ 已登录，正在进入…")

    def fade_out(self):
        try:
            a = QPropertyAnimation(self, b"windowOpacity", self)
            a.setDuration(280)
            a.setStartValue(1.0)
            a.setEndValue(0.0)
            a.setEasingCurve(QEasingCurve.Type.InCubic)
            a.finished.connect(self.close)
            self._fade_anim = a
            a.start()
        except Exception:
            try:
                self.close()
            except Exception:
                pass

    def _on_err(self, msg: str):
        self.hint.setStyleSheet("color: #DC2626;")
        self.hint.setText(f"登录失败：{msg}")
        self.btn.setEnabled(True)


if __name__ == "__main__":
    import sys
    app = QApplication(sys.argv)
    window = LoginWindow()
    window.show()
    sys.exit(app.exec())
