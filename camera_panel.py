# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""摄像头面板：地址配置 + ffmpeg 抓帧预览 + 外部播放器打开

设计取舍：
- **不在 Qt 里解码**（QMediaPlayer 的 RTSP 在 Windows 上极不稳定，崩溃会带崩 UI）
- 走 ffmpeg 子进程抓单帧（MJPEG），约 1.2 秒一帧 → 近似实时预览，进程隔离
- 需要完整流畅画面时，一键用 ffplay / VLC / PotPlayer 打开
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit,
                               QSizePolicy, QTextBrowser, QVBoxLayout, QWidget)
from qfluentwidgets import CaptionLabel, PushButton, isDarkTheme

log = logging.getLogger("jiami.camera")


def _theme():
    dark = isDarkTheme()
    return {
        "bg": "#1E1F22" if dark else "#F7F8FA",
        "card": "#26282C" if dark else "#FFFFFF",
        "text": "#E5E7EB" if dark else "#111827",
        "sub": "#9CA3AF" if dark else "#6B7280",
    }


def find_ffmpeg():
    """找 ffmpeg：PATH → winget 安装目录 → 常见路径"""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    roots = [
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"),
        r"C:\ffmpeg\bin", r"C:\Program Files\ffmpeg\bin",
    ]
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            if "ffmpeg.exe" in filenames:
                return os.path.join(dirpath, "ffmpeg.exe")
            if dirpath.count(os.sep) - root.count(os.sep) > 4:
                dirnames[:] = []
    return None


def find_ffprobe():
    ff = find_ffmpeg()
    if ff:
        p = os.path.join(os.path.dirname(ff), "ffprobe.exe")
        if os.path.isfile(p):
            return p
    return shutil.which("ffprobe")


def find_ffplay():
    ff = find_ffmpeg()
    if ff:
        p = os.path.join(os.path.dirname(ff), "ffplay.exe")
        if os.path.isfile(p):
            return p
    return shutil.which("ffplay")


# ---------------- 一键查找局域网 RTSP ----------------
RTSP_PATHS = ["/stream1", "/live/ch00_0", "/11", "/onvif1", "/h264", "/live"]
HTTP_PATHS = ["/video", "/mjpeg", "/snapshot.jpg"]


def _local_subnets():
    """拿本机 IPv4 的 /24 网段"""
    import socket
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    nets = set()
    for ip in ips:
        if ip.startswith("127.") or ip.startswith("169.254."):
            continue
        nets.add(".".join(ip.split(".")[:3]))
    return sorted(nets)


def _port_open(host, port, timeout=0.18):
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((host, port)) == 0
    except Exception:
        return False
    finally:
        try:
            s.close()
        except Exception:
            pass


def scan_lan_rtsp(ffprobe=None, progress=None):
    """扫本机 /24 网段的 554/8554/8080，再用 ffprobe 验常见路径"""
    from concurrent.futures import ThreadPoolExecutor
    found = []
    nets = _local_subnets()
    if not nets:
        return found
    hosts = []
    for net in nets[:2]:
        hosts += ["%s.%d" % (net, i) for i in range(1, 255)]
    open_hosts = []

    def probe_host(hp):
        host, port = hp
        if _port_open(host, port):
            return (host, port)
        return None

    tasks = [(h, p) for h in hosts for p in (554, 8554, 8080)]
    if progress:
        try:
            progress("扫描网段 %s …" % ", ".join(nets[:2]))
        except Exception:
            pass
    with ThreadPoolExecutor(max_workers=128) as ex:
        for r in ex.map(probe_host, tasks, chunksize=8):
            if r:
                open_hosts.append(r)
    if progress:
        try:
            progress("发现 %d 个可疑端口，正在验证视频流…" % len(open_hosts))
        except Exception:
            pass
    if not ffprobe:
        return [{"url": "rtsp://%s:%d%s" % (h, p, RTSP_PATHS[0]),
                 "codec": "?", "size": "", "fps": ""} for h, p in open_hosts]

    def probe_url(cand):
        host, port, url = cand
        cmd = [ffprobe, "-v", "error"]
        if url.startswith("rtsp"):
            cmd += ["-rtsp_transport", "tcp"]
        cmd += ["-select_streams", "v:0",
                "-show_entries", "stream=codec_name,width,height,avg_frame_rate",
                "-of", "json", "-i", url]
        import subprocess as sp
        try:
            pr = sp.run(cmd, capture_output=True, timeout=4)
            if pr.returncode != 0 or not (pr.stdout or b"").strip():
                return None
            import json
            st = (json.loads(pr.stdout.decode("utf-8", "ignore")).get("streams") or [{}])[0]
            return {"url": url, "codec": str(st.get("codec_name") or "?"),
                    "size": "%sx%s" % (st.get("width") or "?", st.get("height") or "?"),
                    "fps": str(st.get("avg_frame_rate") or "")}
        except Exception:
            return None

    cands = []
    for host, port in open_hosts:
        if port == 554:
            cands += [(host, port, "rtsp://%s:554%s" % (host, p)) for p in RTSP_PATHS[:3]]
        elif port == 8554:
            cands += [(host, port, "rtsp://%s:8554%s" % (host, p)) for p in RTSP_PATHS[:2]]
        else:
            cands += [(host, port, "http://%s:8080%s" % (host, p)) for p in HTTP_PATHS[:2]]
    if not cands:
        return found
    with ThreadPoolExecutor(max_workers=12) as ex:
        for r in ex.map(probe_url, cands, chunksize=1):
            if r:
                found.append(r)
    return found


class _Placeholder(QWidget):
    """未取流时的占位画面：LIVE 角标 + 说明"""

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self._text = text
        self.setMinimumHeight(180)

    def set_text(self, text):
        self._text = text
        self.update()

    def paintEvent(self, e):
        c = _theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(c["card"]))
        badge = QRectF(14, 14, 54, 22)
        p.setBrush(QColor("#EF4444"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(badge, 11, 11)
        f = QFont("Microsoft YaHei UI")
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, "LIVE")
        f2 = QFont("Microsoft YaHei UI")
        f2.setPixelSize(11)
        p.setFont(f2)
        p.setPen(QColor(c["sub"]))
        p.drawText(self.rect().adjusted(20, 46, -20, -16),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
                   | Qt.TextFlag.TextWordWrap, self._text)


class CameraPanel(QDialog):
    """摄像头：配置地址 + 预览 + 外部播放器"""

    saved = Signal(str, str)

    def __init__(self, parent, card, cfg=None):
        super().__init__(parent)
        self.card = card
        self.did = str(getattr(card, "did", ""))
        self.cfg = cfg if isinstance(cfg, dict) else {}
        self.name = str(getattr(card, "name", "摄像头"))
        self._timer = QTimer(self)
        self._timer.setInterval(1200)
        self._timer.timeout.connect(self._shot)
        self._busy = False
        self._err_count = 0
        self._ffmpeg = find_ffmpeg()
        self._ffprobe = find_ffprobe()
        self._ffplay = find_ffplay()
        self.setWindowTitle(self.name)
        self.setModal(True)
        self.resize(560, 470)
        self._build()
        self._load_saved()

    # ---------------- UI ----------------
    def _build(self):
        c = _theme()
        self.setStyleSheet(f"QDialog{{background:{c['bg']};}}")
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        title = QLabel(self.name, self)
        title.setStyleSheet(
            f"background:transparent;color:{c['text']};font-size:15px;font-weight:600;")
        root.addWidget(title)
        note = QLabel(
            "米家摄像头不对外开放视频流，电脑上无法直接播放——这是米家的限制，不是软件偷懒。\n"
            "要看监控画面，请用手机上的米家 App；本面板用于管理它的状态和地址。",
            self)
        note.setWordWrap(True)
        note.setStyleSheet("background:transparent;color:#9CA3AF;font-size:11px;"
                           "line-height:1.6;")
        root.addWidget(note)
        guide_row = QHBoxLayout()
        guide_row.setContentsMargins(0, 0, 0, 0)
        self.btn_guide = PushButton("怎么获取视频流地址？", self)
        self.btn_guide.clicked.connect(self._show_guide)
        guide_row.addWidget(self.btn_guide, 0)
        self.btn_adv = PushButton("进阶方案（需要额外设备）", self)
        self.btn_adv.clicked.connect(self._show_advanced)
        guide_row.addWidget(self.btn_adv, 0)
        guide_row.addStretch(1)
        root.addLayout(guide_row)

        self.video_host = QWidget(self)
        vl = QVBoxLayout(self.video_host)
        vl.setContentsMargins(0, 0, 0, 0)
        self.view = QLabel(self.video_host)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setMinimumSize(320, 220)
        self.view.setSizePolicy(QSizePolicy.Policy.Expanding,
                                QSizePolicy.Policy.Expanding)
        self.view.setStyleSheet("background:#000000;border-radius:10px;")
        self.view.hide()
        vl.addWidget(self.view, 1)
        self.placeholder = _Placeholder(
            "填写 RTSP 地址后点「预览」\n"
            "例如 rtsp://user:pass@192.168.1.10:554/stream1", self.video_host)
        vl.addWidget(self.placeholder, 1)
        root.addWidget(self.video_host, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("rtsp://用户名:密码@192.168.1.10:554/stream1")
        self.edit.setMinimumHeight(34)
        row.addWidget(self.edit, 1)
        self.btn_play = PushButton("预览", self)
        self.btn_play.clicked.connect(self._on_save_play)
        row.addWidget(self.btn_play)
        self.btn_probe = PushButton("检测", self)
        self.btn_probe.setToolTip("用 ffprobe 看编码/分辨率，判断地址是否可用")
        self.btn_probe.clicked.connect(self._probe)
        row.addWidget(self.btn_probe)
        self.btn_stop = PushButton("停止", self)
        self.btn_stop.clicked.connect(self._stop)
        row.addWidget(self.btn_stop)
        root.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.btn_copy = PushButton("复制地址", self)
        self.btn_copy.clicked.connect(self._copy)
        row2.addWidget(self.btn_copy)
        self.btn_ext = PushButton("用播放器看", self)
        self.btn_ext.clicked.connect(self._open_external)
        row2.addWidget(self.btn_ext)
        self.btn_scan = PushButton("扫局域网摄像头", self)
        self.btn_scan.setToolTip("扫描局域网里的 RTSP/HTTP 摄像头并自动验证")
        self.btn_scan.clicked.connect(self._scan_lan)
        row2.addWidget(self.btn_scan)

        self.btn_g2r = PushButton("复制转接配置", self)
        self.btn_g2r.setToolTip("复制一份 go2rtc 配置模板（米家摄像头通用方案）")
        self.btn_g2r.clicked.connect(self._gen_go2rtc)
        row2.addWidget(self.btn_g2r)
        row2.addStretch(1)
        self.status = CaptionLabel("", self)
        self.status.setStyleSheet("background:transparent;color:#9CA3AF;font-size:10px;")
        row2.addWidget(self.status)
        root.addLayout(row2)

        if not self._ffmpeg:
            self.status.setText("未找到 ffmpeg，预览不可用")

    def _show_guide(self, _checked=False):
        """内置取流教程：直接渲染 docs/CAMERA_STREAM_GUIDE.md"""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "docs", "CAMERA_STREAM_GUIDE.md")
        dlg = QDialog(self)
        dlg.setWindowTitle("怎么获取摄像头视频流地址")
        dlg.resize(760, 640)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        tb = QTextBrowser(dlg)
        tb.setOpenExternalLinks(True)
        tb.setStyleSheet(
            "QTextBrowser{background:#FFFFFF;border:none;border-radius:10px;"
            "padding:12px;font-size:12px;color:#1F2937;}")
        try:
            with open(path, "r", encoding="utf-8") as f:
                tb.setMarkdown(f.read())
        except Exception:
            tb.setPlainText("教程文件缺失：docs/CAMERA_STREAM_GUIDE.md")
        lay.addWidget(tb, 1)
        row = QHBoxLayout()
        btn_open = PushButton("用系统程序打开完整教程", dlg)
        def _open():
            try:
                os.startfile(path)
            except Exception:
                log.debug("打开教程失败")
        btn_open.clicked.connect(_open)
        row.addWidget(btn_open)
        row.addStretch(1)
        btn_close = PushButton("知道了", dlg)
        btn_close.clicked.connect(dlg.accept)
        row.addWidget(btn_close)
        lay.addLayout(row)
        dlg.exec()

    def _load_saved(self):
        try:
            streams = (self.cfg.get("streams") or {})
            url = str(streams.get(self.did) or "")
            if url:
                self.edit.setText(url)
                self.placeholder.set_text("已保存地址，点「预览」开始抓帧")
        except Exception:
            pass

    # ---------------- 预览 ----------------
    def _on_save_play(self):
        url = self._clean_url(self.edit.text())
        if not url:
            self.placeholder.set_text("请先填写视频流地址")
            return
        try:
            import api as A
            cfg = A.load_cfg()
            streams = dict(cfg.get("streams") or {})
            streams[self.did] = url
            cfg["streams"] = streams
            A.save_cfg(cfg)
            self.saved.emit(self.did, url)
        except Exception:
            log.debug("保存流地址失败")
        if not self._ffmpeg:
            self.placeholder.set_text(
                "本机没有 ffmpeg，无法在应用内抓帧\n"
                "可以点「外部播放器打开」，或用「复制地址」到 VLC 观看")
            return
        self._err_count = 0
        self.status.setText("正在连接…")
        self._timer.start()
        self._shot()

    def _scan_lan(self):
        """一键扫描局域网摄像头（RTSP 554/8554 + HTTP 8080）"""
        if not self._ffprobe:
            self.status.setText("缺少 ffprobe，无法验证视频流")
            return
        self.status.setText("正在扫描局域网…")
        self.placeholder.set_text("正在扫描局域网里的摄像头…\n"
                                  "会扫 554 / 8554 / 8080 端口并验证常见路径，约 10~30 秒")
        fp = self._ffprobe
        def progress(msg):
            try:
                self.status.setText(msg)
            except Exception:
                pass
        def work():
            return scan_lan_rtsp(fp, progress)
        from async_task import run
        run(work, on_ok=self._on_scan_ok, on_err=self._on_scan_err, timeout=90.0)

    def _on_scan_ok(self, found):
        found = list(found or [])
        if not found:
            self.status.setText("没扫到 RTSP 摄像头")
            self.placeholder.set_text(
                "局域网里没找到可直连的摄像头。\n\n"
                "米家云台/小白这类摄像头默认只走米家私有云，不开放 RTSP；\n"
                "两条可行路：\n"
                "① 用「go2rtc 配置」生成模板，配 Home Assistant 转流\n"
                "② 换支持 ONVIF 的摄像头/固件")
            self.placeholder.show()
            return
        self.status.setText("发现 %d 个可用地址" % len(found))
        self._show_scan_results(found)

    def _on_scan_err(self, msg):
        self.status.setText("扫描失败")
        self.placeholder.set_text("扫描失败：%s" % str(msg)[:120])
        self.placeholder.show()

    def _show_scan_results(self, found):
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        dlg = QDialog(self)
        dlg.setWindowTitle("发现 %d 个摄像头地址" % len(found))
        dlg.resize(560, 320)
        lay = QVBoxLayout(dlg)
        tip = QLabel("双击一条填入地址；或选中后点「用这个地址」", dlg)
        tip.setStyleSheet("color:#6B7280;font-size:11px;")
        lay.addWidget(tip)
        lw = QListWidget(dlg)
        for item in found:
            text = "%s    [%s %s %s]" % (item.get("url"), item.get("codec"),
                                         item.get("size"), item.get("fps"))
            lw.addItem(QListWidgetItem(text))
        lay.addWidget(lw, 1)
        row = QHBoxLayout()
        def use():
            i = lw.currentRow()
            if 0 <= i < len(found):
                self.edit.setText(found[i].get("url") or "")
                dlg.accept()
                self.status.setText("已填入，点「检测」验证")
        lw.itemDoubleClicked.connect(lambda _it: use())
        btn = PushButton("用这个地址", dlg)
        btn.clicked.connect(use)
        row.addWidget(btn)
        row.addStretch(1)
        close = PushButton("关闭", dlg)
        close.clicked.connect(dlg.reject)
        row.addWidget(close)
        lay.addLayout(row)
        lw.setCurrentRow(0)
        dlg.exec()

    def _show_advanced(self):
        """进阶方案：说清楚代价，再给两条路"""
        dlg = QDialog(self)
        dlg.setWindowTitle("想让电脑看到监控画面？")
        dlg.resize(640, 460)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        title = QLabel("先说结论：米家摄像头没有电脑能直接播的地址", dlg)
        title.setStyleSheet("font-size:15px;font-weight:700;")
        lay.addWidget(title)
        body = QLabel(
            "它的画面用米家私有协议加密，只有米家 App 能解。\n"
            "想在电脑上看，只有两条路，而且都需要额外投入：\n\n"
            "【路 1】加一台常开的设备做中转（NAS / 旧笔记本 / 树莓派）\n"
            "  在上面装免费的 Home Assistant，登录你的米家账号，\n"
            "  就能把画面转成通用视频地址，填进本软件即可预览。\n"
            "  难度：中等，一般 20~40 分钟；不想折腾可以找懂的朋友帮忙。\n\n"
            "【路 2】换一台支持标准视频流（ONVIF/RTSP）的摄像头\n"
            "  插上就能拿到地址，本软件直接预览，不需要中转。\n"
            "  难度：最简单，但要花钱买设备。\n\n"
            "如果你只是偶尔看一眼，直接用手机米家 App 最省事。",
            dlg)
        body.setWordWrap(True)
        body.setStyleSheet("font-size:13px;line-height:1.8;")
        lay.addWidget(body, 1)
        row = QHBoxLayout()
        b1 = PushButton("我确定要走中转（打开向导）", dlg)
        b1.clicked.connect(lambda: (dlg.accept(), self._ha_wizard()))
        row.addWidget(b1)
        b2 = PushButton("算了，用手机看", dlg)
        b2.clicked.connect(dlg.reject)
        row.addWidget(b2)
        row.addStretch(1)
        lay.addLayout(row)
        dlg.exec()

    def _ha_wizard(self):
        try:
            from ha_wizard import HAWizard
        except Exception as e:
            self.status.setText("向导不可用：%s" % e)
            return
        def done(url):
            self.edit.setText(url)
            self.status.setText("已填入 go2rtc 地址，点「检测」验证")
        dlg = HAWizard(self, on_done=done)
        dlg.exec()

    def _gen_go2rtc(self):
        """复制 go2rtc 配置模板（米家摄像头没有 RTSP 时的通用方案）"""
        yaml = (
            "# 米家摄像头（无局域网监控）→ Home Assistant 转 RTSP\n"
            "# 1) HA 装 Xiaomi Miot Auto，登录小米账号，确认出现 camera.xxx 实体\n"
            "# 2) 加载项商店装 go2rtc，配置里加：\n"
            "streams:\n"
            "  xiaomi_cam: hass://camera.xxx   # xxx 换成你的实体名\n"
            "# 3) 打开 http://<HA地址>:1984/ → 点 xiaomi_cam → 复制 RTSP 地址\n"
            "# 4) 把地址填进本软件 → 检测 → 预览\n")
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(yaml)
            self.status.setText("go2rtc 配置已复制到剪贴板")
        except Exception:
            log.debug("复制 go2rtc 配置失败")

    def _clean_url(self, url):
        """去掉首尾空格/引号，空格转义（很多人是从教程里复制带空格的）"""
        u = str(url or "").strip().strip('"\'')
        return u.replace(" ", "%20")

    def _probe(self):
        """ffprobe 探测：编码 / 分辨率 / 帧率，给出中文结论"""
        url = self._clean_url(self.edit.text())
        if not url:
            self.placeholder.set_text("先填地址再点「检测」")
            return
        if not self._ffprobe:
            self.status.setText("未找到 ffprobe，无法检测")
            return
        self.status.setText("检测中…")
        ffprobe = self._ffprobe

        def work():
            cmd = [ffprobe, "-v", "error"]
            if url.lower().startswith("rtsp://"):
                cmd += ["-rtsp_transport", "tcp"]
            cmd += ["-select_streams", "v:0",
                    "-show_entries", "stream=codec_name,width,height,avg_frame_rate",
                    "-of", "json", "-i", url]
            try:
                proc = subprocess.run(cmd, capture_output=True, timeout=12)
            except subprocess.TimeoutExpired:
                raise RuntimeError("连接超时（12 秒无响应）")
            except FileNotFoundError:
                raise RuntimeError("找不到 ffprobe")
            if proc.returncode != 0 or not (proc.stdout or b"").strip():
                err = (proc.stderr or b"").decode("utf-8", "ignore").strip()
                raise RuntimeError(err.splitlines()[-1] if err else "检测失败")
            return proc.stdout.decode("utf-8", "ignore")

        from async_task import run
        run(work, on_ok=self._on_probe_ok, on_err=self._on_probe_err, timeout=14.0)

    def _on_probe_ok(self, raw):
        import json
        try:
            data = json.loads(raw or "{}")
            st = (data.get("streams") or [{}])[0]
            codec = str(st.get("codec_name") or "?").lower()
            w, h = st.get("width"), st.get("height")
            fr = str(st.get("avg_frame_rate") or "0/1")
            try:
                num, den = fr.split("/")
                fps = round(float(num) / float(den), 1) if float(den) else 0
            except Exception:
                fps = 0
        except Exception:
            codec, w, h, fps = "?", None, None, 0
        name = {"h264": "H.264", "hevc": "H.265", "h265": "H.265",
                "mjpeg": "MJPEG", "mpeg4": "MPEG-4"}.get(codec, codec.upper())
        text = "%s · %s×%s · %sfps" % (name, w or "?", h or "?", fps or "?")
        self.status.setText("检测通过：" + text)
        tip = ""
        if codec in ("hevc", "h265"):
            tip = ("\n\n⚠️ 这是 H.265，部分播放器/抓帧会失败：\n"
                   "在摄像头设置里把编码改成 H.264 再用预览。")
        elif w and h and (w * h) >= 3840 * 2160:
            tip = "\n\n提示：4K 码流很吃带宽，卡的话换子码流（/stream2）。"
        self.placeholder.set_text("地址可用\n" + text + tip)
        self.placeholder.show()
        self.view.hide()

    def _on_probe_err(self, msg):
        text = str(msg or "")
        if text.startswith("Command ") or "returned non-zero" in text:
            text = "无法连接或地址无效"
        hint = "检查地址/账号密码，或该摄像头没开局域网取流"
        if "401" in text or "Unauthorized" in text:
            hint = "账号或密码不对（401）"
        elif "timed out" in text.lower():
            hint = "连接超时：检查 IP、端口、是否同一局域网"
        elif "Invalid data" in text:
            hint = "地址路径不对：试试 /stream1、/live/ch00_0、/11"
        elif "hevc" in text.lower() or "h265" in text.lower():
            hint = "H.265 编码，切到 H.264"
        self.status.setText("检测失败")
        self.placeholder.set_text("检测失败：%s\n%s" % (text[:160] or "未知错误", hint))
        self.placeholder.show()

    def _shot(self):
        if self._busy:
            return
        url = self._clean_url(self.edit.text())
        if not url or not self._ffmpeg:
            return
        self._busy = True
        ff = self._ffmpeg

        def work():
            cmd = [ff, "-hide_banner", "-loglevel", "error"]
            # rtsp_transport 只对 rtsp:// 有效，其它协议加了会直接报错
            if url.lower().startswith("rtsp://"):
                cmd += ["-rtsp_transport", "tcp"]
            cmd += ["-i", url, "-frames:v", "1",
                    "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
            try:
                proc = subprocess.run(cmd, capture_output=True, timeout=10)
            except subprocess.TimeoutExpired:
                raise RuntimeError("连接超时（10 秒无响应）")
            except FileNotFoundError:
                raise RuntimeError("找不到 ffmpeg")
            data = proc.stdout or b""
            if not data:
                err = (proc.stderr or b"").decode("utf-8", "ignore").strip()
                raise RuntimeError(err.splitlines()[-1] if err else "没有取到画面")
            return data

        from async_task import run
        run(work, on_ok=self._on_frame, on_err=self._on_shot_err, timeout=12.0)

    def _on_frame(self, data):
        self._busy = False
        try:
            pm = QPixmap()
            if not pm.loadFromData(bytes(data)):
                return
            self._pix = pm
            self._render()
            self.view.show()
            self.placeholder.hide()
            self._err_count = 0
            self.status.setText("预览中 · 约 1.2 秒一帧")
        except Exception:
            log.debug("帧渲染失败")

    def _render(self):
        """按当前控件尺寸重新缩放（窗口 resize 后不会糊/变小）"""
        try:
            pm = getattr(self, "_pix", None)
            if pm is None or pm.isNull():
                return
            self.view.setPixmap(pm.scaled(
                self.view.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        except Exception:
            pass

    def _on_shot_err(self, msg):
        self._busy = False
        self._err_count += 1
        if self._err_count >= 3:
            self._timer.stop()
        text = str(msg or "")
        if text.startswith("Command ") or "returned non-zero" in text:
            text = "无法连接或地址无效"
        hint = "检查地址/账号密码，或该摄像头未开启局域网取流"
        if "401" in text or "Unauthorized" in text:
            hint = "账号或密码不对（401）"
        elif "timed out" in text.lower() or "超时" in text:
            hint = "连接超时，检查 IP/端口/网络"
        elif "Invalid data" in text:
            hint = "流格式不支持，换成 /stream1 或子码流试试"
        if self._err_count <= 1:
            self.placeholder.set_text("取流失败：%s\n%s" % (text[:120] or "未知错误", hint))
            self.placeholder.show()
            self.view.hide()
        self.status.setText("重试中（%d/3）…" % self._err_count)

    def _stop(self):
        self._timer.stop()
        self._busy = False
        self.status.setText("已停止")
        try:
            self.view.hide()
            self.placeholder.show()
            self.placeholder.set_text("已停止预览，点「预览」重新开始")
        except Exception:
            pass

    # ---------------- 其他 ----------------
    def _copy(self):
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText((self.edit.text() or "").strip())
            self.status.setText("地址已复制")
        except Exception:
            log.debug("复制失败")

    def _open_external(self):
        url = (self.edit.text() or "").strip()
        if not url:
            self.status.setText("先填地址")
            return
        try:
            if self._ffplay:
                subprocess.Popen([self._ffplay, "-rtsp_transport", "tcp", url],
                                 close_fds=True,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                self.status.setText("已用 ffplay 打开")
                return
            for exe in (shutil.which("vlc"), shutil.which("mpv"),
                        r"C:\Program Files\VideoLAN\VLC\vlc.exe"):
                if exe and os.path.exists(exe):
                    subprocess.Popen([exe, url], close_fds=True,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    self.status.setText("已用外部播放器打开")
                    return
            self.status.setText("未找到播放器，用「复制地址」到 VLC")
        except Exception as e:
            log.debug("外部播放失败: %s", e)
            self.status.setText("外部播放器启动失败")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._render()

    def closeEvent(self, e):
        self._timer.stop()
        super().closeEvent(e)
