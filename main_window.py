# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 主窗口（PySide6 + qfluentwidgets）

结构：FluentWindow + NavigationInterface（顶部品牌 + 首页/房间/场景 + 底部用户卡与退出登录）
      右侧 FlowLayout 大图标卡片；灯/插座才有 SwitchButton，传感器只显示数值。
同步：QTimer 每 5 秒后台拉取（is_refreshing 防堆积），Signal 回主线程只改 checked/文本，
      绝不重建卡片（除非设备集合变化）；网络全部 try-except + logging。
退出：先停表 → 清 keyring → 关窗 → 立刻重弹扫码页。
"""
import logging
import api as A
import os
import sys
import threading

# pythonw（无控制台）下 stdout/stderr 是 None：qfluentwidgets 一 import 就 print，会直接崩
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = sys.stdout

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")   # PySide6 6.12 缺字体目录会渲染成豆腐块

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel,
                               QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CardWidget, FluentIcon, FluentWindow,
                            FlowLayout, NavigationItemPosition, NavigationPushButton,
                            PushButton, ScrollArea, SubtitleLabel, SwitchButton)

from login import ANTI_RESALE, FINGERPRINT, clear_auth
from mijiaAPI import mijiaAPI, mijiaDevice

log = logging.getLogger("main")

# ---------- 分类/命名/图标（与扫码页同一套口径） ----------
BUCKET_CN = {"light": "灯", "switch": "开关/插座", "ac": "空调", "curtain": "窗帘",
             "camera": "摄像机", "speaker": "音箱", "router": "路由器",
             "sensor": "传感器", "watch": "手表", "scale": "体脂秤", "box": "设备"}
EMOJI = {"light": "💡", "switch": "🔌", "ac": "❄️", "curtain": "🪟", "camera": "📷",
         "speaker": "🔊", "router": "📶", "sensor": "🌡️", "watch": "⌚",
         "scale": "⚖️", "box": "📦"}
TINT = {"light": "#FEF3C7", "switch": "#DBEAFE", "ac": "#E0F2FE", "curtain": "#FCE7F3",
        "camera": "#E5E7EB", "speaker": "#EDE9FE", "router": "#E2E8F0",
        "sensor": "#DCFCE7", "watch": "#FFE4E6", "scale": "#FEF9C3", "box": "#F3F4F6"}


def bucket(d):
    """按 spec_type URN + model 归类（决定图标、配色、控件类型）"""
    s = (d.get("spec_type", "") + " " + d.get("model", "")).lower()
    for kw, b in (("light", "light"), ("lamp", "light"), ("aircondition", "ac"),
                  ("air-condition", "ac"), ("acpartner", "ac"), ("curtain", "curtain"),
                  ("camera", "camera"), ("wifispeaker", "speaker"), ("speaker", "speaker"),
                  ("router", "router"), ("switch", "switch"), ("plug", "switch"),
                  ("outlet", "switch"), ("remote", "switch"), ("button", "switch"),
                  ("smoke", "sensor"), ("sensor", "sensor"),
                  ("watch", "watch"), ("scale", "scale")):
        if kw in s:
            return b
    return "box"


def zh_name(d):
    n = d["name"]
    if any("一" <= ch <= "鿿" for ch in n):
        return n
    return f"{n}（{BUCKET_CN[bucket(d)]}）"


def first_on_key(prop_list):
    """多路开关没有裸 on 时取 siid 最小的 on-N（空调 on-2、吸顶灯 on-2）"""
    keys = [k for k in prop_list if k.replace("_", "-").startswith("on-")]
    if not keys:
        return None

    def siid(k):
        n = k.replace("_", "-").split("-")[1]
        return int(n) if n.isdigit() else 99

    return min(keys, key=siid)


class Bridge(QObject):
    """后台线程 -> 主线程 信号桥（Qt 自动排队，线程安全）"""
    loaded = Signal(object)          # {"devs","keys","vals","rooms","scenes"} 或 None
    set_done = Signal(str, bool)     # did, 目标值
    set_fail = Signal(str, str)      # 设备名, 错误
    scene_done = Signal(str)
    scene_fail = Signal(str, str)
    err = Signal(str)


bridge = Bridge()


def info_bar(win, text, ok=True):
    """非阻断提示；组件异常时退回日志，绝不因提示挂掉主流程"""
    try:
        from qfluentwidgets import InfoBar, InfoBarPosition
        fn = InfoBar.success if ok else InfoBar.error
        fn("嘉米智控", text, duration=1800, position=InfoBarPosition.TOP_RIGHT, parent=win)
    except Exception:
        log.info("%s", text)


# ---------- 设备卡片 ----------
class DeviceCard(CardWidget):
    W, H = 348, 118

    def __init__(self, d, on_toggle, parent=None):
        super().__init__(parent)
        self.did = d["did"]
        self.name = zh_name(d)
        self.kind = bucket(d)
        self.on_toggle = on_toggle
        self.vals = {}                      # tag -> value（供温度/湿度合成显示）
        self.setFixedSize(self.W, self.H)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)

        # 大图标块：占卡片近 1/3 的圆角色块 + 大 Emoji
        tile = QFrame(self)
        tile.setFixedSize(84, 84)
        tile.setStyleSheet(f"background: {TINT.get(self.kind, '#F3F4F6')}; border-radius: 22px;")
        tv = QVBoxLayout(tile)
        tv.setContentsMargins(0, 0, 0, 0)
        emoji = QLabel(EMOJI.get(self.kind, "📦"), tile)
        emoji.setAlignment(Qt.AlignmentFlag.AlignCenter)
        emoji.setStyleSheet("font-size: 40px; background: transparent;")
        tv.addWidget(emoji)
        lay.addWidget(tile, 0, Qt.AlignmentFlag.AlignVCenter)

        mid = QVBoxLayout()
        mid.setSpacing(4)
        self.title = BodyLabel(self.name, self)
        self.title.setStyleSheet("font-weight: 600;")
        self.status = CaptionLabel("在线" if d.get("isOnline") else "离线", self)
        mid.addStretch(1)
        mid.addWidget(self.title)
        mid.addWidget(self.status)
        mid.addStretch(1)
        lay.addLayout(mid, 1)

        self.switch = None
        self.value = None
        if self.kind in ("light", "switch"):           # 只有灯和插座给开关
            self.switch = SwitchButton(self)
            if hasattr(self.switch, "setOnText"):
                self.switch.setOnText("开")
                self.switch.setOffText("关")
            self.switch.checkedChanged.connect(lambda v: self.on_toggle(self, v))
            lay.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)
        elif self.kind == "sensor":                    # 温湿度等只显示大号数值
            self.value = SubtitleLabel("—", self)
            self.value.setStyleSheet("font-size: 22px; font-weight: 700; color: #0EA5E9;")
            lay.addWidget(self.value, 0, Qt.AlignmentFlag.AlignVCenter)

    # 刷新时只改这些（不重建控件）
    def set_online(self, online):
        text = "在线" if online else "离线"
        if self.status.text() != text:
            self.status.setText(text)

    def set_on(self, on):
        if self.switch is None or self.switch.isChecked() == on:
            return
        self.switch.blockSignals(True)                 # 程序回写不触发“用户操作”
        self.switch.setChecked(on)
        self.switch.blockSignals(False)

    def set_temp(self):
        if self.value is None:
            return
        t, h = self.vals.get("temp"), self.vals.get("hum")
        text = f"{t}°C" if t is not None else (f"{h}%" if h is not None else "—")
        if self.value.text() != text:
            self.value.setText(text)


class RoomCard(CardWidget):
    def __init__(self, name, count, parent=None):
        super().__init__(parent)
        self.setFixedSize(240, 84)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 12)
        title = BodyLabel(name, self)
        title.setStyleSheet("font-weight: 600;")
        lay.addWidget(title)
        lay.addWidget(CaptionLabel(f"{count} 台设备", self))


class SceneRow(CardWidget):
    def __init__(self, s, on_run, parent=None):
        super().__init__(parent)
        self.setFixedHeight(76)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 10, 14, 10)
        lay.addWidget(BodyLabel(s.get("name", "场景"), self), 1)
        btn = PushButton("▶ 执行", self)
        btn.setFixedWidth(96)
        btn.clicked.connect(lambda: on_run(s))
        lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)


# ---------- 主窗口 ----------
class MainWindow(FluentWindow):
    def __init__(self, api, on_logout=None):
        super().__init__()
        self.app_meta = {"name": "JiaMi Control", "brand": "嘉米智控",
                         "author": "Lightning", "fingerprint": FINGERPRINT,
                         "notice": ANTI_RESALE}      # __init__ 隐蔽元信息
        log.debug("Fingerprint: %s", FINGERPRINT)
        self.api = api
        self.on_logout = on_logout
        self.cards = {}
        self.PROPS = {}          # did -> {tag: {did,siid,piid}}
        self.DEVS = {}           # did -> mijiaDevice（构造缓存）
        self.is_refreshing = False
        self._sig = ""           # 设备集合指纹
        self._static_done = False

        self.setWindowTitle("嘉米智控")
        _scr = QApplication.primaryScreen() if QApplication.instance() else None
        if _scr is not None:
            _av = _scr.availableGeometry()
            self.resize(min(1100, max(760, _av.width() - 40)),
                        min(750, max(470, _av.height() - 40)))
        else:
            self.resize(1100, 750)

        self._build_pages()
        self._build_nav()

        bridge.loaded.connect(self._on_loaded)
        bridge.set_done.connect(self._on_set_done)
        bridge.set_fail.connect(self._on_set_fail)
        bridge.scene_done.connect(lambda n: info_bar(self, f"✔ 已执行场景：{n}"))
        bridge.scene_fail.connect(lambda n, e: info_bar(self, f"场景失败：{n}｜{e}", False))
        bridge.err.connect(lambda e: info_bar(self, f"刷新失败：{e}", False))

        self.timer = QTimer(self)
        self.timer.setInterval(5000)          # 每 5 秒同步一次
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(300, self.refresh)  # 首帧立刻加载

    # ---------- 页面 ----------
    def _scroll_page(self, layout_holder):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        layout_holder(body)
        sa = ScrollArea(page)
        sa.setWidget(body)
        sa.setWidgetResizable(True)
        sa.enableTransparentBackground()
        lay.addWidget(sa)
        return page

    def _build_pages(self):
        def home_layout(body):
            box = QVBoxLayout(body)
            box.setContentsMargins(0, 0, 0, 0)
            self.flow = FlowLayout(needAni=False)
            self.flow.setSpacing(14)
            self.flow.setContentsMargins(22, 18, 22, 8)
            box.addLayout(self.flow, 1)
            tiny = CaptionLabel(ANTI_RESALE, body)      # 极小的防倒卖暗号（几乎不可见）
            tiny.setStyleSheet("color: #D1D5DB; font-size: 9px;")
            box.addWidget(tiny, 0, Qt.AlignmentFlag.AlignRight)

        def room_layout(body):
            self.room_flow = FlowLayout(body, needAni=False)
            self.room_flow.setSpacing(14)
            self.room_flow.setContentsMargins(22, 18, 22, 22)

        def scene_layout(body):
            self.scene_box = QVBoxLayout(body)
            self.scene_box.setContentsMargins(22, 18, 22, 22)
            self.scene_box.setSpacing(10)
            self.scene_empty = CaptionLabel("加载中…", body)
            self.scene_box.addWidget(self.scene_empty)
            self.scene_box.addStretch(1)

        self.home_page = self._scroll_page(home_layout)
        self.room_page = self._scroll_page(room_layout)
        self.scene_page = self._scroll_page(scene_layout)
        # FluentWindow 要求每个子界面有非空 objectName（否则 addSubInterface 抛 ValueError）
        for page, name in ((self.home_page, "homePage"),
                           (self.room_page, "roomPage"),
                           (self.scene_page, "scenePage")):
            page.setObjectName(name)

    def _build_nav(self):
        nav = self.navigationInterface
        nav.setExpandWidth(220)
        nav.addItemHeader("嘉米智控")                     # 顶部品牌小标题
        self.addSubInterface(self.home_page, FluentIcon.HOME, "设备首页")
        self.addSubInterface(self.room_page, FluentIcon.FOLDER, "房间分类")
        self.addSubInterface(self.scene_page, FluentIcon.PLAY, "手动场景")
        try:                                              # 醒目退出登录（底部固定）
            btn = NavigationPushButton(FluentIcon.POWER_BUTTON, "退出登录", False)
            nav.addWidget("logout", btn, onClick=self.logout,
                          position=NavigationItemPosition.BOTTOM)
        except Exception:
            log.exception("退出登录按钮添加失败")
        try:
            nav.addUserCard("user", FluentIcon.PEOPLE, "本地账号", "嘉米智控",
                            position=NavigationItemPosition.BOTTOM)
        except Exception:
            log.exception("用户卡片添加失败")
        try:
            nav.expand(useAni=False)          # 默认展开，显示“首页/房间/场景”文字
        except TypeError:
            nav.expand()

    # ---------- 数据同步 ----------
    def refresh(self):
        if self.is_refreshing:            # 防请求堆积（上一轮没回来就跳过）
            return
        self.is_refreshing = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self):
        try:
            devs = self.api.get_devices_list()
            keys, batch = [], []
            for d in devs:
                if bucket(d) not in ("light", "switch", "sensor"):
                    continue
                m = self.PROPS.get(d["did"])
                if m is None:
                    m = self._build_props(d)
                    if not m:
                        continue
                    self.PROPS[d["did"]] = m
                for tag, param in m.items():
                    keys.append((d["did"], tag))
                    batch.append(param)
            vals = self.api.get_devices_prop(batch) if batch else []
            payload = {"devs": devs, "keys": keys, "vals": vals}
            if not self._static_done:
                payload["rooms"] = self.api.get_homes_list()
                payload["scenes"] = self.api.get_scenes_list()
            bridge.loaded.emit(payload)
        except Exception as e:
            log.exception("刷新失败")
            bridge.err.emit(str(e))
            bridge.loaded.emit(None)

    def _build_props(self, d):
        """首次为一个设备取 siid/piid（构造 mijiaDevice，规格有磁盘缓存）"""
        try:
            dev = mijiaDevice(self.api, did=d["did"])
            self.DEVS[d["did"]] = dev
        except Exception:
            log.exception("设备规格获取失败: %s", d.get("name"))
            return None
        pl = dev.prop_list
        m = {}

        def put(tag, key):
            if key in pl and "siid" in pl[key].method and "piid" in pl[key].method:
                m[tag] = {"did": dev.did,
                          "siid": pl[key].method["siid"],
                          "piid": pl[key].method["piid"]}

        put("on", "on")
        if "on" not in m:
            k = first_on_key(pl)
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
        devs = payload["devs"]
        sig = "|".join(d["did"] for d in devs)
        if sig != self._sig:                       # 设备集合变化才重建（首轮）
            self._rebuild(devs)
            self._sig = sig
        else:
            for d in devs:                         # 只更新状态文本
                card = self.cards.get(d["did"])
                if card:
                    card.set_online(A.is_online(d))
        for (did, tag), item in zip(payload.get("keys", []), payload.get("vals", []) or []):
            card = self.cards.get(did)
            if not card or not isinstance(item, dict) or item.get("code", 0) != 0:
                continue
            v = item.get("value")
            if tag == "on":
                card.set_on(bool(v))
            else:
                card.vals[tag] = v
        for card in self.cards.values():
            card.set_temp()
        if "rooms" in payload:
            self._build_rooms(payload["rooms"])
        if "scenes" in payload:
            self._build_scenes(payload["scenes"])
            self._static_done = True

    def _rebuild(self, devs):
        while self.flow.count():
            w = self.flow.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.cards.clear()
        for d in devs:
            card = DeviceCard(d, self._toggle)
            self.flow.addWidget(card)
            self.cards[d["did"]] = card

    def _build_rooms(self, homes):
        while self.room_flow.count():
            w = self.room_flow.takeAt(0).widget()
            if w:
                w.deleteLater()
        for h in homes or []:
            for r in (h.get("roomlist") or []):
                if isinstance(r, dict):
                    self.room_flow.addWidget(
                        RoomCard(r.get("name", "房间"), len(r.get("dids") or [])))

    def _build_scenes(self, scenes):
        if getattr(self, "_scenes_built", False):
            return
        self.scene_empty.setText("（暂无手动场景）")
        while self.scene_box.count() > 1:          # 保留空提示与 stretch
            item = self.scene_box.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        for s in scenes or []:
            self.scene_box.insertWidget(self.scene_box.count() - 1,
                                        SceneRow(s, self._run_scene))
        if not scenes:
            self.scene_empty.setText("（暂无手动场景）")
        self._scenes_built = True

    # ---------- 操作 ----------
    def _toggle(self, card, value):
        m = self.PROPS.get(card.did) or {}
        if "on" not in m:
            card.set_on(not value)
            info_bar(self, f"{card.name} 没有可控制的开关", False)
            return
        threading.Thread(target=self._do_set, args=(card, value), daemon=True).start()

    def _do_set(self, card, value):
        try:
            dev = self.DEVS.get(card.did) or mijiaDevice(self.api, did=card.did)
            self.DEVS[card.did] = dev
            if "on" in dev.prop_list:
                dev.set("on", value)
            else:
                key = first_on_key(dev.prop_list)
                if not key:
                    raise ValueError("该设备没有开关属性")
                dev.set(key, value)
            bridge.set_done.emit(card.did, value)
        except Exception as e:
            log.exception("控制失败: %s", card.name)
            bridge.set_fail.emit(card.name, str(e))

    def _on_set_done(self, did, value):
        card = self.cards.get(did)
        if card:
            card.set_on(value)
            info_bar(self, f"{'✔ 已开' if value else '✔ 已关'}：{card.name}")

    def _on_set_fail(self, name, msg):
        info_bar(self, f"{name} 控制失败：{msg}", False)
        self.refresh()                              # 失败立即回读真实状态

    def _run_scene(self, s):
        threading.Thread(target=self._do_scene, args=(s,), daemon=True).start()

    def _do_scene(self, s):
        try:
            self.api.run_scene(s.get("scene_id"), s.get("home_id"))
            bridge.scene_done.emit(s.get("name", "场景"))
        except Exception as e:
            log.exception("场景执行失败")
            bridge.scene_fail.emit(s.get("name", "场景"), str(e))

    # ---------- 退出登录（先停表再关窗，绝不带线程跑飞） ----------
    def logout(self):
        self.timer.stop()                           # 先停表
        bridge.loaded.disconnect()
        bridge.set_done.disconnect()
        bridge.set_fail.disconnect()
        clear_auth()                                # 清 keyring 中的 Token
        self.close()
        if self.on_logout:
            self.on_logout()                        # 立刻重弹扫码页

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)


if __name__ == "__main__":
    import sys
    from PySide6.QtWidgets import QApplication
    from login import LoginWindow

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    app = QApplication(sys.argv)
    api = mijiaAPI()
    state = {}

    def show_main():
        win = MainWindow(api, on_logout=show_login)
        state["main"] = win
        win.show()

    def show_login():
        win = LoginWindow(api=api)
        state["login"] = win
        win.done.connect(lambda: (win.hide(), show_main()))
        win.show()

    show_login()
    sys.exit(app.exec())
