# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 主窗口骨架（Line-art 版）

只做三件事：左侧极简导航（FluentIcon 单一纯色线条）、右侧空设备列表容器、全局异常兜底。
全部用 QVBoxLayout / QHBoxLayout 排版，**没有任何 setGeometry**。
刷新用 QTimer + is_refreshing 防并发，耗时任务走 daemon 线程 + Signal 回主线程。
"""
import logging
import os
import sys
import threading
import time
from pathlib import Path

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = sys.stdout

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QObject, QTimer, Signal, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMessageBox,
                               QVBoxLayout, QWidget)
from qfluentwidgets import (CaptionLabel, FluentIcon, FluentWindow,
                            NavigationItemPosition, NavigationPushButton,
                            ScrollArea, SubtitleLabel, TitleLabel, isDarkTheme)

APP_NAME = "嘉米智控"
ICON = Path(__file__).with_name("assets") / "app.ico"
log = logging.getLogger("shell")


# ---------------- 日志与全局异常兜底 ----------------
def setup_logging():
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "JiaMiControl"
    base.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(base / "app.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def install_excepthook(app):
    """任何未捕获异常只弹提示并记日志，绝不让软件直接闪退"""
    shown = {"busy": False}

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logging.getLogger("crash").exception("未捕获异常", exc_info=(exc_type, exc, tb))
        if shown["busy"]:
            return
        shown["busy"] = True
        try:
            QMessageBox.critical(None, APP_NAME,
                                 f"出现了一个错误，但程序会继续运行：\n\n{exc_type.__name__}: {exc}")
        except Exception:
            pass
        finally:
            shown["busy"] = False

    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)


# ---------------- 页面骨架：页头 + 空列表容器 ----------------
class ListPage(QWidget):
    """统一的设备/房间/场景列表页：标题行 + 状态文字 + 可滚动空容器"""

    def __init__(self, title: str, empty_text: str, object_name: str, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        bg = "#1F1F22" if isDarkTheme() else "#F5F7FA"
        self.setStyleSheet(f"background:{bg};")

        root = QVBoxLayout(self)              # 只用布局，不用任何绝对坐标
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(28, 18, 28, 8)
        head.setSpacing(10)
        self.title = TitleLabel(title, self)
        self.title.setStyleSheet("font-size:18px;font-weight:600;")
        head.addWidget(self.title)
        head.addStretch(1)
        self.status = CaptionLabel("", self)
        self.status.setStyleSheet("color:#9CA3AF;")
        head.addWidget(self.status)
        root.addLayout(head)

        # 列表容器：之后设备卡片直接 add_row 进来
        self.body = QWidget(self)
        self.body.setStyleSheet(f"background:{bg};")
        self.rows = QVBoxLayout(self.body)
        self.rows.setContentsMargins(28, 8, 28, 24)
        self.rows.setSpacing(6)
        self.empty = CaptionLabel(empty_text, self.body)
        self.empty.setStyleSheet("color:#9CA3AF;")
        self.rows.addWidget(self.empty)
        self.rows.addStretch(1)

        scroll = ScrollArea(self)
        scroll.setWidget(self.body)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"ScrollArea{{background:{bg};border:none;}}")
        scroll.viewport().setStyleSheet(f"background:{bg};")
        root.addWidget(scroll, 1)

    def add_row(self, widget: QWidget):
        """把一行卡片插到 stretch 之前"""
        self.empty.setVisible(False)
        self.rows.insertWidget(self.rows.count() - 1, widget)


# ---------------- 主窗口骨架 ----------------
class Shell(FluentWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 750)
        if ICON.exists():
            self.setWindowIcon(QIcon(str(ICON)))
        try:
            self.setMicaEffectEnabled(False)      # 纯色背景更干净，也避免部分机器拖影
        except Exception:
            pass

        self.is_refreshing = False
        self.bus = _Bus()
        self.bus.refreshed.connect(self._on_refreshed)

        self.page_devices = ListPage("设备", "还没有设备", "pageDevices")
        self.page_rooms = ListPage("房间", "还没有房间", "pageRooms")
        self.page_scenes = ListPage("场景", "还没有手动场景", "pageScenes")
        self.page_keys = ListPage("快捷键", "还没有设置快捷键", "pageKeys")

        nav = self.navigationInterface
        nav.setExpandWidth(220)
        nav.addItemHeader(APP_NAME)
        # 全部使用 FluentIcon 线条图标（单一纯色，无背景光效）
        self.addSubInterface(self.page_devices, FluentIcon.HOME, "设备")
        self.addSubInterface(self.page_rooms, FluentIcon.FOLDER, "房间")
        self.addSubInterface(self.page_scenes, FluentIcon.PLAY, "场景")
        self.addSubInterface(self.page_keys, FluentIcon.SETTING, "快捷键")
        try:
            nav.addWidget("logout", NavigationPushButton(FluentIcon.POWER_BUTTON, "退出登录", False),
                          onClick=self._on_logout, position=NavigationItemPosition.BOTTOM)
            nav.addUserCard("user", FluentIcon.PEOPLE, "本地账号", APP_NAME,
                            position=NavigationItemPosition.BOTTOM)
            nav.expand(useAni=False)
        except Exception:
            log.exception("导航底部控件添加失败")

        self.timer = QTimer(self)
        self.timer.setInterval(5000)               # 5 秒刷新
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(200, self.refresh)

    # ---------- 刷新（防并发，不阻塞 UI） ----------
    def refresh(self):
        if self.is_refreshing:                     # 上一轮没回来就跳过
            return
        self.is_refreshing = True
        self.page_devices.status.setText("刷新中…")
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            time.sleep(0.3)                        # 骨架阶段用延时占位，后续接真实拉取
            self.bus.refreshed.emit()
        except Exception:
            log.exception("刷新失败")
            self.bus.refreshed.emit()

    def _on_refreshed(self):
        self.is_refreshing = False
        self.page_devices.status.setText("就绪")

    def _on_logout(self):
        self.timer.stop()
        log.info("退出登录（骨架阶段仅停表并关闭窗口）")
        self.close()


class _Bus(QObject):
    refreshed = Signal()


def main():
    setup_logging()
    app = QApplication(sys.argv)
    install_excepthook(app)
    log.info("Fingerprint: Created by Lightning - JiaMi Control")
    win = Shell()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
