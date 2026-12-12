# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""一键配置向导（全中文）：把米家摄像头接进本软件

给不懂技术的用户：只需要「家庭中枢地址」+「访问密码」两个输入，
点一个大按钮，剩下全自动（读摄像头 → 下载转接组件 → 启动 → 填地址）。

家庭中枢 = Home Assistant（开源的家庭控制中心，装在 NAS/小主机/树莓派上）。
"""
from __future__ import annotations

import logging
import os
import socket
import subprocess
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel,
                               QLineEdit, QVBoxLayout)
from qfluentwidgets import CaptionLabel, PushButton

log = logging.getLogger("jiami.ha")

BASE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                        "JiaMiControl", "go2rtc")
EXE_PATH = os.path.join(BASE_DIR, "go2rtc.exe")
CFG_PATH = os.path.join(BASE_DIR, "go2rtc.yaml")
DOWNLOAD_URL = ("https://github.com/AlexxIT/go2rtc/releases/latest/download/"
                "go2rtc_win64.zip")


def port_open(port, host="127.0.0.1", timeout=0.25):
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


def ensure_go2rtc():
    """没有就下载转接组件（约 20MB），返回路径"""
    if os.path.isfile(EXE_PATH):
        return EXE_PATH
    os.makedirs(BASE_DIR, exist_ok=True)
    import io
    import zipfile
    import requests
    log.info("下载 go2rtc：%s", DOWNLOAD_URL)
    r = requests.get(DOWNLOAD_URL, timeout=120)
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".exe")]
        if not names:
            raise RuntimeError("组件包不完整")
        with z.open(names[0]) as f, open(EXE_PATH, "wb") as out:
            out.write(f.read())
    return EXE_PATH


def detect_ha_hosts():
    """扫局域网 8123（家庭中枢）/ 1984（转接组件），返回候选地址"""
    from concurrent.futures import ThreadPoolExecutor
    hosts = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                hosts.append(".".join(ip.split(".")[:3]))
    except Exception:
        pass
    try:
        ss = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ss.connect(("8.8.8.8", 80))
        hosts.append(".".join(ss.getsockname()[0].split(".")[:3]))
        ss.close()
    except Exception:
        pass
    hosts = sorted(set(h for h in hosts if h))
    targets = [(h, p) for h in hosts[:2] for p in ("%d.%d" % (0, 1),)]
    cand = []
    for base in hosts[:2]:
        for i in range(1, 255):
            cand.append(("%s.%d" % (base, i), 8123))
            cand.append(("%s.%d" % (base, i), 1984))

    def probe(hp):
        host, port = hp
        ss = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        ss.settimeout(0.12)
        try:
            if ss.connect_ex((host, port)) == 0:
                return "http://%s:%d" % (host, port)
        except Exception:
            return None
        finally:
            try:
                ss.close()
            except Exception:
                pass
        return None

    found = []
    with ThreadPoolExecutor(max_workers=128) as ex:
        for r in ex.map(probe, cand, chunksize=16):
            if r:
                found.append(r)
    return found


def fetch_cameras(base, token):
    """读取家庭中枢里的摄像头（返回 [(实体, 中文名)]）"""
    import requests
    base = str(base or "").strip().rstrip("/")
    if not base:
        raise RuntimeError("还没填家庭中枢地址")
    if not base.startswith("http"):
        base = "http://" + base
    try:
        r = requests.get(base + "/api/states",
                         headers={"Authorization": "Bearer " + str(token or "").strip()},
                         timeout=15)
    except requests.exceptions.ConnectionError:
        raise RuntimeError("连不上这个地址：检查是否同一局域网、端口是否正确")
    except requests.exceptions.Timeout:
        raise RuntimeError("连接超时：家庭中枢可能没开机")
    if r.status_code == 401:
        raise RuntimeError("访问密码不对，请重新复制一次")
    if r.status_code != 200:
        raise RuntimeError("家庭中枢返回异常（%d）" % r.status_code)
    out = []
    for st in r.json() or []:
        eid = str(st.get("entity_id") or "")
        if not eid.startswith("camera."):
            continue
        attrs = st.get("attributes") or {}
        name = attrs.get("friendly_name") or eid.split(".", 1)[1]
        out.append((eid, str(name)))
    return out


def write_config(entity_id):
    """生成转接组件配置：把中枢里的摄像头变成标准视频地址"""
    os.makedirs(BASE_DIR, exist_ok=True)
    name = "".join(ch if (ch.isalnum() or ch in "_-") else "_"
                   for ch in entity_id.split(".", 1)[-1])[:40] or "cam"
    with open(CFG_PATH, "w", encoding="utf-8") as f:
        f.write("log:\n  level: warn\n\n")
        f.write("rtsp:\n  listen: \":8554\"\n\n")
        f.write("streams:\n")
        f.write("  %s: hass://%s\n" % (name, entity_id))
    return name


def start_go2rtc():
    """启动转接组件（已在运行就直接用）"""
    if port_open(8554):
        return
    exe = ensure_go2rtc()
    creation = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creation = subprocess.CREATE_NO_WINDOW
    subprocess.Popen([exe, "-config", CFG_PATH],
                     cwd=BASE_DIR, creationflags=creation,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if port_open(8554):
            return
        time.sleep(0.25)
    raise RuntimeError("转接组件没启动成功，可能是防火墙拦了（请允许 8554 端口）")


class HAWizard(QDialog):
    """全中文向导：两个输入 + 一个按钮"""

    def __init__(self, parent=None, on_done=None):
        super().__init__(parent)
        self.on_done = on_done
        self._cams = []
        self.setWindowTitle("一键接入摄像头")
        self.setModal(True)
        self.resize(620, 500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)

        title = QLabel("把米家摄像头接进来（自动配置）", self)
        title.setStyleSheet("font-size:16px;font-weight:700;")
        lay.addWidget(title)

        tip = QLabel(
            "先说清楚：这里说的「家庭中枢」不是路由器，也不是米家自带的东西。\n"
            "它是另一个免费软件（Home Assistant），要你自己装在 NAS / 旧电脑 / 树莓派上。\n"
            "装好之后，它会用你的米家账号把摄像头画面转成标准视频地址。",
            self)
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#6B7280;font-size:12px;line-height:1.6;")
        lay.addWidget(tip)

        # 步骤 1
        s1 = QLabel("第 1 步　家庭中枢的网址（⚠️ 不是路由器网址）", self)
        s1.setStyleSheet("font-size:13px;font-weight:600;margin-top:6px;")
        lay.addWidget(s1)
        self.url = QLineEdit(self)
        self.url.setPlaceholderText("例如 192.168.1.10:8123 —— 装了 Home Assistant 才会有这个地址")
        self.url.setMinimumHeight(34)
        lay.addWidget(self.url)

        # 步骤 2
        s2 = QLabel("第 2 步　访问密码（Home Assistant 里生成的长期令牌，不是 WiFi 密码）", self)
        s2.setStyleSheet("font-size:13px;font-weight:600;margin-top:4px;")
        lay.addWidget(s2)
        self.token = QLineEdit(self)
        self.token.setPlaceholderText("在家庭中枢网页里 左下角头像 → 个人资料 → 页面最下方「长期访问令牌」→ 创建")
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setMinimumHeight(34)
        lay.addWidget(self.token)

        self.btn_how = PushButton("密码在哪找？点我看图说明", self)
        self.btn_how.clicked.connect(self._howto)
        lay.addWidget(self.btn_how)

        # 步骤 3
        s3 = QLabel("第 3 步　选摄像头", self)
        s3.setStyleSheet("font-size:13px;font-weight:600;margin-top:4px;")
        lay.addWidget(s3)
        self.combo = QComboBox(self)
        self.combo.setMinimumHeight(34)
        self.combo.setPlaceholderText("先点下面的「连接并读取摄像头」")
        lay.addWidget(self.combo)

        # 大按钮
        self.btn_run = PushButton("连接并自动配置（会下载约 20MB 组件）", self)
        self.btn_run.setMinimumHeight(40)
        self.btn_run.clicked.connect(self._run_all)
        lay.addWidget(self.btn_run)

        self.status = CaptionLabel("正在查找你局域网里有没有装好的家庭中枢…", self)
        self.status.setStyleSheet("color:#6B7280;font-size:12px;")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(200, self._auto_detect)

        lay.addStretch(1)
        row = QHBoxLayout()
        self.btn_what = PushButton("家庭中枢是什么？", self)
        self.btn_what.clicked.connect(self._what_is_ha)
        row.addWidget(self.btn_what)
        self.btn_no_ha = PushButton("我没有，还能看吗？", self)
        self.btn_no_ha.clicked.connect(self._no_ha)
        row.addWidget(self.btn_no_ha)
        row.addStretch(1)
        close = PushButton("关闭", self)
        close.clicked.connect(self.reject)
        row.addWidget(close)
        lay.addLayout(row)

    def _auto_detect(self):
        try:
            found = detect_ha_hosts()
        except Exception:
            found = []
        if not found:
            self.status.setText(
                "没找到装好的家庭中枢。没有它，米家摄像头的画面转不出来。\n"
                "点左下角「家庭中枢是什么？」了解；点「我没有，还能看吗？」看替代方案。")
            return
        self.url.setText(found[0])
        self.status.setText("已在你局域网发现一个家庭中枢：%s（已自动填好，填上密码即可）"
                            % found[0])

    # ---------- 说明 ----------
    def _howto(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("访问密码在哪找")
        dlg.resize(560, 360)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(8)
        text = QLabel(
            "① 用浏览器打开你的家庭中枢（Home Assistant）网页\n"
            "② 点左下角你的头像\n"
            "③ 拉到页面最下方，找到「长期访问令牌」\n"
            "④ 点「创建令牌」，随便起个名字（比如 嘉米智控）\n"
            "⑤ 复制那一串字符，粘贴到上面的第 2 步\n\n"
            "注意：这串密码只显示一次，关掉就看不到了，建议先粘到记事本。",
            dlg)
        text.setWordWrap(True)
        text.setStyleSheet("font-size:13px;line-height:1.8;")
        lay.addWidget(text, 1)
        ok = PushButton("知道了", dlg)
        ok.clicked.connect(dlg.accept)
        lay.addWidget(ok, 0, Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    def _what_is_ha(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("家庭中枢是什么")
        dlg.resize(600, 420)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(8)
        t = QLabel(
            "它叫 Home Assistant，是一个免费的开源软件，作用是「把各家设备统一管起来」。\n\n"
            "为什么需要它？\n"
            "米家摄像头的画面是加密的私有协议，只给米家自己的 App 看。\n"
            "Home Assistant 登录你的米家账号后，能合法地拿到画面，再转成通用视频地址。\n\n"
            "它装在哪？\n"
            "不是装在路由器里，是装在一台常开的电脑上：NAS、旧笔记本、树莓派、小主机都行。\n"
            "装好后用浏览器访问 http://那台电脑的IP:8123 就能打开它。\n\n"
            "如果你没有这样一台设备，这套方案就暂时用不了。",
            dlg)
        t.setWordWrap(True)
        t.setStyleSheet("font-size:13px;line-height:1.8;")
        lay.addWidget(t, 1)
        ok = PushButton("明白了", dlg)
        ok.clicked.connect(dlg.accept)
        lay.addWidget(ok, 0, Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    def _no_ha(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("还没有家庭中枢？")
        dlg.resize(560, 300)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(8)
        text = QLabel(
            "实话实说：没有家庭中枢，米家摄像头的画面在本软件里出不来。\n"
            "原因不是我们懒，是米家把画面锁在私有协议里，不装东西拿不到。\n\n"
            "你现在能做的三件事：\n"
            "① 用手机上的米家 App 看监控（官方唯一能看画面的地方）\n"
            "② 换一台支持标准视频流的摄像头（ONVIF / RTSP，插上就能填地址）\n"
            "③ 找一台常开的电脑/NAS，装个 Home Assistant（免费），回来点「一键接入」\n\n"
            "第 ① 条现在就能用，不用任何配置。",
            dlg)
        text.setWordWrap(True)
        text.setStyleSheet("font-size:13px;line-height:1.8;")
        lay.addWidget(text, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = PushButton("知道了", dlg)
        ok.clicked.connect(dlg.accept)
        row.addWidget(ok)
        lay.addLayout(row)
        dlg.exec()

    # ---------- 主流程 ----------
    def _run_all(self):
        if self._cams:
            self._start()
            return
        self.status.setText("正在连接家庭中枢…")
        try:
            self._cams = fetch_cameras(self.url.text(), self.token.text())
        except Exception as e:
            self.status.setText("连接失败：%s" % e)
            return
        if not self._cams:
            self.status.setText("连上了，但没找到摄像头：确认家庭中枢里装了小米插件并登录了米家账号")
            return
        self.combo.clear()
        for _eid, name in self._cams:
            self.combo.addItem(name)          # 只显示中文名，不暴露英文实体
        self.status.setText("找到 %d 个摄像头，正在自动配置第一个…" % len(self._cams))
        self._start()

    def _start(self):
        idx = max(0, self.combo.currentIndex())
        if idx >= len(self._cams):
            return
        eid, name = self._cams[idx]
        try:
            self.status.setText("检查转接组件…（第一次会下载约 20MB）")
            ensure_go2rtc()
            self.status.setText("正在写入配置…")
            stream = write_config(eid)
            self.status.setText("正在启动转接组件…（如弹防火墙，请点允许）")
            start_go2rtc()
            url = "rtsp://127.0.0.1:8554/%s" % stream
            self.status.setText("配置完成：%s —— 回到面板点「预览」就能看了" % name)
            if self.on_done:
                try:
                    self.on_done(url)
                except Exception:
                    pass
        except Exception as e:
            self.status.setText("失败：%s" % e)
