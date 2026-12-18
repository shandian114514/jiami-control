# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 (JiaMi Control) · 程序入口

职责：高分屏、托盘、登录↔主界面转场动画、全局快捷键注册、进程级日志。
配合 ui.py（界面）/ api.py（数据与安全）使用；本文件不包含任何协议细节。
"""
import logging
import os
import sys
from pathlib import Path

# pythonw（无控制台）下 stdout/stderr 为 None：qfluentwidgets 一 import 就 print，会直接崩
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = sys.stdout

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")     # PySide6 6.12 不带字体

from PySide6.QtCore import QEasingCurve, QObject, QPropertyAnimation, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import api as A
import ui as U
from mijiaAPI import mijiaAPI

log = logging.getLogger("main")


class HotkeyBus(QObject):
    """keyboard 回调线程 -> 主线程 的唯一通道（Signal 跨线程安全；QTimer.singleShot 不行）"""
    hit = Signal(str)


def enable_high_dpi():
    """高分屏：高 DPI 缩放 + 高分辨率位图（Qt6 已默认开，显式设置兼容老环境）"""
    for name in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
        attr = getattr(Qt.ApplicationAttribute, name, None)
        if attr is not None:
            try:
                QApplication.setAttribute(attr, True)
            except Exception:
                log.debug("HighDPI 属性 %s 不可用", name)
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass


ICON_PATH = Path(__file__).with_name("assets") / "app.ico"


def make_icon(size: int = 64) -> QIcon:
    """程序图标：优先用 assets/app.ico；缺失时用 QPainter 现画（不依赖外部资源）"""
    if ICON_PATH.exists():
        icon = QIcon(str(ICON_PATH))
        if not icon.isNull():
            return icon
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor("#3B82F6"))
    g.setColorAt(1, QColor("#60A5FA"))
    p.setBrush(g)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, size, size, size * 0.28, size * 0.28)
    f = QFont("Segoe UI Emoji")
    f.setPixelSize(int(size * 0.55))
    p.setFont(f)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "🏠")
    p.end()
    return QIcon(pm)


class HotkeyManager:
    """全局热键：keyboard 库。回调只做"投递到主线程"，绝不直接碰 UI。"""

    def __init__(self):
        self.handles = []
        self.ok = True
        self._kb = None

    def _load(self):
        """只有真的存在启用热键时才导入 keyboard，平时不建立任何键盘钩子。"""
        if self._kb is not None:
            return True
        try:
            import keyboard
            self._kb = keyboard
            self.ok = True
            return True
        except Exception:
            self.ok = False
            self._kb = None
            log.warning("未安装 keyboard，全局快捷键不可用")
            return False

    def rebind(self, hotkeys: dict, slots: dict):
        self.clear()
        active = [(action, combo, slots.get(action))
                  for action, combo in (hotkeys or {}).items()
                  if combo and slots.get(action) is not None]
        if not active or not self._load():
            return False
        for action, combo, slot in active:
            try:
                h = self._kb.add_hotkey(combo.strip(), slot, suppress=False)
                self.handles.append(h)
                log.info("已注册热键 %s -> %s", combo, action)
            except Exception:
                log.exception("注册热键失败: %s", combo)
        return bool(self.handles)

    def clear(self):
        if self._kb is None:
            self.handles = []
            return
        for h in self.handles:
            try:
                self._kb.remove_hotkey(h)
            except Exception:
                pass
        self.handles = []


class App:
    """把登录页 / 主窗口 / 托盘 / 热键 串起来（单实例、状态最少的写法）"""

    def __init__(self, app: QApplication):
        self.app = app
        self.api = A.make_api()
        self.ctrl = A.Controller(self.api)
        self.cfg = A.load_cfg()
        self.login = None
        self.main = None
        self.hotkeys = HotkeyManager()
        self.tray = None
        self.bus = HotkeyBus()                    # 热键回调 -> 主线程
        self.bus.hit.connect(self.dispatch_hotkey)

    # ---------- 登录页 ----------
    def show_login(self):
        if self.main is not None:
            self.main.deleteLater()
            self.main = None
        self.login = U.LoginWindow(self.api)
        self.login.done.connect(self.on_login_ok)
        self.login.show()

    def on_login_ok(self):
        self.login.close()
        self.show_main(fade_in=True)

    # ---------- 主界面 ----------
    def show_main(self, fade_in=True):
        self.main = U.MainWindow(self.api, self.ctrl, self.cfg,
                                 on_logout=self.on_logout,
                                 on_hotkeys_changed=self.rebind_hotkeys)
        self.main.show()
        if fade_in:
            self._fade_in(self.main)
        self.rebind_hotkeys(self.cfg["hotkeys"])
        self._ensure_tray()

    @staticmethod
    def _fade_in(win):
        try:
            win.setWindowOpacity(0.0)
            anim = QPropertyAnimation(win, b"windowOpacity", win)
            anim.setDuration(320)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
            win._fade_anim = anim
        except Exception:
            log.debug("淡入动画不可用")

    # ---------- 热键（回调 -> 主线程） ----------
    def rebind_hotkeys(self, hotkeys: dict):
        # 回调只做 emit（线程安全）；真正的 UI/网络动作由 dispatch_hotkey 在主线程执行
        slots = {
            "all_on": lambda: self.bus.hit.emit("all_on"),
            "all_off": lambda: self.bus.hit.emit("all_off"),
            "scene": lambda: self.bus.hit.emit("scene"),
        }
        ok = self.hotkeys.rebind(hotkeys, slots)
        if not ok:
            log.info("热键未生效（缺 keyboard 或被拦截）")
        return ok

    def dispatch_hotkey(self, action: str):
        """主线程执行热键动作；主窗口不在时静默跳过"""
        main = self.main
        if main is None:
            return
        try:
            if action == "all_on":
                main.hot_all_lights(True)
            elif action == "all_off":
                main.hot_all_lights(False)
            elif action == "scene":
                main.hot_scene()
        except Exception:
            log.exception("热键动作执行失败: %s", action)

    # ---------- 托盘 ----------
    def _ensure_tray(self):
        if self.tray is not None:
            return
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(make_icon(), self.app)
        menu = QMenu()
        act_show = menu.addAction("显示嘉米智控")
        act_show.triggered.connect(self._show_window)
        menu.addSeparator()
        act_quit = menu.addAction("退出")
        act_quit.triggered.connect(self.quit)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("嘉米智控 · 米家设备桌面控制端")
        self.tray.activated.connect(self._on_tray)
        self.tray.show()

    def _on_tray(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show_window()

    def _show_window(self):
        win = self.main or self.login
        if win:
            win.showNormal()
            win.raise_()
            win.activateWindow()

    # ---------- 退出 / 登出 ----------
    def on_logout(self):
        self.hotkeys.clear()
        if self.main:
            self.main.timer.stop()
        self.show_login()

    def quit(self):
        self.hotkeys.clear()
        # 只清内存引用，保留 keyring：下次启动才能免扫码自动登录（登出才清 keyring）
        try:
            self.api.auth_data = {}
        except Exception:
            log.exception("退出时清理内存凭据失败")
        if self.tray:
            self.tray.hide()
        self.app.quit()


def main():
    enable_high_dpi()
    app = QApplication(sys.argv)
    A.setup_logging()
    log.debug("Fingerprint: %s", A.FINGERPRINT)
    log.info("嘉米智控启动（第三方非官方工具）")

    flow = App(app)
    app.setWindowIcon(make_icon())          # 任务栏/窗口统一图标
    if A.load_auth(flow.api) and flow.api.available:
        flow.show_main()                # 已登录：直接进主界面（淡入）
    else:
        flow.show_login()               # 未登录：弹性放大的扫码页

    app.aboutToQuit.connect(flow.hotkeys.clear)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
