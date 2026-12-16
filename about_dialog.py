# -*- coding: utf-8 -*-
"""关于、安全边界、数据处理与许可证。

这个面板故意不复用主界面的卡片布局：左侧是构建信息，右侧是可滚动的
安全/许可正文，方便在小屏和 150% 缩放下完整阅读。
"""
from __future__ import annotations

import importlib.metadata
import platform
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)
from qfluentwidgets import isDarkTheme

APP_VERSION = "1.1.4"
REPO_URL = "https://github.com/shandian114514/jiami-control"
RELEASES_URL = REPO_URL + "/releases"


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#0B1020" if dark else "#F7F9FC",
        "card": "#111A2E" if dark else "#FFFFFF",
        "line": "rgba(255,255,255,0.10)" if dark else "#E3E9F2",
        "text": "#F4F7FC" if dark else "#111827",
        "sub": "#8FA0B8" if dark else "#667085",
        "accent": "#7DB4FF" if dark else "#1D4ED8",
        "good": "#5EEAD4" if dark else "#047857",
        "warn": "#FBBF24" if dark else "#B45309",
        "soft": "rgba(125,180,255,0.10)" if dark else "#EEF4FF",
    }


def _version(name: str, fallback: str = "—") -> str:
    try:
        return importlib.metadata.version(name)
    except Exception:
        return fallback


class _Section(QFrame):
    def __init__(self, title: str, body: str, c: dict, parent=None,
                 expanded: bool = True):
        super().__init__(parent)
        self._title_text = title
        self._expanded = bool(expanded)
        self.setStyleSheet(
            f"QFrame{{background:{c['card']};border:1px solid {c['line']};"
            "border-radius:14px;}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 13, 16, 14)
        lay.setSpacing(7)
        self._title_btn = QPushButton(self)
        self._title_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title_btn.setStyleSheet(
            f"QPushButton{{background:transparent;border:none;text-align:left;"
            f"color:{c['text']};font-size:13px;font-weight:700;padding:0;}}"
            f"QPushButton:hover{{color:{c['accent']};}}")
        self._title_btn.clicked.connect(self.toggle)
        lay.addWidget(self._title_btn)
        self._body_label = QLabel(body, self)
        self._body_label.setWordWrap(True)
        self._body_label.setTextFormat(Qt.TextFormat.RichText)
        self._body_label.setStyleSheet(
            f"background:transparent;border:none;color:{c['sub']};"
            "font-size:11.5px;line-height:1.65;")
        self._body_label.setVisible(self._expanded)
        lay.addWidget(self._body_label)
        self._sync_header()

    def _sync_header(self):
        arrow = "▾" if self._expanded else "▸"
        self._title_btn.setText("%s  %s" % (arrow, self._title_text))

    def toggle(self):
        self.set_expanded(not self._expanded)

    def set_expanded(self, expanded: bool):
        self._expanded = bool(expanded)
        self._body_label.setVisible(self._expanded)
        self._sync_header()
        try:
            self.layout().activate()
        except Exception:
            pass
        self.updateGeometry()


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._c = _c()
        self.setWindowFlags(Qt.WindowType.Dialog |
                            Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setWindowTitle("关于与安全 · 嘉米智控")
        self._build()
        self._fit()

    def _fit(self):
        try:
            scr = QApplication.primaryScreen() or self.screen()
            av = scr.availableGeometry()
            self.resize(min(860, max(620, av.width() - 60)),
                        min(760, max(430, av.height() - 60)))
        except Exception:
            self.resize(860, 760)

    def _build(self):
        c = self._c
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        head = QHBoxLayout()
        title_box = QVBoxLayout(); title_box.setSpacing(2)
        title = QLabel("关于与安全", self)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};"
            "font-size:22px;font-weight:700;")
        title_box.addWidget(title)
        sub = QLabel("版本信息、安全边界、数据处理与许可说明", self)
        sub.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11px;")
        title_box.addWidget(sub)
        head.addLayout(title_box)
        head.addStretch(1)
        ver_chip = QLabel(f"v{APP_VERSION}", self)
        ver_chip.setStyleSheet(
            f"background:{c['soft']};color:{c['accent']};"
            f"border:1px solid {c['line']};border-radius:9px;"
            "padding:3px 9px;font-size:11px;font-weight:700;")
        head.addWidget(ver_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        close = QPushButton("×", self)
        close.setFixedSize(30, 30)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(
            f"QPushButton{{background:transparent;border:none;color:{c['sub']};"
            "font-size:16px;}QPushButton:hover{background:rgba(128,128,128,40);"
            "border-radius:7px;}")
        close.clicked.connect(self.reject)
        head.addWidget(close)
        root.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._left(), 0)
        body.addWidget(self._right(), 1)
        root.addLayout(body, 1)

        foot = QLabel(
            "继续使用即表示你已阅读并理解上述安全边界与免责声明。"
            "如果你不同意，请立即停止使用并卸载。", self)
        foot.setWordWrap(True)
        foot.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:10px;")
        root.addWidget(foot)

    def _left(self):
        c = self._c
        box = QFrame(self)
        box.setFixedWidth(230)
        box.setStyleSheet(
            f"QFrame{{background:{c['card']};border:1px solid {c['line']};"
            "border-radius:16px;}")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(4)

        logo = QLabel(box)
        logo.setFixedSize(46, 46)
        ico = Path(__file__).with_name("assets") / "app.ico"
        if ico.exists():
            from PySide6.QtGui import QPixmap
            pm = QPixmap(str(ico))
            if not pm.isNull():
                logo.setPixmap(pm.scaled(42, 42, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        lay.addWidget(logo)

        name = QLabel("嘉米智控", box)
        name.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:17px;"
            "font-weight:800;")
        lay.addWidget(name)

        ver = QLabel(f"v{APP_VERSION}  ·  第三方非官方", box)
        ver.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:10px;")
        lay.addWidget(ver)

        pill = QLabel("GPL-3.0  ·  Windows x64", box)
        pill.setStyleSheet(
            f"background:{c['soft']};color:{c['accent']};"
            f"border:1px solid {c['line']};border-radius:7px;"
            "padding:5px 7px;font-size:9.5px;")
        lay.addWidget(pill)
        lay.addSpacing(8)

        rows = [
            ("运行环境", f"Python {platform.python_version()}"),
            ("界面框架", "PySide6 " + _version("PySide6", "6.x")),
            ("组件库", "qfluentwidgets " + _version("qfluentwidgets", "1.x")),
            ("系统", "Windows 10/11 x64"),
        ]
        for k, v in rows:
            row = QLabel(f"<span style='color:{c['sub']}'>{k}</span><br>"
                         f"<span style='color:{c['text']}'>{v}</span>", box)
            row.setTextFormat(Qt.TextFormat.RichText)
            row.setStyleSheet("background:transparent;font-size:9.5px;")
            lay.addWidget(row)

        lay.addStretch(1)
        lay.addWidget(self._button("打开发布页", RELEASES_URL, c, primary=True))
        lay.addWidget(self._button("查看源码", REPO_URL, c))
        return box

    def _notices_path(self) -> str:
        p = Path(__file__).with_name("assets") / "THIRD_PARTY_NOTICES.txt"
        return str(p)

    def _button(self, text, target, c, primary=False, local=False):
        b = QPushButton(text, self)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFixedHeight(30)
        b.setStyleSheet(
            f"QPushButton{{background:{c['accent'] if primary else 'transparent'};"
            f"color:{'#07101F' if primary else c['text']};"
            f"border:1px solid {c['line']};border-radius:8px;"
            "padding:5px 8px;font-size:10px;}"
            "QPushButton:hover{opacity:.85;}")
        if local:
            b.clicked.connect(lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(target)))
        else:
            b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(target)))
        return b

    def _right(self):
        c = self._c
        area = QScrollArea(self)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        area.viewport().setStyleSheet("background:transparent;")

        holder = QWidget()
        holder.setStyleSheet("background:transparent;")
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(2, 0, 8, 0)
        lay.setSpacing(9)

        intro = QLabel(
            "这是一个 <b>第三方、非官方</b> 的米家设备 Windows 桌面客户端。"
            "它通过米家云端接口读取设备状态并下发控制指令，"
            "不隶属于小米/米家，也未获得其授权或背书。", holder)
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        intro.setStyleSheet(
            f"background:{c['soft']};border:1px solid {c['line']};"
            f"border-radius:12px;padding:12px 14px;color:{c['text']};"
            "font-size:11.5px;line-height:1.7;")
        lay.addWidget(intro)

        sections = [
            ("不会做什么", 
             "• 不控制路由器、网关、光猫、Mesh 节点等网络基础设施。<br>"
             "• 不向未授权设备、未知设备、只读设备或已删除设备下发控制。<br>"
             "• 不在自动测试中使用真实设备、路由或网关。<br>"
             "• 不把米家 token 写入配置文件、日志、崩溃报告或截图。<br>"
             "• 不绕过设备本身的访问控制，不提供账号共享或代登录。"),
            ("控制边界",
             "所有控制入口共用四道检查：设备存在 → 在线 → 具备 power 能力 → "
             "必要时二次确认。用户取消确认、设备离线、设备不在列表、"
             "属性不支持，都会返回失败，而不是“点了没反应”。"
             "异步动作先显示“已提交”，最终结果由 actionDone / actionFailed 回读；"
             "失败会按属性名回滚旧值。"),
            ("数据与账号",
             "登录 token 存放在 Windows 凭据管理器（具体后端取决于系统环境），"
             "不写入明文配置。设备布局、场景、定时、应用锁等保存在本机 "
             "%LOCALAPPDATA%\\JiaMiControl。日志只记录脱敏后的设备标识与错误摘要。<br><br>"
             "退出登录会清理 keyring、内存 token、HTTP Cookie 以及旧账号的"
             "乐观缓存/回退状态。卸载会删除 Windows 凭据管理器中的登录 token，"
             "但保留本机配置；重装后必须重新扫码。"),
            ("已知风险",
             "• 当前安装包使用自签名证书，Windows SmartScreen 可能提示未知发布者。<br>"
             "• 功能依赖米家云端接口，接口变更、限流或账号风控可能导致部分功能不可用。<br>"
             "• 场景/定时/挂件均为本机逻辑，电脑关机或休眠时不会执行。<br>"
             "• qfluentwidgets 为 GPL-3.0；闭源分发前必须单独确认授权。<br>"
             "• 本项目不提供任何形式的可用性、安全性或适销性担保。"),
            ("许可证与上游",
             "本项目以 GNU GPL-3.0 发布，完整文本见仓库 LICENSE。"
             "PySide6 / Qt 使用 LGPL-3.0；qfluentwidgets 使用 GPL-3.0；"
             "其他依赖与版权声明见安装目录 assets/THIRD_PARTY_NOTICES.txt。<br><br>"
             "源码与问题反馈：<br>"
             f"<a href='{REPO_URL}' style='color:{c['accent']}'>{REPO_URL}</a>"),
            ("免责声明",
             "本软件仅用于控制你本人拥有或已获得明确授权的设备。"
             "禁止用于未经授权的访问、干扰他人设备、绕过访问控制、"
             "侵犯隐私或任何违法用途。<br><br>"
             "使用本软件可能涉及账号、网络、设备状态与数据风险。"
             "你应自行确认设备、账号与操作权限，并自行承担由此产生的后果。"
             "作者与贡献者不对任何直接或间接损失承担责任。<br><br>"
             "如果你不同意上述条款，请立即停止使用并卸载本软件。"),
        ]
        hint = QLabel("点击条目标题展开 / 收起；只需查看你关心的部分。", holder)
        hint.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:10px;")
        lay.addWidget(hint)
        self._sections = []
        for _i, (title, text) in enumerate(sections):
            layer = _Section(title, text, c, holder, expanded=(_i == 0))
            self._sections.append(layer)
            lay.addWidget(layer)
        lay.addStretch(1)
        area.setWidget(holder)
        return area

    def show_centered(self):
        self._fit()
        par = self.parent()
        if par is not None:
            g = par.frameGeometry()
            self.move(g.center().x() - self.width() // 2,
                      g.center().y() - self.height() // 2)
        self.show()
        self.raise_()
        self.activateWindow()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(0, 0, -1, -1), 22, 22)
        p.fillPath(path, QColor(self._c["bg"]))
        p.setPen(QPen(QColor(255, 255, 255, 16), 1))
        p.drawPath(path)
        p.end()
