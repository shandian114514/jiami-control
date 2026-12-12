# -*- coding: utf-8 -*-
"""离线诊断：只看离线设备，给排查顺序，不发任何控制指令。"""
from __future__ import annotations

import socket
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout,
                               QLabel, QScrollArea, QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, isDarkTheme
import api as A


def _c():
    dark = isDarkTheme()
    return {
        "bg": "#1B1E24" if dark else "#FFFFFF",
        "line": "#30353F" if dark else "#E9EDF3",
        "text": "#F2F5FA" if dark else "#0B0F17",
        "sub": "#B4BCC8" if dark else "#5F6B7A",
        "muted": "#8D97A6" if dark else "#8A93A3",
        "row": "#22262E" if dark else "#F7F9FC",
        "good": "#5FE0B7" if dark else "#12B886",
        "bad": "#FF9B8F" if dark else "#E8590C",
        "accent": "#7BA7FF" if dark else "#2F6BFF",
    }


class _CloudProbe(QObject):
    done = Signal(bool, str)

    def check(self):
        def work():
            t0 = time.time()
            try:
                socket.create_connection(("api.io.mi.com", 443), timeout=4).close()
                self.done.emit(True, "%d ms" % int((time.time() - t0) * 1000))
            except Exception:
                self.done.emit(False, "无法连接")
        threading.Thread(target=work, daemon=True).start()


class DiagnoseDialog(QDialog):
    refreshRequested = Signal()

    def __init__(self, devices, parent=None):
        super().__init__(parent)
        self._all = list(devices or [])
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.resize(580, 560)
        c = _c()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        card = QFrame(self)
        card.setObjectName("diagCard")
        card.setStyleSheet(
            f"#diagCard{{background:{c['bg']};border:1px solid {c['line']};"
            "border-radius:20px;}")
        root.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        left = QVBoxLayout(); left.setSpacing(2)
        title = QLabel("离线诊断", card)
        title.setStyleSheet(f"background:transparent;color:{c['text']};font-size:22px;font-weight:700;")
        sub = QLabel("查看离线设备与排查顺序", card)
        sub.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11.5px;")
        left.addWidget(title); left.addWidget(sub)
        head.addLayout(left, 1)
        close = PushButton("×", card)
        close.setFixedSize(30, 30)
        close.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:16px;"
            f"color:{c['sub']};}}"
            "QPushButton:hover{background:rgba(128,128,128,40);border-radius:8px;}")
        close.clicked.connect(self.accept)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)

        online = sum(1 for d in self._all if A.is_online(d))
        offline = [d for d in self._all if not A.is_online(d)]
        offline.sort(key=lambda d: int(d.get("last_online") or 0), reverse=True)
        stats = QHBoxLayout()
        for label, value, color in (("设备", len(self._all), c["text"]),
                                    ("在线", online, c["good"]),
                                    ("离线", len(offline), c["bad"])):
            box = QFrame(card)
            box.setStyleSheet(f"QFrame{{background:{c['row']};border-radius:10px;}}")
            bl = QVBoxLayout(box); bl.setContentsMargins(12, 8, 12, 8); bl.setSpacing(1)
            v = QLabel(str(value), box)
            v.setStyleSheet(f"background:transparent;color:{color};font-size:20px;font-weight:600;")
            k = QLabel(label, box)
            k.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:10.5px;")
            bl.addWidget(v); bl.addWidget(k)
            stats.addWidget(box, 1)
        lay.addLayout(stats)
        hint = QLabel("建议顺序：先看设备是否断电，再看 Wi-Fi，最后在米家 App 里确认设备没有被移除。", card)
        hint.setWordWrap(True)
        hint.setStyleSheet(f"background:transparent;color:{c['muted']};font-size:11px;")
        lay.addWidget(hint)
        self.net_label = QLabel("米家云：正在检查…", card)
        self.net_label.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11px;")
        lay.addWidget(self.net_label)
        self._probe = _CloudProbe(self)
        self._probe.done.connect(self._on_probe)
        QTimer.singleShot(80, self._probe.check)

        scroll = QScrollArea(card)
        scroll.setWidgetResizable(True); scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        holder = QWidget(); holder.setStyleSheet("background:transparent;")
        rows = QVBoxLayout(holder); rows.setContentsMargins(0, 0, 0, 0); rows.setSpacing(6)
        if not offline:
            ok = QLabel("全部设备在线，没有需要诊断的离线设备。")
            ok.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ok.setStyleSheet(f"background:transparent;color:{c['good']};font-size:12px;padding:60px;")
            rows.addWidget(ok)
        else:
            for d in offline:
                row = QFrame(holder)
                row.setStyleSheet(f"QFrame{{background:{c['row']};border-radius:10px;}}")
                rl = QHBoxLayout(row); rl.setContentsMargins(12, 8, 12, 8); rl.setSpacing(10)
                dot = QLabel("●", row)
                dot.setStyleSheet(f"background:transparent;color:{c['bad']};font-size:10px;")
                rl.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
                mid = QVBoxLayout(); mid.setSpacing(1)
                nm = QLabel(str(d.get("name") or "未命名设备"), row)
                nm.setStyleSheet(f"background:transparent;color:{c['text']};font-size:12.5px;font-weight:600;")
                ts = int(d.get("last_online") or 0)
                last = ""
                if ts:
                    try:
                        dt = datetime.fromtimestamp(ts)
                        mins = max(0, int((time.time() - ts) / 60))
                        dur = ("%d 分钟" % mins) if mins < 60 else ("%d 小时" % (mins // 60))
                        last = "  ·  最后在线 %s（%s前）" % (dt.strftime("%m-%d %H:%M"), dur)
                    except Exception:
                        last = ""
                rm = QLabel(str(d.get("room") or "未分房间") + "  ·  "
                            + str(d.get("model") or "") + last, row)
                rm.setWordWrap(True)
                rm.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:10.5px;")
                mid.addWidget(nm); mid.addWidget(rm)
                rl.addLayout(mid, 1)
                rows.addWidget(row)
        rows.addStretch(1)
        scroll.setWidget(holder)
        lay.addWidget(scroll, 1)
        foot = QHBoxLayout()
        copy = PushButton("复制报告", card)
        copy.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:11.5px;"
            f"color:{c['sub']};}}"
            f"QPushButton:hover{{color:{c['accent']};}}")
        copy.clicked.connect(self._copy)
        foot.addWidget(copy)
        refresh = PushButton("重新检测", card)
        refresh.setStyleSheet(
            "QPushButton{background:transparent;border:none;font-size:11.5px;"
            f"color:{c['accent']};}}")
        refresh.clicked.connect(self._refresh)
        foot.addWidget(refresh)
        foot.addStretch(1)
        done = PushButton("关闭", card); done.setFixedHeight(34)
        done.setStyleSheet(
            f"QPushButton{{background:{c['accent']};color:#FFFFFF;border:none;"
            "border-radius:9px;padding:0 20px;font-size:12px;font-weight:600;}")
        done.clicked.connect(self.accept)
        foot.addWidget(done)
        lay.addLayout(foot)

    def set_devices(self, devices):
        self._all = list(devices or [])
        # 重新构建最简单的办法：关闭后再打开会丢失位置；这里只更新离线列表不可行，
        # 用重建 UI 的成本换正确性，先关闭提示用户重新打开
        self.net_label.setText("设备列表已更新，重新打开可查看最新离线状态")

    def _on_probe(self, ok, detail):
        try:
            if ok:
                self.net_label.setText("米家云：连接正常（%s）" % detail)
                self.net_label.setStyleSheet(
                    "background:transparent;color:%s;font-size:11px;"
                    % _c()["good"])
            else:
                self.net_label.setText("米家云：无法连接，先检查网络或米家服务")
                self.net_label.setStyleSheet(
                    "background:transparent;color:%s;font-size:11px;"
                    % _c()["bad"])
        except Exception:
            pass

    def _refresh(self):
        self.net_label.setText("正在重新同步设备…")
        self.refreshRequested.emit()
        self._probe.check()

    def _copy(self):
        try:
            offline = [d for d in self._all if not d.get("isOnline")]
            lines = ["嘉米智控 · 离线诊断",
                     "设备 %d · 在线 %d · 离线 %d" % (len(self._all), len(self._all) - len(offline), len(offline)),
                     self.net_label.text(), ""]
            for d in offline:
                ts = int(d.get("last_online") or 0)
                last = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "未知"
                lines.append("%s · %s · %s · 最后在线 %s" % (
                    d.get("name") or "设备", d.get("room") or "未分房间",
                    d.get("model") or "", last))
            QApplication.clipboard().setText("\n".join(lines))
            self.net_label.setText("报告已复制到剪贴板")
        except Exception:
            pass

    def show_centered(self):
        try:
            if self.parent() is not None:
                g = self.parent().frameGeometry()
                self.move(g.center().x() - self.width() // 2,
                          g.center().y() - self.height() // 2)
        except Exception:
            pass
        return self.exec()
