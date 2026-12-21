# -*- coding: utf-8 -*-
"""离屏 UI 夹具：不连真实设备，验证跨品牌面板的显示/范围边界。"""
import io
import os
import sys
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)

import control_body as C
from device_card import DeviceCard, GroupCard


class Prop:
    def __init__(self, rng=None, values=None, desc=""):
        self.range = rng
        self.value_list = list(values or [])
        self.desc = desc
        self.method = {"siid": 2, "piid": 1}


class Dev:
    def __init__(self, props):
        self.prop_list = props
        self.model = "fixture.model"
        self.name = "夹具"
        self.spec_type = ""


class Ctrl:
    def __init__(self, props):
        self.d = Dev(props)

    def dev(self, did):
        return self.d

    def resolve_prop(self, did, prop):
        aliases = {
            "brightness": "brightness-level",
            "color-temperature": "color_temperature",
            "target-temperature": "target_temperature",
            "target-position": "position",
        }
        return aliases.get(prop, prop)

    def read_batch(self, *args):
        return {}

    def on_key(self, did):
        keys = getattr(self.d, "prop_list", {}) or {}
        if "on" in keys:
            return "on"
        return next((k for k in keys if str(k).startswith("on-")), "on")


def check(cond, name):
    if not cond:
        raise AssertionError(name)
    print("PASS", name)


def main():
    # 1. 设备卡：字符串 false 不能显示成开
    card = DeviceCard({"did": "d1", "model": "fixture.light", "name": "灯",
                       "isOnline": True}, {"on": True})
    card.set_values({"on": "false"})
    check(card._on is False, "device card false")

    # 1b. 功率 0W 不能被 electric-power 的旧值覆盖
    zero_card = DeviceCard({"did": "z1", "model": "cuco.plug.v3",
                            "name": "插座", "isOnline": True}, {"on": True})
    zero_card.vals = {"watt": 0, "electric-power": 100,
                      "energy": 0, "power-consumption": 5}
    check(zero_card._power_text().startswith("0W"),
          "zero power keeps zero")

    # 1c. 未知且无可读数据的设备，卡片必须标“只读”
    unk_card = DeviceCard({"did": "u1", "model": "vendor.unknown.x",
                           "name": "未知设备", "isOnline": True}, {})
    from qfluentwidgets import CaptionLabel as _Cap
    _tags = [w.text() for w in unk_card.findChildren(_Cap)]
    check(any("只读" in t for t in _tags), "unknown card marked readonly")

    # 2. 联动组：主设备离线、成员 false -> 总开关禁用
    group = GroupCard(
        {"did": "g1", "model": "fixture.switch", "name": "组", "isOnline": True},
        [{"did": "m1", "name": "成员", "isOnline": "false"}],
        values={"on": False})
    group.set_state(False)
    check(group.power.isEnabled() is False, "group member false disables power")

    # 3. 灯：真实亮度范围 + 越界显示钳制
    light = C.LightBody(
        None,
        type("Card", (), {
            "did": "l1", "name": "灯",
            "caps": type("Cap", (), {
                "brightness": "brightness",
                "color_temp": "color-temperature",
                "electric_power": None,
                "bucket": "light",
            })()})(),
        Ctrl({"on": Prop([0, 1]), "brightness-level": Prop([1, 100, 1]),
              "color_temperature": Prop([2000, 8000, 1])}),
        {}, threading.Lock(), None)
    check(light.br_lbl.text() == "—" and light.ct_lbl.text() == "—",
          "light no fake labels before state")
    light.apply_state({"on": True, "brightness": 0, "color_temp": 100})
    check(light.br.value() == 1 and light.br_lbl.text() == "1%",
          "light brightness clamped")
    check(light.ct.value() == 2000 and light.ct_lbl.text() == "2000K",
          "light ct clamped")

    # 4. 窗帘：真实范围 10~90，越界显示和 goto 都钳制
    curtain = C.CurtainBody(
        None,
        type("Card", (), {
            "did": "c1", "name": "窗帘",
            "caps": type("Cap", (), {
                "target_position": "position", "has_power": True,
                "bucket": "curtain",
            })()})(),
        Ctrl({"on": Prop([0, 1]), "position": Prop([10, 90, 1])}),
        {}, threading.Lock(), None)
    curtain.apply_state({"position": 200})
    check(curtain.slider.value() == 90 and curtain.pos_lbl.text() == "90%",
          "curtain display clamped")
    sent = []
    curtain._confirm_move = lambda: True
    curtain.push = lambda k, v: sent.append((k, v))
    curtain._goto(1000)
    check(sent == [("position", 90)], "curtain goto clamped")

    # 5. 空调：温度和风速越界不误显示
    ac = C.AcBody(
        None,
        type("Card", (), {
            "did": "a1", "name": "空调",
            "caps": type("Cap", (), {
                "has_power": True, "target_temp": "target-temperature",
                "fan": "fan-level", "bucket": "ac",
            })()})(),
        Ctrl({"on": Prop([0, 1]),
              "target_temperature": Prop([16, 30, 1]),
              "fan-level": Prop([0, 3, 1]),
              "mode": Prop([0, 3, 1])}),
        {}, threading.Lock(), None)
    check(ac.fan_lbl.text() == "—", "ac no fake fan label before state")
    ac.apply_state({"on": True, "temp": 100, "fan": 99})
    check(ac.temp_lbl.text() == "30", "ac temp clamped")
    check(ac.fan.value() == 0, "ac unknown fan keeps slider")

    # 6. 只有目标温度、没有 on 的常电设备：隐藏假电源，但保留温控
    no_on = C.AcBody(
        None,
        type("Card", (), {
            "did": "a2", "name": "常电空调",
            "caps": type("Cap", (), {
                "has_power": False, "target_temp": "target-temperature",
                "fan": "fan-level", "bucket": "ac",
            })()})(),
        Ctrl({"target_temperature": Prop([16, 30, 1]),
              "fan-level": Prop([0, 3, 1])}),
        {}, threading.Lock(), None)
    check(no_on.power.isHidden(), "ac without on hides power")
    check(no_on._has_target_temp is True, "ac without on keeps temp")
    check(no_on.temp_lbl.text() == "—", "ac without state no fake temp")
    no_on.apply_state({"temp": 24})
    check(no_on.temp_lbl.text() == "24", "ac without on shows real temp")

    # 7. 空调 operation_mode 下划线写法也要生成模式按钮
    mode_ac = C.AcBody(
        None,
        type("Card", (), {
            "did": "a3", "name": "模式空调",
            "caps": type("Cap", (), {
                "has_power": True, "target_temp": "target-temperature",
                "fan": "fan-level", "bucket": "ac",
            })()})(),
        Ctrl({"on": Prop([0, 1]),
              "target_temperature": Prop([16, 30, 1]),
              "fan-level": Prop([0, 3, 1]),
              "operation_mode": Prop([0, 3, 1], [
                  {"value": 1, "description": "cool"},
                  {"value": 2, "description": "heat"},
              ])}),
        {}, threading.Lock(), None)
    check("cool" in mode_ac.mode_btns and "heat" in mode_ac.mode_btns,
          "operation mode buttons")

    # 7b. 0.5°C 步长的空调按半度加减
    half = C.AcBody(
        None,
        type("Card", (), {
            "did": "a4", "name": "半度空调",
            "caps": type("Cap", (), {
                "has_power": True, "target_temp": "target-temperature",
                "fan": None, "bucket": "ac",
            })()})(),
        Ctrl({"on": Prop([0, 1]),
              "target_temperature": Prop(rng=(16, 30, 0.5))}),
        {}, threading.Lock(), None)
    half.apply_state({"temp": 24})
    half._step(1)
    check(half.temp_lbl.text() == "24.5", "ac half degree step")
    half._step(-1)
    check(half.temp_lbl.text() == "24", "ac half degree step back")

    # 7c. 目标温度 0 不能被 or 24 吞掉
    zero = C.AcBody(
        None,
        type("Card", (), {
            "did": "a5", "name": "零度设备",
            "caps": type("Cap", (), {
                "has_power": True, "target_temp": "target-temperature",
                "fan": None, "bucket": "switch",
            })()})(),
        Ctrl({"on": Prop([0, 1]),
              "target_temperature": Prop(rng=(0, 100, 1))}),
        {}, threading.Lock(), None)
    zero.apply_state({"temp": 0})
    zero._step(1)
    check(zero.temp_lbl.text() == "1", "zero temperature steps to one")

    # 8. 只有亮度、没有 on 的常亮灯：隐藏假电源，但保留亮度
    no_on_light = C.LightBody(
        None,
        type("Card", (), {
            "did": "l2", "name": "常亮灯",
            "caps": type("Cap", (), {
                "brightness": "brightness", "color_temp": None,
                "electric_power": None, "bucket": "light",
            })()})(),
        Ctrl({"brightness-level": Prop([1, 100, 1])}),
        {}, threading.Lock(), None)
    check(no_on_light.power.isHidden(), "light without on hides power")
    check(no_on_light.br is not None, "light without on keeps brightness")

    # 9. 普通设备：未知风速档位不误选第 0 档
    simple = C.SimpleBody(
        None,
        type("Card", (), {
            "did": "s1", "name": "插座",
            "caps": type("Cap", (), {
                "has_power": True, "fan": "fan-level",
                "target_position": None, "power_keys": ["on"],
            })()})(),
        Ctrl({"on": Prop([0, 1]), "fan-level": Prop(
            [0, 3, 1], [{"value": 0, "description": "auto"},
                        {"value": 1, "description": "low"},
                        {"value": 2, "description": "high"}])}),
        {}, threading.Lock(), None)
    simple.apply_state({"on": True, "fan": 99})
    check(simple.fan.value() == 0, "simple unknown fan keeps slider")

    # 10. 总览刷新不能把观测事件日志覆盖掉
    from dashboard_page import DashboardPage
    dash = DashboardPage()
    dash._obs_events_provider = lambda: [
        {"ts": 1, "kind": "device", "title": "灯 开", "ok": True}]
    for _ in range(2):
        dash.set_data(devices=1, online=1, sensors=[], top=[],
                      controllable=[])
    check(len(dash._obs_snapshot.get("events") or []) == 1,
          "events survive dashboard refresh")

    # 10a. 没有设备时观测必须显示空状态，而不是装饰节点场
    from observation import ObservationOverlay as _OE
    _oe = _OE(); _oe.resize(960, 600)
    _oe.set_data({"devices": 0, "online": 0, "nodes": []})
    _oe.show(); app.processEvents(); _oe.grab()
    check(bool(getattr(_oe, "_empty_hint", False)),
          "empty observation shows empty hint")
    check(_oe._stats_line([], "W") == "AVG --   PEAK --"
          and "0.0W" not in _oe._stats_line([], "W"),
          "empty observation does not fake 0W stats")
    _oe.set_data({"devices": 0, "online": 0, "nodes": []})
    check(not _oe._online_hist, "zero devices clears online history")
    _oe.hide()

    # 10b. 观测台账必须包含只读/离线设备，不能只列可控设备
    dash.set_data(devices=4, online=2, sensors=[], top=[], controllable=[
        {"did": "l1", "name": "灯", "control": "power", "online": True, "on": True},
        {"did": "p1", "name": "插座", "control": "power", "online": True, "on": False},
    ], all_devices=[
        {"did": "l1", "name": "灯", "online": True, "on": True, "kind": "灯"},
        {"did": "p1", "name": "插座", "online": True, "on": False, "kind": "插座"},
        {"did": "s1", "name": "温湿度计", "online": True, "kind": "传感器"},
        {"did": "o1", "name": "离线灯", "online": False, "kind": "灯"},
    ])
    _obs_nodes = dash._obs_snapshot.get("nodes") or []
    check(len(_obs_nodes) == 4
          and {n["name"] for n in _obs_nodes} == {"灯", "插座", "温湿度计", "离线灯"},
          "observation keeps read-only and offline nodes")
    dash.set_data(devices=1, online=1, sensors=[], top=[], controllable=[],
                  all_devices=[{"did": "s", "name": "字符串关闭",
                                "online": True, "on": "false"}])
    check(dash._obs_snapshot["nodes"][0]["on"] is False,
          "observation string false stays off")
    dash.set_data(devices=1, online=0, sensors=[], top=[], controllable=[],
                  all_devices=[{"did": "s2", "name": "字符串离线",
                                "online": "false"}])
    check(dash._obs_snapshot["nodes"][0]["online"] is False,
          "observation string false stays offline")
    dash.resize(1200, 800); dash._layout_cards()
    check(dash.wall.height() <= 190, "wall height follows device count")

    # 54. 设备墙放不下时必须有“还有 N 台”提示，不能静默截断
    from dashboard_page import DeviceWallCard
    _wall = DeviceWallCard(); _wall.resize(760, 190)
    _wall.set_devices([{"did": "d%d" % i, "name": "设备%d" % i,
                        "online": True, "on": False, "control": "power"}
                       for i in range(40)])
    _wall.grab()
    check(_wall._shown < 40 and _wall._more_rect is not None,
          "device wall shows hidden count")

    from PySide6.QtGui import QMouseEvent as _QMEW
    from PySide6.QtCore import QPointF as _QPFW, QEvent as _QEVW, Qt as _QTW
    _wall2 = DeviceWallCard(); _wall2.resize(520, 200)
    _wall2.set_devices([
        {"did": "off", "name": "离线灯", "online": False, "on": True,
         "control": "power"},
        {"did": "unknown", "name": "未知设备", "online": True, "on": False},
    ])
    _wall2.grab()
    _tog, _opened = [], []
    _wall2.deviceToggled.connect(lambda *a: _tog.append(a))
    _wall2.openRequested.connect(lambda *a: _opened.append(a))
    for _rect, _idx in list(_wall2._tiles)[:2]:
        _ev = _QMEW(_QEVW.Type.MouseButtonPress, _rect.center(),
                    _QPFW(10, 10), _QTW.MouseButton.LeftButton,
                    _QTW.MouseButton.LeftButton,
                    _QTW.KeyboardModifier.NoModifier)
        _wall2.mousePressEvent(_ev)
    check(not _tog and len(_opened) == 2,
          "offline and unknown wall devices never send control")

    _wall3 = DeviceWallCard(); _wall3.resize(520, 200)
    _wall3.set_devices([{"did": "cloud", "name": "云端灯",
                         "isOnline": True, "on": False, "control": "power"}])
    _wall3.grab()
    _tog3 = []
    _wall3.deviceToggled.connect(lambda *a: _tog3.append(a))
    _rect3, _idx3 = _wall3._tiles[0]
    _ev3 = _QMEW(_QEVW.Type.MouseButtonPress, _rect3.center(),
                 _QPFW(10, 10), _QTW.MouseButton.LeftButton,
                 _QTW.MouseButton.LeftButton, _QTW.KeyboardModifier.NoModifier)
    _wall3.mousePressEvent(_ev3)
    check(len(_tog3) == 1, "wall accepts isOnline devices")

    _wall4 = DeviceWallCard(); _wall4.resize(520, 200)
    _wall4.set_devices([{"did": "both", "name": "冲突字段",
                         "isOnline": True, "online": False,
                         "on": False, "control": "power"}])
    _wall4.grab()
    _tog4 = []
    _wall4.deviceToggled.connect(lambda *a: _tog4.append(a))
    _rr, _ii = _wall4._tiles[0]
    _ee = _QMEW(_QEVW.Type.MouseButtonPress, _rr.center(),
                _QPFW(10, 10), _QTW.MouseButton.LeftButton,
                _QTW.MouseButton.LeftButton, _QTW.KeyboardModifier.NoModifier)
    _wall4.mousePressEvent(_ee)
    check(len(_tog4) == 1, "isOnline wins over conflicting online")

    # 11. 观测模式在全状态组合下绘制不崩（选中/悬停/三种模式）
    from observation import ObservationOverlay
    obs = ObservationOverlay()
    obs.resize(1536, 864)
    obs.set_data({"devices": 3, "online": 2, "temp": 17.8, "hum": 72,
                  "watt": 8, "scenes": 1, "rooms": 2,
                  "scene_names": ["离家"], "groups": 1, "sensors": 2,
                  "nodes": [{"name": "灯", "online": True, "temp": 23}],
                  "has_power": True, "has_temp": True, "has_hum": True})
    obs.show()
    app.processEvents()
    obs._intro = 1.0
    for mode in (0, 1, 2):
        obs._mode = mode
        obs._selected = 0
        obs._hover = 0
        obs._ui_key = None
        obs.repaint()
        app.processEvents()
    check(len(obs._device_rows) > 0, "observation renders all modes")
    obs.set_data({"devices": 1, "online": 1, "temp": None, "hum": 72,
                  "nodes": [{"name": "湿度计", "online": True}],
                  "has_temp": False, "has_hum": True})
    check(bool(obs._hum_hist) and not obs._temp_hist,
          "humidity-only keeps its own history")
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import Qt, QEvent
    obs.set_data({"devices": 1, "online": 1, "scenes": 1, "rooms": 1,
                  "scene_names": ["离家"], "groups": 0,
                  "nodes": [{"name": "灯", "online": True}],
                  "has_power": False, "has_temp": False})
    obs._mode = 0          # 场景点击只在空间模式有命中区
    obs._ui_key = None
    obs.repaint()
    app.processEvents()
    rect = obs._scene_hits[0][0]
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, rect.center(),
                     rect.center(), Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier)
    obs.mousePressEvent(ev)
    check(obs._selected_scene == 0 and "离家" in obs._note,
          "observation scene click selects")
    # 顶栏模式标签可点
    tab = obs._tab_rects()[2][1]
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, tab.center(),
                     tab.center(), Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier)
    obs.mousePressEvent(ev)
    check(obs._mode == 2, "observation tab click switches mode")
    # 底部功率面板可点（先回空间模式，模式 2 没有这个面板）
    obs._mode = 0
    obs.set_data({"devices": 1, "online": 1, "watt": 8,
                  "nodes": [{"name": "灯", "online": True}],
                  "has_power": True, "has_temp": False})
    obs._ui_key = None
    obs.repaint()
    app.processEvents()
    power = next(r for r, mode in obs._panel_mode_hits if mode == 1)
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, power.center(),
                     power.center(), Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier)
    obs.mousePressEvent(ev)
    check(obs._mode == 1, "observation power panel switches mode")
    obs.hide()

    # 12. 普通字符串里不能残留 QSS 的 }}（只有 f-string 才需要转义）
    import glob
    bad = []
    for _path in glob.glob("*.py"):
        for _no, _line in enumerate(
                io.open(_path, encoding="utf-8", errors="ignore"), 1):
            _st = _line.strip()
            if (";}}" in _st and _st.startswith(("\"", "'"))
                    and not _st.startswith(("f\"", "f'"))):
                bad.append("%s:%d" % (_path, _no))
    check(not bad, "no stray qss closing brace")

    # 13. 首帧历史必须是平的，不能伪造正弦波
    flat = ObservationOverlay()
    flat.resize(1280, 720)
    flat.set_data({"devices": 1, "online": 1, "temp": 17.8, "hum": 72,
                   "watt": 8, "nodes": [{"name": "灯", "online": True}],
                   "has_power": True, "has_temp": True, "has_hum": True})
    check(set(flat._power_hist) == {8.0} and set(flat._temp_hist) == {17.8},
          "observation first history is flat")
    flat.hide()

    # 14. 首次加载先显示“正在同步”，失败才显示“加载失败/重试”
    from dashboard_page import DashboardPage
    boot = DashboardPage()
    boot.resize(900, 600)
    boot._layout_cards()
    check(boot._empty._title.text() == "正在同步设备…",
          "dashboard shows loading first")
    boot.set_error("网络连接失败")
    check(boot._empty._title.text() == "加载失败"
          and not boot._empty._btn.isHidden(),
          "dashboard shows error with retry")
    boot.set_data(devices=1, online=1, sensors=[], top=[],
                  controllable=[])
    boot._layout_cards()
    check(boot._empty.isHidden(), "dashboard clears empty after data")

    # 15. 退出观测走淡出动画，结束后才隐藏并通知
    from PySide6.QtTest import QTest
    outro = ObservationOverlay()
    outro.resize(960, 600)
    outro.set_data({"devices": 1, "online": 1, "nodes": []})
    outro.show()
    app.processEvents()
    done = []
    closing = []
    outro.closed.connect(lambda: done.append(1))
    outro.closing.connect(lambda: closing.append(1))
    outro._close()
    check(len(closing) == 1 and outro.isVisible(),
          "observation closing before fade")
    QTest.qWait(280)
    check(not outro.isVisible() and len(done) == 1,
          "observation close fades then hides")

    # 16. 个性化在小屏可缩到 600 高，底部按钮仍在
    from personalize_dialog import PersonalizeDialog
    pd = PersonalizeDialog({})
    pd.resize(820, 600)
    check(pd.minimumSizeHint().height() < 600,
          "personalize fits small screen")
    pd.hide()

    # 17. Shift+Q 漏进来的 q 会被清掉，正常文字不动
    from command_window import CommandWindow
    cw = CommandWindow([], None, auto_voice=False)
    cw._shown_at = time.monotonic()
    cw.edit.setText("q")
    cw._strip_hotkey_letter()
    check(cw.edit.text() == "", "hotkey leaked q cleared")
    cw.edit.setText("打开大灯")
    cw._strip_hotkey_letter()
    check(cw.edit.text() == "打开大灯", "hotkey does not eat text")
    cw._on_voice_partial("打开")
    check(cw.edit.text() == "打开", "voice partial shows immediately")
    cw.hide()

    # 18. 演示模式的每个按钮都能画，不崩
    from demo_dialog import DemoDialog
    dd = DemoDialog()
    dd.resize(920, 680)
    dd.show()
    app.processEvents()
    for _key, _lab in dd.MODES:
        dd._set_mode(_key)
        app.processEvents()
        dd.canvas.grab()
    check(len(dd.MODES) >= 13, "demo covers new features")
    dd.hide()

    # 19. 淡出开始就把主窗放回观测后面，避免露出桌面
    from PySide6.QtWidgets import QWidget as _QW
    from dashboard_page import DashboardPage as _DP
    dp = _DP()
    fake_main = _QW()
    fake_main.show()
    fake_main.hide()
    dp._obs_main = fake_main
    dp._show_obs_main()
    check(fake_main.isVisible(), "main shown behind observation fade")
    fake_main.hide()

    # 20. 正在听时口令台不会因空闲倒计时自动关闭
    cw2 = CommandWindow([], None, auto_voice=False)
    cw2.show()
    app.processEvents()
    cw2._voice_busy = True
    cw2._idle_left = 1
    cw2._idle_tick()
    check(cw2.isVisible() and cw2._idle_left == 30,
          "command stays open while listening")
    cw2._voice_busy = False
    cw2.hide()

    # 21. 挂件翻页时宽度不再从 5 格缩成 3 格
    from desktop_widget import DesktopWidget
    items = [{"kind": "device", "key": str(i), "name": "设备%d" % i,
              "on": False, "sub": "在线", "badge": "设", "control": "power",
              "props": {}} for i in range(8)]
    gw = DesktopWidget(items)
    w0 = gw.width()
    gw._page = 1
    gw._resize_to_items()
    check(gw.width() == w0, "widget page keeps width")

    # 22. 窗帘在挂件里直接给位置滑杆，不发“打开主窗”
    curtain_it = {"kind": "device", "key": "c1", "name": "窗帘",
                  "on": False, "sub": "57%", "badge": "窗",
                  "control": "position", "props": {"position": 57}}
    got_pos = []
    gw.itemPosition.connect(lambda k, key, v: got_pos.append((k, key, v)))
    gw._show_details(curtain_it)
    app.processEvents()
    check(gw._details._pos_box.isVisible(), "widget curtain slider visible")
    check(gw._details._pos_slider.value() == 57, "widget curtain value")
    gw._details.positionSet.emit(73)
    check(got_pos and got_pos[-1] == ("device", "c1", 73),
          "widget curtain emits position")
    gw._details.hide()
    gw.hide()

    # 23. 个性化可关闭“点击外部关闭口令台”，默认开启
    pd2 = PersonalizeDialog({})
    check(pd2.options().get("cmd_click_close") is True,
          "cmd click-close default on")
    pd2.cmd_click_close.setChecked(False)
    check(pd2.options().get("cmd_click_close") is False,
          "cmd click-close can turn off")
    pd2.hide()

    # 24. 开启时窗口失焦会淡出关闭
    from PySide6.QtCore import QEvent
    cw3 = CommandWindow([], None, auto_voice=False)
    cw3.show(); app.processEvents()
    cw3._click_close = True
    cw3._activated = True
    from PySide6.QtGui import QMouseEvent as _QME
    from PySide6.QtCore import QEvent, QPointF as _QPF
    _out = _QME(QEvent.Type.MouseButtonPress, _QPF(-50, -50),
                _QPF(-50, -50), Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    cw3.eventFilter(cw3, _out)
    QTest.qWait(260)
    check(not cw3.isVisible(), "cmd fades on outside click")

    # 25. 挂件二级菜单：灯/空调不再跳主窗，直接给开关/亮度/温度
    from desktop_widget import WidgetDetails
    wd = WidgetDetails()
    wd.set_item({"kind": "device", "key": "a1", "name": "客厅空调",
                 "on": True, "sub": "24°C", "badge": "空",
                 "control": "power",
                 "props": {"on": True, "brightness": 40, "temp": 24.5,
                           "online": True}}, None)
    app.processEvents()
    check(wd._ctl_box.isVisible() and wd._power_btn.text() == "关闭设备",
          "widget power panel visible")
    check(wd._bright_row.isVisible() and wd._bright.value() == 40,
          "widget brightness control")
    check(wd._temp_row.isVisible(), "widget temperature control")
    cmds = []
    wd.powerSet.connect(lambda v: cmds.append(("on", v)))
    wd.brightnessSet.connect(lambda v: cmds.append(("brightness", v)))
    wd.tempSet.connect(lambda v: cmds.append(("temp", v)))
    wd._power_btn.click(); wd._power_btn.click()
    wd.brightnessSet.emit(66)
    wd._step_temp(0.5); wd._step_temp(0.5)
    check(("on", False) in cmds and ("on", True) in cmds
          and ("brightness", 66) in cmds
          and ("temp", 25.0) in cmds and ("temp", 25.5) in cmds,
          "widget controls emit and update state")
    wd.hide()

    # 26. 实时语音 2.5 秒没就绪会回退，不会整段没声音
    from voice_input import VoiceListener
    vl = VoiceListener()
    calls = []
    vl._start_default = lambda p: calls.append(list(p or []))
    vl._stage = "live"
    vl._ready_sent = False
    vl._live_timeout()
    check(calls == [[]], "live voice falls back")

    # 27. 挂件二级菜单按能力显示，不能把灯的传感器温度当空调温度
    ac_item = {"kind": "device", "key": "ac1", "name": "空调", "on": True,
               "control": "power", "sub": "24°C",
               "caps": {"brightness": False, "target_temp": True},
               "props": {"brightness": 40, "temp": 24.0}}
    wd2 = WidgetDetails(); wd2.set_item(ac_item, None); app.processEvents()
    check(wd2._bright_row.isHidden() and not wd2._temp_row.isHidden(),
          "widget ac hides brightness shows temp")
    wd2.hide()
    light_item = {"kind": "device", "key": "l1", "name": "灯", "on": True,
                  "control": "power", "sub": "在线",
                  "caps": {"brightness": True, "target_temp": False},
                  "props": {"brightness": 60, "temperature": 26.0}}
    wd3 = WidgetDetails(); wd3.set_item(light_item, None); app.processEvents()
    check(not wd3._bright_row.isHidden() and wd3._temp_row.isHidden(),
          "widget light hides temp shows brightness")
    wd3.hide()

    # 28. 挂件默认小球；展开被右边缘推走后，收起回原位置
    items2 = [{"kind": "device", "key": str(i), "name": "设备%d" % i,
               "on": False, "sub": "在线", "badge": "设",
               "control": "power", "props": {}} for i in range(5)]
    wc = DesktopWidget(items2)
    check(wc._collapsed and wc.width() == wc.ORB,
          "widget starts collapsed as ball")
    wc.show(); app.processEvents()
    wc.move(120, 180)
    wc._anchor_pos = wc.pos()
    wc._expand_to(False); QTest.qWait(260)
    wc._expand_to(True); QTest.qWait(380)
    check(wc._collapsed and (wc.x(), wc.y()) == (120, 180),
          "widget returns to anchor after collapse")
    wc.hide()

    # 29. 挂件二级菜单用设备真实范围，不用固定 16–30 / 1–100
    ranged = {"kind": "device", "key": "r1", "name": "设备",
              "on": True, "control": "power",
              "caps": {"brightness": True, "target_temp": True},
              "ranges": {"brightness": [10, 80], "temp": [10, 30]},
              "props": {"brightness": 5, "temp": 8.0}}
    wdr = WidgetDetails(); wdr.set_item(ranged, None); app.processEvents()
    check(wdr._bright.minimum() == 10 and wdr._bright.maximum() == 80
          and wdr._bright.value() == 10, "widget brightness real range")
    check(wdr._temp_state == 10.0, "widget temp real min")
    wdr._step_temp(-0.5)
    check(wdr._temp_state == 10.0, "widget temp clamps at real min")
    wdr.hide()
    posr = {"kind": "device", "key": "r2", "name": "窗帘", "on": False,
            "control": "position", "ranges": {"position": [10, 90]},
            "props": {"position": 5}}
    wdp = WidgetDetails(); wdp.set_item(posr, None); app.processEvents()
    check(wdp._pos_slider.minimum() == 10
          and wdp._pos_slider.maximum() == 90
          and wdp._pos_slider.value() == 10, "widget position real range")
    wdp._goto_position(100)
    check(wdp._pos_slider.value() == 90
          and wdp._pos_lbl.text() == "开合 90%",
          "widget curtain open updates slider")
    wdp.hide()
    plain = {"kind": "device", "key": "p1", "name": "设备", "on": True,
             "control": "power", "caps": {"brightness": True, "target_temp": True},
             "props": {"brightness": 50, "temp": 24.0}}
    wdr.set_item(plain, None); app.processEvents()
    check(wdr._temp_min == 16.0 and wdr._bright_min == 1,
          "widget ranges reset between devices")
    wdr.hide()

    # 30. 电源 → 窗帘 → 只读设备来回切换，不能残留上一种控件
    wt = WidgetDetails()
    wt.set_item({"kind": "device", "key": "t1", "name": "灯", "on": True,
                 "control": "power", "props": {"brightness": 50}}, None)
    app.processEvents()
    check(wt._ctl_box.isVisible() and wt._pos_box.isHidden(),
          "widget power box only")
    wt.set_item({"kind": "device", "key": "t2", "name": "窗帘", "on": False,
                 "control": "position", "props": {"position": 40}}, None)
    app.processEvents()
    check(wt._ctl_box.isHidden() and wt._pos_box.isVisible(),
          "widget position box only")
    wt.set_item({"kind": "device", "key": "t3", "name": "温度计",
                 "on": True, "control": "none", "props": {"temperature": 20}},
                None)
    app.processEvents()
    check(wt._ctl_box.isHidden() and wt._pos_box.isHidden(),
          "widget sensor boxes hidden")
    wt.hide()

    # 31. 连续打开两个抽屉时，旧抽屉销毁不能把共用遮罩和新抽屉弄没
    from drawer import MaskOverlay, SlideDrawer
    from PySide6.QtWidgets import QWidget as _QWP
    host = _QWP(); host.resize(900, 700); host.show(); app.processEvents()
    mask = MaskOverlay(host)
    d1 = SlideDrawer(host, "组", lambda par: _QWP(par), mask=mask)
    d1.open_drawer(); app.processEvents()
    d2 = SlideDrawer(host, "主设备", lambda par: _QWP(par), mask=mask)
    d2.open_drawer(); app.processEvents()
    d1._destroy(); app.processEvents()
    check(mask.isVisible() and d2.isVisible(),
          "new drawer keeps shared mask")
    d2._destroy(); app.processEvents(); host.hide()

    # 32. 工具页挂件按钮要反映当前显示状态
    from tools_page import ToolsPage
    tp = ToolsPage()
    tp.set_status(widget_visible=False)
    check(tp._widget_show_btn.isEnabled()
          and not tp._widget_hide_btn.isEnabled()
          and ":disabled" in tp._widget_show_btn.styleSheet(),
          "tools show enabled when hidden")
    tp.set_status(widget_visible=True)
    check(not tp._widget_show_btn.isEnabled()
          and tp._widget_hide_btn.isEnabled()
          and "#E8590C" in tp._widget_hide_btn.styleSheet(),
          "tools hide enabled when shown")
    check(not tp.game_hide_switch.isChecked(),
          "fullscreen guard defaults off")
    tp.set_personalization({"game_hide": True})
    check(tp.game_hide_switch.isChecked(),
          "fullscreen guard can still be turned on")
    tp.set_personalization({"game_hide": False})
    check(not tp.game_hide_switch.isChecked(),
          "fullscreen guard can be turned off")
    tp.hide()

    # 33. 拖动滑杆时 4 秒刷新不能把滑块拽回旧值
    wdd = WidgetDetails()
    pitem = {"kind": "device", "key": "d1", "name": "窗帘", "on": False,
             "control": "position", "props": {"position": 57}}
    wdd.set_item(pitem, None); app.processEvents()
    wdd._pos_slider.setValue(60); wdd._pos_slider.setSliderDown(True)
    pitem2 = dict(pitem); pitem2["props"] = {"position": 20}
    wdd.set_item(pitem2, None); app.processEvents()
    check(wdd._pos_slider.value() == 60,
          "dragging position not jumped by refresh")
    wdd._pos_slider.setSliderDown(False)
    wdd.set_item(pitem2, None); app.processEvents()
    check(wdd._pos_slider.value() == 20,
          "position refresh applies after drag")
    wdd.hide()

    # 34. 滑杆键盘/滚轮改值也要下发，不只鼠标松手
    wk = WidgetDetails()
    kp = []
    wk.positionSet.connect(lambda v: kp.append(v))
    wk.set_item({"kind": "device", "key": "k1", "name": "窗帘", "on": False,
                 "control": "position", "props": {"position": 40}}, None)
    app.processEvents()
    wk._pos_slider.setValue(55)
    check(kp and kp[-1] == 55, "widget slider keyboard emits")
    wk.hide()

    # 35. 取消/关闭语音后，4 秒回退计时器不能再重启识别
    vs = VoiceListener()
    vcalls = []
    vs._start_default = lambda p: vcalls.append(1)
    vs._stage = "live"
    vs._busy = True
    vs.stop()
    check(vs._stage == "stopped" and not vs._live_timer.isActive(),
          "voice stop clears fallback timer")
    vs._done(0, None)
    check(not vcalls and not vs._busy, "voice stop does not restart recognition")

    # 36. 离线设备的挂件弹窗直接禁用控件
    wo = WidgetDetails()
    wo.set_item({"kind": "device", "key": "o1", "name": "离线灯",
                 "on": False, "online": False, "control": "power",
                 "props": {"brightness": 30}}, None)
    app.processEvents()
    check(not wo._ctl_box.isEnabled()
          and ":disabled" in wo._power_btn.styleSheet(),
          "widget controls disabled offline")
    wop = WidgetDetails()
    wop.set_item({"kind": "device", "key": "o3", "name": "离线窗帘",
                  "on": False, "online": False, "control": "position",
                  "props": {"position": 40}}, None)
    app.processEvents()
    check(not wop._pos_box.isEnabled()
          and ":disabled" in wop._pos_slider.styleSheet(),
          "widget position disabled offline")
    wop.hide()
    wo.set_item({"kind": "device", "key": "o2", "name": "在线灯",
                 "on": False, "online": True, "control": "power",
                 "props": {"brightness": 30}}, None)
    app.processEvents()
    check(wo._ctl_box.isEnabled(), "widget controls enabled online")
    wo.hide()

    # 36b. 未识别/只读设备要明确显示“暂不支持控制”
    _ro = WidgetDetails()
    _ro.set_item({"kind": "device", "key": "u1", "name": "未知设备",
                  "online": True, "control": "none",
                  "props": {"温度": "23.0 °C"}}, None)
    app.processEvents()
    check("只读设备" in _ro._sub.text()
          and "暂不支持" in _ro._sub.text(),
          "readonly detail says no control")
    _ro.hide()

    # 37. online="false" 状态行不能显示“在线”
    from PySide6.QtWidgets import QLabel as _QL
    wq = WidgetDetails()
    wq.set_item({"kind": "device", "key": "q1", "name": "设备",
                 "on": False, "online": "false", "control": "power",
                 "props": {}}, None)
    app.processEvents()
    texts = []
    for _i in range(wq._rows.count()):
        _w = wq._rows.itemAt(_i).widget()
        if _w is not None:
            texts += [x.text() for x in _w.findChildren(_QL)]
    check("离线" in texts and "在线" not in texts,
          "widget offline string shows offline")
    wq.hide()

    # 38. 拖默认小球也要保存位置（之前收起分支直接 return，moved 永远不发）
    from PySide6.QtGui import QMouseEvent as _QME2
    from PySide6.QtCore import QEvent, QPointF as _QPF2, QPoint as _QP2
    wm = DesktopWidget([{"kind": "device", "key": "m1", "name": "灯",
                         "on": False, "control": "power", "props": {}}])
    wm.show(); app.processEvents(); wm.move(100, 100)
    wm._collapsed = True
    wm._press_pos = _QP2(100, 100)
    wm._drag_cancelled = False
    moved_ev = []
    wm.moved.connect(lambda x, y: moved_ev.append((x, y)))
    rel = _QME2(QEvent.Type.MouseButtonRelease, _QPF2(30, 30),
                _QPF2(140, 140), Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    wm.mouseReleaseEvent(rel)
    check(bool(moved_ev) and wm._anchor_pos is not None,
          "dragging ball saves position")

    # 38a. 系统拖动后迟到的 release 不能当点击展开
    _late = DesktopWidget([])
    _late.show(); app.processEvents(); _late._collapsed = True
    _late._was_system_drag = True
    _rel = _QME2(QEvent.Type.MouseButtonRelease, _QPF2(20, 20),
                 _QPF2(120, 120), Qt.MouseButton.LeftButton,
                 Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    _late.mouseReleaseEvent(_rel)
    check(_late._collapsed, "late release after system drag does not expand")
    _late.hide()

    # 38b. 系统拖动成功但没有 moveEvent 时，600ms 兜底要解除状态
    class _SysMove:
        def startSystemMove(self):
            return True
    _sm = DesktopWidget([])
    _sm.show(); app.processEvents(); _sm.move(120, 120); _sm._collapsed = True
    _sm.windowHandle = lambda: _SysMove()
    _pr = _QME2(QEvent.Type.MouseButtonPress, _QPF2(20, 20),
                _QPF2(140, 140), Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    _sm.mousePressEvent(_pr)
    _mv = _QME2(QEvent.Type.MouseMove, _QPF2(30, 30),
                _QPF2(150, 150), Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    _sm.mouseMoveEvent(_mv)
    check(_sm._system_moving, "system move starts")
    QTest.qWait(700)
    check(not _sm._system_moving and _sm._press_pos is None,
          "system move watchdog releases state")
    _sm.move(5000, 5000); _sm._clamp_to_screen()
    _sav = app.primaryScreen().availableGeometry()
    check(_sm.x() + _sm.width() <= _sav.right() + 1
          and _sm.y() + _sm.height() <= _sav.bottom() + 1,
          "dragged widget clamped on screen")
    _sm.hide()
    wm.hide()

    # 39. 离线设备格子点击不发控制，直接弹只读属性
    from PySide6.QtGui import QMouseEvent as _QME3
    from PySide6.QtCore import QEvent, QPointF as _QPF3, QPoint as _QP3
    off = DesktopWidget([{"kind": "device", "key": "off1", "name": "离线灯",
                          "on": True, "online": False, "badge": "灯",
                          "control": "power", "props": {"brightness": 30}}])
    off.show(); app.processEvents(); off._collapsed = False
    off.moved.emit  # no-op
    clicks = []
    off.itemClicked.connect(lambda *a: clicks.append(a))
    tr = off.tile_rects()[0]
    gp = off.mapToGlobal(tr.center().toPoint())
    off._press_pos = gp
    off._drag_cancelled = False
    rel2 = _QME3(QEvent.Type.MouseButtonRelease, tr.center(),
                 _QPF3(gp.x(), gp.y()), Qt.MouseButton.LeftButton,
                 Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    off.mouseReleaseEvent(rel2)
    app.processEvents()
    check(not clicks and off._details is not None and off._details.isVisible(),
          "offline tile opens read-only details")
    if off._details is not None:
        off._details.hide()
    off.hide()

    # 40. 没有电源属性、只有亮度的设备：隐藏电源按钮，保留亮度
    wnp = WidgetDetails()
    wnp.set_item({"kind": "device", "key": "np1", "name": "常亮灯",
                  "on": False, "online": True, "control": "power",
                  "caps": {"has_power": False, "brightness": True},
                  "ranges": {"brightness": [10, 100]},
                  "props": {"brightness": 40}}, None)
    app.processEvents()
    check(wnp._power_btn.isHidden() and wnp._bright_row.isVisible(),
          "widget no-power light keeps brightness")
    wnp.hide()

    # 41. 无电源且无亮度/温度时不显示空控制区
    wne = WidgetDetails()
    wne.set_item({"kind": "device", "key": "ne1", "name": "只读设备",
                  "on": False, "online": True, "control": "power",
                  "caps": {"has_power": False, "brightness": False,
                           "target_temp": False},
                  "props": {}}, None)
    app.processEvents()
    check(wne._ctl_box.isHidden(), "widget hides empty control box")
    wne.hide()

    # 42. 挂件主清单必须带 has_power，否则亮度-only 设备仍显示电源
    import types as _types
    import app_grid as _AG
    _fake = _AG.App.__new__(_AG.App)
    _fake.cache = {}
    _fake._devs = [{"did": "w1", "name": "灯",
                    "model": "yeelink.light.lamp27", "isOnline": True}]
    _fake.service = _types.SimpleNamespace(PROPS={})
    _fake._scenes = []
    _fake._dashboard_controls = lambda: [
        {"did": "w1", "name": "灯", "on": True, "online": True}]
    _fake._widget_badge = lambda dev, name: "灯"
    _wd, _ws = _fake._widget_catalog()
    check(bool(_wd) and "has_power" in _wd[0].get("caps", {}),
          "widget primary item has has_power")
    _fake._devs = []
    _fake.cache = {}
    _fake._dashboard_controls = lambda: [
        {"did": "g1", "name": "联动组", "on": True, "online": True,
         "members": ["w1"]}]
    _gd, _gs = _fake._widget_catalog()
    check(bool(_gd) and _gd[0]["caps"].get("has_power") is True,
          "widget group with on has power")
    _fake._devs = [{"did": "u1", "name": "未知设备",
                    "model": "unknown.model", "isOnline": True}]
    _fake.cache = {}
    _fake._dashboard_controls = lambda: [
        {"did": "u1", "name": "未知设备", "on": True, "online": True}]
    _ud, _us = _fake._widget_catalog()
    check(bool(_ud) and _ud[0]["control"] == "none",
          "unknown on-only device stays read-only")

    _fake.cache = {}
    _fake._devs = [{"did": "str1", "name": "字符串关闭", "model": "unknown.model",
                    "isOnline": True, "on": "false"}]
    _fake._dashboard_controls = lambda: [
        {"did": "str1", "name": "字符串关闭", "on": "false", "online": True}]
    _sd, _ss = _fake._widget_catalog()
    check(bool(_sd) and _sd[0]["sub"] != "已开启",
          "widget sub uses normalized on")
    _fake._dashboard_controls = lambda: [
        {"did": "g2", "name": "离线组", "on": False, "online": "false"}]
    _od, _os = _fake._widget_catalog()
    check(bool(_od) and _od[0]["online"] is False,
          "widget string false online")

    # 43. 温度步长按设备 step 吸附，step=1 不会发 24.5 这种非法值
    wst = WidgetDetails()
    wst.set_item({"kind": "device", "key": "st1", "name": "空调",
                  "on": True, "online": True, "control": "power",
                  "caps": {"has_power": True, "target_temp": True},
                  "ranges": {"temp": [16, 30, 1]},
                  "props": {"temp": 24.5}}, None)
    wst._step_temp(0.5)
    check(wst._temp_state == 25.0, "widget temp step snaps to one")
    wst._step_temp(0.5)
    check(wst._temp_state == 26.0, "widget temp step continues by one")
    wst.hide()

    # 44. step=2 的设备，按钮必须加减 2，不能吸附回原值
    w2 = WidgetDetails()
    w2.set_item({"kind": "device", "key": "st2", "name": "空调",
                 "on": True, "online": True, "control": "power",
                 "caps": {"has_power": True, "target_temp": True},
                 "ranges": {"temp": [16, 30, 2]},
                 "props": {"temp": 24.0}}, None)
    w2._step_temp(1)
    check(w2._temp_state == 26.0, "widget temp step two up")
    w2._step_temp(1)
    check(w2._temp_state == 28.0, "widget temp step two again")
    w2.hide()

    # 45. 滑杆按设备 step 设置，避免 37% 这类非法档位
    wsp = WidgetDetails()
    wsp.set_item({"kind": "device", "key": "sp1", "name": "窗帘", "on": False,
                  "online": True, "control": "position",
                  "ranges": {"position": [10, 90, 10]},
                  "props": {"position": 40}}, None)
    check(wsp._pos_slider.singleStep() == 10,
          "widget position step applied")
    wsp.hide()
    wsb = WidgetDetails()
    wsb.set_item({"kind": "device", "key": "sp2", "name": "灯", "on": True,
                  "online": True, "control": "power",
                  "caps": {"has_power": True, "brightness": True},
                  "ranges": {"brightness": [10, 100, 5]},
                  "props": {"brightness": 40}}, None)
    check(wsb._bright.singleStep() == 5, "widget brightness step applied")
    wsb.hide()

    # 46. 1024x720 窄屏三种模式渲染不崩
    small = ObservationOverlay()
    small.resize(1024, 720)
    small._intro_t0 = time.time() - 3
    small.set_data({"devices": 2, "online": 1, "temp": 20, "hum": 50,
                    "watt": 10, "scenes": 1, "rooms": 1,
                    "scene_names": ["离家"], "nodes": [{"name": "灯", "online": True}],
                    "has_power": True, "has_temp": True, "has_hum": True})
    small.show(); app.processEvents()
    small._intro = 1.0
    for _m in (0, 1, 2):
        small._mode = _m
        small._ui_key = None
        small.repaint()
        app.processEvents()
        small.grab()
    check(len(small._device_rows) > 0, "observation 1024 renders modes")
    _c, _s, _tx, _tw, _ex = small._top_geom()
    check(_tx >= 360 + 3 * _s and _ex >= _tx + 3 * _tw,
          "observation 1024 top no overlap")
    small.hide()

    # 47. 靠右展开不能先把自己搬出鼠标，导致收起/展开反复抽搐
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QEvent, QPoint
    edge = DesktopWidget([{"kind": "device", "key": "e1", "name": "灯",
                           "on": False, "sub": "在线", "badge": "灯",
                           "control": "power", "props": {}}])
    edge._autohide = True
    _scr = edge.screen().availableGeometry()
    edge.move(_scr.right() - edge.ORB + 1, _scr.top() + 120)
    edge.show(); app.processEvents()
    edge._hover_ready = True
    _start_x = edge.x()
    edge._expand_to(False)
    edge.leaveEvent(QEvent(QEvent.Type.Leave))
    check(not edge._collapse_timer.isActive(),
          "widget right edge ignores transient leave")
    QTest.qWait(90)
    _mid = edge.geometry()
    check(_mid.right() == _scr.right() and _mid.x() < _start_x,
          "widget right expand grows left")
    QTest.qWait(220)
    check(edge.x() + edge.width() - 1 <= _scr.right()
          and not edge._collapsed,
          "widget right edge expands inside screen")
    _orig_anchor = QPoint(edge._anchor_pos)
    edge.move(edge.x() - 40, edge.y())
    edge._sync_anchor_from_geometry()
    check(edge._anchor_pos.x() == _orig_anchor.x() - 40,
          "widget expanded drag keeps ball anchor")
    _expanded_x = edge.x()
    _expanded_right = edge.x() + edge.width() - 1
    edge._expand_to(True)
    QTest.qWait(90)
    _midc = edge.geometry()
    check(_midc.right() == _expanded_right and _midc.x() > _expanded_x,
          "widget right collapse shrinks right")
    QTest.qWait(220)
    check(edge._collapsed and edge.x() + edge.width() - 1 <= _scr.right(),
          "widget right edge collapse stays inside screen")
    edge._expand_to(False)
    edge._expand_to(True)
    edge._expand_to(False)
    QTest.qWait(320)
    check(not edge._collapsed and not edge._expanding,
          "widget rapid toggle ends expanded")
    edge._expand_to(True)
    QTest.qWait(300)
    edge.move(_scr.right() - edge.ORB + 1, _scr.bottom() - edge.ORB + 1)
    edge._expand_to(False)
    QTest.qWait(300)
    check(edge.x() + edge.width() - 1 <= _scr.right()
          and edge.y() + edge.height() - 1 <= _scr.bottom(),
          "widget bottom edge expands inside screen")
    edge.hide()

    # 48. 属性弹窗在屏幕右下角也要完整可见
    from PySide6.QtCore import QPoint as _QP
    wdt = WidgetDetails()
    _sc = wdt.screen().availableGeometry()
    wdt.set_item({"kind": "device", "key": "dp1", "name": "灯",
                  "on": True, "online": True, "control": "power",
                  "props": {"on": True}}, _QP(_sc.right() - 3, _sc.bottom() - 3))
    app.processEvents()
    check(wdt.x() >= _sc.left() and wdt.y() >= _sc.top()
          and wdt.x() + wdt.width() - 1 <= _sc.right()
          and wdt.y() + wdt.height() - 1 <= _sc.bottom(),
          "widget details fits screen corner")
    wdt.hide()

    # 49. 屏幕中间展开应向右长，左边缘不动；收起向右缩
    mid = DesktopWidget([{"kind": "device", "key": "m9", "name": "灯",
                          "on": False, "sub": "在线", "badge": "灯",
                          "control": "power", "props": {}}])
    mid._autohide = False
    _ms = mid.screen().availableGeometry()
    mid.move(_ms.left() + 120, _ms.top() + 160)
    mid.show(); app.processEvents()
    _mx = mid.x()
    mid._expand_to(False)
    QTest.qWait(90)
    _mg = mid.geometry()
    check(_mg.x() == _mx and _mg.right() > _mx + mid.ORB,
          "widget left expand grows right")
    QTest.qWait(220)
    _mx2 = mid.x()
    _mr = mid.geometry().right()
    mid._expand_to(True)
    QTest.qWait(90)
    _mg2 = mid.geometry()
    check(_mg2.x() == _mx2 and _mg2.right() < _mr,
          "widget left collapse shrinks right")
    mid.hide()

    # 50. 左键单击小球必须展开
    from PySide6.QtTest import QTest as _QT
    from PySide6.QtCore import Qt as _Qt
    clk = DesktopWidget([{"kind": "device", "key": "ck1", "name": "灯",
                          "on": False, "sub": "在线", "badge": "灯",
                          "control": "power", "props": {}}])
    clk._autohide = False
    clk._click_expand = True
    _cs = clk.screen().availableGeometry()
    clk.move(_cs.left() + 80, _cs.top() + 80)
    clk.show(); app.processEvents()
    clk._hover_ready = True
    _QT.mouseClick(clk, _Qt.MouseButton.LeftButton,
                   pos=clk.rect().center())
    app.processEvents()
    _QT.qWait(260)
    check(not clk._collapsed, "widget click ball expands")
    clk.hide()

    # 51. 启动 700ms 内光标进入后停住，到点也要补展开
    hv = DesktopWidget([{"kind": "device", "key": "hv1", "name": "灯",
                         "on": False, "sub": "在线", "badge": "灯",
                         "control": "power", "props": {}}])
    hv._collapsed = True
    hv._autohide = False
    hv._hover_ready = False
    hv._hover_was_inside = False
    hv._hover_entered = True
    hv._cursor_inside = lambda: True
    hv._arm_hover()
    check(not hv._collapsed, "widget hover arms expand after delay")
    hv.hide()

    # 52. 管理挂件里的展开方式开关，关闭后悬停/单击都不展开
    off2 = DesktopWidget([{"kind": "device", "key": "of2", "name": "灯",
                           "on": False, "sub": "在线", "badge": "灯",
                           "control": "power", "props": {}}])
    off2.set_layout_opts(False, True, False, False)
    check(off2._hover_expand is False and off2._click_expand is False,
          "widget expand options applied")
    off2._hover_entered = True
    off2._hover_was_inside = False
    off2.underMouse = lambda: True
    off2._arm_hover()
    check(off2._collapsed, "widget hover option off stays collapsed")
    from PySide6.QtTest import QTest as _QT2
    from PySide6.QtCore import Qt as _Qt2
    off2.show(); app.processEvents()
    _QT2.mouseClick(off2, _Qt2.MouseButton.LeftButton,
                    pos=off2.rect().center())
    app.processEvents()
    _QT2.qWait(260)
    check(off2._collapsed, "widget click option off stays collapsed")
    off2.hide()
    from desktop_widget import WidgetManager as _WM
    _wm = _WM([], [], [], [])
    _rd = _wm.result_data()
    check("hover_expand" in _rd and "click_expand" in _rd,
          "widget manager exposes expand options")
    check("game_hide" in _rd, "widget manager exposes fullscreen hide")
    check(len(_wm._nav_buttons) == 4 and _wm.tabs.currentIndex() == 0,
          "widget manager sidebar nav present")
    _wm._nav_buttons[3].click()
    app.processEvents()
    check(_wm.tabs.currentIndex() == 3,
          "widget manager sidebar switches page")
    _wm.click_radio.setChecked(True)
    _rd2 = _wm.result_data()
    check(_rd2["click_expand"] and not _rd2["hover_expand"],
          "widget manager expand mode exclusive click")
    _wm.hover_radio.setChecked(True)
    _rd3 = _wm.result_data()
    check(_rd3["hover_expand"] and not _rd3["click_expand"],
          "widget manager expand mode exclusive hover")
    _wm.close()

    # 53. 淡出动画未结束又呼出口令台，不能被旧动画关掉
    from PySide6.QtTest import QTest as _QC
    cw4 = CommandWindow([], None, auto_voice=False)
    cw4.show(); app.processEvents()
    cw4._fade_close()
    cw4.show(); app.processEvents()
    _QC.qWait(260)
    check(cw4.isVisible(), "command reopen survives old fade")
    cw4.close()

    # 53b. 语音失败要自动重听，不能逼用户每次手点
    cw5 = CommandWindow([], None, auto_voice=False)
    cw5._auto_voice = True
    cw5.show(); app.processEvents()
    cw5._on_voice_fail("没听清")
    check(cw5._voice_retry == 1 and "自动重听" in cw5.status.text(),
          "voice failure schedules auto retry")
    cw5.edit.setText("我已经手动输入")
    cw5._on_voice_fail("没听清")
    check(cw5._voice_retry == 1, "manual text cancels auto retry")
    cw5.close()

    # 53c. 挂件引用的设备已不存在时，绝不能继续下发控制
    from app_grid import App as _App
    _fake = object.__new__(_App)
    _fake._devs = []
    _fake.cache = {}
    _fake._widget_catalog = lambda: ([], [])
    _notes = []
    _fake._toast = lambda m: _notes.append(str(m))
    _fake._on_widget_item = lambda *a: _notes.append("SENT")
    _App._on_widget_command(_fake, "device", "ghost", "on", True)
    check("SENT" not in _notes and any("不在当前设备列表" in n for n in _notes),
          "stale widget device does not send control")

    # 53d. 本地场景引用已删除设备时，跳过该动作而不是向旧 DID 下发
    class _Ev:
        def add(self, *a, **k):
            pass
    _fake2 = object.__new__(_App)
    _fake2._devs = []
    _fake2.events = _Ev()
    _fake2._toast = lambda m: _notes.append(str(m))
    _fake2._scene_toggle = lambda *a: _notes.append("SENT")
    _App._run_scene(_fake2, {"local": True, "name": "旧场景",
                             "actions": [{"did": "ghost", "name": "旧灯"}]})
    check("SENT" not in _notes and any("未执行" in n for n in _notes),
          "stale scene device is skipped")

    # 53e. 定时任务引用已删除设备时，必须跳过，不能向旧 DID 下发
    import app_grid as _AG
    class _FA:
        @staticmethod
        def load_cfg():
            return {}
        @staticmethod
        def save_cfg(_c):
            pass
    _oldA = _AG.A
    _AG.A = _FA
    try:
        import types as _types
        _fake3 = object.__new__(_App)
        _fake3._devs = []
        _fake3.sched = _types.SimpleNamespace(last={})
        _fake3._toast = lambda m: _notes.append(str(m))
        _fake3._on_dashboard_toggle = lambda *a, **k: _notes.append("SENT")
        _App._on_schedule_fire(_fake3, {"id": "s1", "kind": "device",
                                        "target": "ghost", "name": "旧灯",
                                        "action": "on"})
    finally:
        _AG.A = _oldA
    check("SENT" not in _notes and any("稍后重试" in n for n in _notes),
          "stale schedule device is skipped")

    # 53f. 联动组目标只能保留当前账号里还存在的设备
    _kept, _missed = _App._filter_live_targets(
        ["l1", "ghost"], [{"did": "l1"}, {"did": "l2"}])
    check(_kept == ["l1"] and _missed == ["ghost"],
          "group targets drop missing devices")

    # 53g. 从大屏换到小屏时，旧窗口尺寸也要夹回当前屏幕
    from PySide6.QtCore import QRect as _QR
    _gx, _gy, _gw, _gh = _App._clamp_window_geometry(
        2500, 1200, 3000, 2000, _QR(0, 0, 1920, 1040))
    check(_gw <= 1920 and _gh <= 1040
          and _gx >= 0 and _gy >= 0
          and _gx + _gw <= 1920 and _gy + _gh <= 1040,
          "oversized window geometry clamped")

    # 53h. 锁屏期间又进全屏：解锁时不能把浮窗直接弹到游戏上
    class _FakeFloat:
        shown = False
        def show(self):
            self.shown = True
        def raise_(self):
            pass
    _ff = _FakeFloat()
    _fake4 = object.__new__(_App)
    _fake4._ui_unlocked = lambda: True
    _fake4._game_mode = True
    _fake4._game_floats_hidden = []
    _fake4._floats_locked_visible = [_ff]
    _fake4._desktop_restored = True
    _App._restore_floats_after_lock(_fake4)
    check(_ff.shown is False and _ff in _fake4._game_floats_hidden
          and not _fake4._floats_locked_visible,
          "lock floats deferred while game mode")

    # 53i. 解锁时仍在全屏且浮窗尚未恢复，恢复任务不能被提前 return 吃掉
    _fake5 = object.__new__(_App)
    _fake5._game_mode = True
    _fake5._desktop_restored = False
    _fake5._game_floats_hidden = []
    _fake5._floats_locked_visible = []
    _calls = []
    _fake5._restore_desktop_floats = lambda: _calls.append(1)
    _App._restore_floats_after_lock(_fake5)
    app.processEvents()
    check(_calls == [1], "desktop float restore survives game unlock")

    # 53j. 锁屏前挂件可见，解锁时仍在全屏：退出全屏后必须恢复
    _fake6 = object.__new__(_App)
    _fake6._game_mode = True
    _fake6._game_pending_restore = None
    _fake6._widget_was_visible_before_lock = True
    _fake6._game_saved = {"widget": False}
    _fake6._ensure_widget = lambda *a, **k: _notes.append("SHOW")
    _fake6._update_tools = lambda: None
    _fake6._restore_floats_after_lock = lambda: None
    _App._restore_widget_after_lock(_fake6)
    check(_fake6._game_saved.get("widget") is True and "SHOW" not in _notes,
          "widget restore deferred while game mode")

    # 53k. 场景已被删除时不能静默无反馈
    _fake7 = object.__new__(_App)
    _fake7._scenes = []
    _fake7._toast = lambda m: _notes.append(str(m))
    check(_App._run_scene_by_id(_fake7, "ghost-scene") is False
          and any("场景已不存在" in n for n in _notes),
          "missing scene gives feedback")
    _fake8 = object.__new__(_App)
    _fake8._run_scene_by_id = lambda _k: False
    _fake8._cmd_finish = lambda ok, text: _notes.append((ok, text))
    _App._run_command(_fake8, "scene", "ghost", "run")
    check(_notes[-1][0] is False and "未执行" in _notes[-1][1],
          "command does not claim success on missing scene")

    # 53l. 安装器选择目录不能再拼出 嘉米智控\JiaMiControl
    from installer import Installer as _Inst
    _cn = _Inst.normalize_target_dir(r"C:\Apps\嘉米智控")
    _en = _Inst.normalize_target_dir(r"C:\Apps\JiaMiControl")
    _parent = _Inst.normalize_target_dir(r"C:\Apps")
    check(_cn == r"C:\Apps\嘉米智控"
          and _en == r"C:\Apps\JiaMiControl"
          and _parent == r"C:\Apps\嘉米智控",
          "installer browse keeps one app dir")

    # 53m. 所有控制入口的最后一道存在性检查
    _fake8 = object.__new__(_App)
    _fake8._devs = []
    _fake8._toast = lambda m: _notes.append(str(m))
    _res = _App._on_dashboard_toggle(_fake8, "ghost", "", True)
    check(_res is False and any("不在当前列表" in n for n in _notes),
          "dashboard toggle blocks missing device")

    # 53n. 全屏前观测可见，退出全屏后要恢复观测，而不是只显示主窗
    class _ObsPage:
        def _toggle_obs(self):
            _notes.append("OBS")
    class _Win:
        page_dashboard = _ObsPage()
    _fake9 = object.__new__(_App)
    _fake9._game_pending_restore = {"obs": True, "widget": False}
    _fake9._game_mode = False
    _fake9._ui_unlocked = lambda: True
    _fake9._any_fullscreen_window = lambda: False
    _fake9._fullscreen_busy = lambda: False
    _fake9._fullscreen_foreground = lambda: False
    _fake9._restore_game_floats = lambda: None
    _fake9._game_restore_main = False
    _fake9.win = _Win()
    _App._restore_after_fullscreen(_fake9)
    check("OBS" in _notes, "observation restored after fullscreen")

    # 53n2. 挂件二级菜单：同设备再点关闭，换设备先关旧再打开
    class _Det:
        def __init__(self, key):
            self._item = {"key": key}
            self.visible = True
            self.closed = 0
            self.sets = []
        def isVisible(self):
            return self.visible
        def close(self):
            self.closed += 1
            self.visible = False
        def set_item(self, it, pos=None):
            self.sets.append(it.get("key"))
            self._item = dict(it)
    _dw = DesktopWidget()
    _d1 = _Det("a"); _dw._details = _d1
    _dw._show_details({"key": "a"})
    check(_d1.closed == 1 and not _d1.sets,
          "widget details toggle closes same device")
    _dw._show_details({"key": "a"})
    check(_d1.closed == 1 and not _d1.sets,
          "widget details suppresses immediate reopen flash")

    # 53n4. 二级菜单淡出期间，后台刷新不能把窗口重新拉亮
    class _FadingDet:
        _fading_out = True
        def isVisible(self):
            return True
        def set_item(self, *a, **k):
            _notes.append("REVIVE")
    _dw._details = _FadingDet()
    _dw.set_items([{"key": "a", "name": "灯"}])
    check("REVIVE" not in _notes,
          "background refresh does not revive closing details")
    _d2 = _Det("a"); _dw._details = _d2
    _dw._show_details({"key": "b"})
    check(_d2.closed == 1 and _d2.sets == ["b"],
          "widget details closes old before new")
    _dw.hide()

    # 53n3. 淡出后重新淡入不能把自定义透明度恢复成 1.0
    _opw = DesktopWidget()
    _opw.set_base_opacity(0.7)
    check(abs(float(_opw._normal_opacity) - 0.7) < 0.01
          and abs(float(_opw.windowOpacity()) - 0.7) < 0.03,
          "widget keeps configured opacity")
    _opw.hide()

    # 53o. 应用在游戏全屏中启动，显示挂件要记入退出全屏待恢复
    class _Tray:
        def showMessage(self, *a, **k):
            pass
    _fake10 = object.__new__(_App)
    _fake10._game_mode = True
    _fake10._game_saved = {"widget": False}
    _fake10.tray = _Tray()
    _App._ensure_widget(_fake10, True)
    check(_fake10._game_saved.get("widget") is True,
          "widget show deferred on game startup")

    # 53o2. 热键绑定的场景被删除时要给反馈
    _fake15 = object.__new__(_App)
    _fake15._scenes = []
    _fake15._toast = lambda m: _notes.append(str(m))
    _App._on_hotkey(_fake15, "ghost-hotkey")
    check(any("快捷键对应的场景已不存在" in n for n in _notes),
          "missing hotkey scene gives feedback")

    # 53r3. 定时场景不存在也要下一轮重试
    _fake17 = object.__new__(_App)
    _fake17._devs = []
    _fake17.sched = _types.SimpleNamespace(last={})
    _fake17._run_scene_by_id = lambda *a, **k: False
    _fake17._schedule_retry = lambda it, msg: _notes.append("RETRY_SCENE")
    import app_grid as _AG2
    class _FA3:
        @staticmethod
        def load_cfg():
            return {}
        @staticmethod
        def save_cfg(_c):
            pass
    _oldA3 = _AG2.A
    _AG2.A = _FA3
    try:
        _App._on_schedule_fire(_fake17, {"id": "s2", "kind": "scene",
                                         "target": "local:gone", "action": "run"})
    finally:
        _AG2.A = _oldA3
    check("RETRY_SCENE" in _notes, "missing schedule scene retries")

    # 53r4. 定时控制返回 False 也要下一轮重试
    _fake18 = object.__new__(_App)
    _fake18._devs = [{"did": "d1", "name": "灯"}]
    _fake18.sched = _types.SimpleNamespace(last={})
    _fake18._on_dashboard_toggle = lambda *a, **k: False
    _fake18._schedule_retry = lambda it, msg: _notes.append("RETRY_CTRL")
    _oldA4 = _AG2.A
    _AG2.A = _FA3
    try:
        _App._on_schedule_fire(_fake18, {"id": "s3", "kind": "device",
                                         "target": "d1", "name": "灯",
                                         "action": "on"})
    finally:
        _AG2.A = _oldA4
    check("RETRY_CTRL" in _notes, "failed schedule control retries")

    # 53r5. 定时执行抛异常也要重试
    _fake19 = object.__new__(_App)
    _fake19._devs = []
    _fake19.sched = _types.SimpleNamespace(last={})
    _fake19._run_scene_by_id = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    _fake19._schedule_retry = lambda it, msg: _notes.append("RETRY_EXC")
    _oldA5 = _AG2.A
    _AG2.A = _FA3
    try:
        _App._on_schedule_fire(_fake19, {"id": "s4", "kind": "scene",
                                         "target": "local:bad", "action": "run"})
    finally:
        _AG2.A = _oldA5
    check("RETRY_EXC" in _notes, "schedule exception retries")

    # 53r6. 登录成功后扫码窗必须立即关闭，不能只靠淡出
    class _Login:
        closed = 0
        hidden = 0
        def hide(self): self.hidden += 1
        def close(self): self.closed += 1
    _l20 = _Login()
    _fake20 = object.__new__(_App)
    _fake20.login = _l20
    _fake20.show_main = lambda **k: None
    _App._on_login_ok(_fake20)
    check(_fake20.login is None and _l20.closed > 0 and _l20.hidden > 0,
          "login success closes qr page")

    # 53r7. 总控制入口必须拒绝离线设备，哪怕调用方绕过设备墙
    _fake21 = object.__new__(_App)
    _fake21._devs = [{"did": "off1", "name": "离线灯", "online": False}]
    _fake21._toast = lambda m: _notes.append(str(m))
    _fake21._has_window = lambda: True
    _fake21._refresh_dashboard_wall = lambda: None
    _fake21._on_dashboard_toggle = _App._on_dashboard_toggle
    _res = _App._on_dashboard_toggle(_fake21, "off1", "离线灯", True, confirm=False)
    check(_res is False and any("离线" in n for n in _notes),
          "central dashboard toggle rejects offline device")

    # 53r8. 中央开关入口不能给不支持开关的设备发命令
    _fake22 = object.__new__(_App)
    _fake22._devs = [{"did": "sensor1", "name": "温湿度", "online": True,
                      "control": "none"}]
    _fake22._toast = lambda m: _notes.append(str(m))
    _fake22._has_window = lambda: True
    _fake22._refresh_dashboard_wall = lambda: None
    _res2 = _App._on_dashboard_toggle(_fake22, "sensor1", "温湿度", True, confirm=False)
    check(_res2 is False and any("不支持开关" in n for n in _notes),
          "central toggle rejects non-power device")

    # 53r9. 空场景/目标全失效不能报成功
    class _Ev:
        def add(self, *a, **k):
            _notes.append("SCENE_EVENT")
    _fake23 = object.__new__(_App)
    _fake23._devs = []
    _fake23._toast = lambda m: _notes.append(str(m))
    _fake23.events = _Ev()
    _r3 = _App._run_scene(_fake23, {"name": "空场景", "local": True, "actions": []})
    _r4 = _App._run_scene(_fake23, {"name": "失效场景", "local": True,
                                    "actions": [{"did": "ghost", "name": "旧灯",
                                                 "key": "on", "value": True}]})
    check(_r3 is False and _r4 is False and "SCENE_EVENT" not in _notes,
          "empty or fully stale scene does not report success")

    # 53r10. 场景里的离线设备不能被下发
    _fake24 = object.__new__(_App)
    _fake24._devs = [{"did": "off", "name": "离线灯", "online": False,
                      "control": "power"}]
    _fake24._toast = lambda m: _notes.append(str(m))
    _fake24._has_window = lambda: True
    _fake24.events = _Ev()
    _r5 = _App._run_scene(_fake24, {"name": "离线场景", "local": True,
                                    "actions": [{"did": "off", "name": "离线灯",
                                                 "key": "on", "value": True}]})
    check(_r5 is False and "SCENE_EVENT" not in _notes,
          "scene skips offline device")

    # 53r12. 类型页卡片路径也不能给离线设备发控制
    class _Card:
        did = "off"; name = "离线灯"; caps = None
        def set_on(self, *a, **k): _notes.append("CARD_ROLLBACK")
    _fake26 = object.__new__(_App)
    _fake26._devs = [{"did": "off", "name": "离线灯", "online": False,
                      "control": "power"}]
    _fake26._toast = lambda m: _notes.append(str(m))
    _fake26._has_window = lambda: True
    _fake26._refresh_dashboard_wall = lambda: None
    _fake26._do_card_toggle = lambda *a, **k: _notes.append("SENT")
    _r6 = _App._on_card_toggle(_fake26, _Card(), "off", "on", True,
                               confirm=False)
    check(_r6 is False and "SENT" not in _notes,
          "card toggle rejects offline device")

    # 53r13. 工具页在线数要兼容 online/isOnline/字符串
    class _Pg:
        def set_status(self, **k): _notes.append(k)
        def set_personalization(self, *a, **k): pass
        def set_command_hotkey(self, *a, **k): pass
    _fake27 = object.__new__(_App)
    _fake27._devs = [{"did": "a", "isOnline": "false"},
                     {"did": "b", "online": True}]
    _fake27.win = _types.SimpleNamespace(page_tools=_Pg())
    _fake27.widget = None
    _fake27._feed_tools_commands = lambda *a: None
    _fake27._next_schedule_text = lambda: ""
    _fake27._autostart_enabled = lambda: False
    _App._update_tools(_fake27)
    _st = next((x for x in _notes if isinstance(x, dict) and "online" in x), {})
    check(_st.get("online") == 1 and _st.get("offline") == 1,
          "tools online count handles string false")

    # 53r14. 目录里只有条目、没有设备时，也不能给只读设备发开关
    _fake28 = object.__new__(_App)
    _fake28._devs = []
    _fake28._toast = lambda m: _notes.append(str(m))
    _fake28._widget_catalog = lambda: ([{"key": "u1", "control": "none"}], [])
    _r7 = _App._on_dashboard_toggle(_fake28, "u1", "只读", True, confirm=False)
    check(_r7 is False and any("不支持开关" in n for n in _notes),
          "catalog-only read-only target rejected")

    # 53r15. 用户取消二次确认必须返回 False，不能被口令台当成功
    _fake29 = object.__new__(_App)
    _fake29._devs = [{"did": "safe", "name": "安全设备", "online": True,
                      "control": "power"}]
    _fake29.link_groups = []
    _fake29._toast = lambda m: None
    _fake29._has_window = lambda: True
    _fake29._network_device = lambda d: False
    _fake29._toggle_needs_confirm = lambda d: True
    _fake29._ask_toggle_confirm = lambda n, v: False
    _fake29._refresh_dashboard_wall = lambda: None
    _res8 = _App._on_dashboard_toggle(_fake29, "safe", "安全设备", True, confirm=True)
    check(_res8 is False, "cancelled confirm returns false")

    # 53r16. 卡片网络确认取消也要返回 False
    class _Card2:
        did = "net"; name = "网络设备"; caps = None
        def set_on(self, *a, **k): _notes.append("NET_ROLLBACK")
    _fake30 = object.__new__(_App)
    _fake30._devs = [{"did": "net", "name": "网络设备", "online": True,
                      "control": "power"}]
    _fake30._toast = lambda m: None
    _fake30._has_window = lambda: True
    _fake30._network_device = lambda d: True
    _fake30._ask_network_confirm = lambda n, v: False
    _fake30._refresh_dashboard_wall = lambda: None
    _res9 = _App._on_card_toggle(_fake30, _Card2(), "net", "on", True,
                                 confirm=True)
    check(_res9 is False, "network cancel returns false")

    # 53r17. 离线设备的滑块提交不能下发
    class _SliderCard:
        did = "off"; name = "离线灯"
        def __init__(self): self.busy = None; self.vals = {}
        def set_busy(self, v): self.busy = v
        def set_values(self, v): self.vals.update(v)
    _fake31 = object.__new__(_App)
    _fake31.cache = {"off": {"brightness": 30}}
    _fake31._devs = [{"did": "off", "name": "离线灯", "online": False}]
    _fake31._toast = lambda m: _notes.append(str(m))
    _fake31._has_window = lambda: True
    _sc = _SliderCard()
    _rs = _App._on_slider_commit(_fake31, _sc, "brightness", 50)
    check(_rs is False and _sc.busy is False
          and _sc.vals.get("brightness") == 30,
          "slider commit rejects and rolls back offline device")
    _fake31._devs = []
    _sc2 = _SliderCard()
    _rs2 = _App._on_slider_commit(_fake31, _sc2, "brightness", 50)
    check(_rs2 is False and _sc2.vals.get("brightness") == 30,
          "slider commit rejects stale card")

    # 53r18. 挂件位置失败要按属性名回滚，不能固定写回 on
    class _Ev:
        def add(self, *a, **k): pass
    _fake32 = object.__new__(_App)
    _fake32._pending = {}
    _fake32.cache = {"cur": {"target_position": 100, "on": True}}
    _fake32._dashboard_fallback = {"cur": (20, 100, "target_position")}
    _fake32._type_fallback = {}
    _fake32._recent_writes = {}
    _fake32.win = None
    _fake32.events = _Ev()
    _fake32._refresh_dashboard_wall = lambda: None
    _fake32._cmd_finish = lambda *a: None
    _fake32.service = _types.SimpleNamespace(refresh=lambda: None)
    _App._on_action_failed(_fake32, "cur", "窗帘", "offline")
    check(_fake32.cache["cur"]["target_position"] == 20,
          "position failure restores target_position")

    # 53r20. 场景 actions 混入脏项不能中断整场
    class _Ev2:
        def add(self, *a, **k): pass
    _fake34 = object.__new__(_App)
    _fake34._devs = [{"did": "good", "name": "好设备", "online": True,
                      "control": "power"}]
    _fake34._toast = lambda m: _notes.append(str(m))
    _fake34._has_window = lambda: True
    _fake34._scene_toggle = lambda *a, **k: True
    _fake34.events = _Ev2()
    _r11 = _App._run_scene(_fake34, {"name": "脏场景", "local": True,
                                     "actions": ["bad", {"did": "good",
                                                         "name": "好设备",
                                                         "key": "on",
                                                         "value": True}]})
    check(_r11 is True and any("已提交：脏场景" in n for n in _notes),
          "scene skips malformed action")

    # 53r22. 目录条目自身离线时，挂件点击不能绕过
    _fake35 = object.__new__(_App)
    _fake35._devs = []
    _fake35._toast = lambda m: _notes.append(str(m))
    _fake35._widget_catalog = lambda: (
        [{"key": "woff", "name": "离线灯", "control": "power",
          "online": False}], [])
    _fake35._on_dashboard_toggle = lambda *a, **k: _notes.append("WIDGET_SENT")
    _App._on_widget_item(_fake35, "device", "woff", "离线灯", True)
    check("WIDGET_SENT" not in _notes, "widget item rejects offline catalog")

    # 53r21. 1280x720@150% 逻辑 853x480，仪表盘不能被撑出屏幕
    _dash5 = DashboardPage(); _dash5.resize(853, 480)
    _d5 = [{"did": f"c{i}", "name": "设备" + str(i), "control": "power",
            "online": True, "on": False} for i in range(40)]
    _dash5.set_data(devices=40, online=40, temp=24, hum=50, watt=120,
                    energy=1, scenes=5, rooms=3, sensors=[{"temp": 24, "hum": 50}],
                    top=[], controllable=_d5, all_devices=_d5)
    _dash5.show(); app.processEvents(); _dash5._layout_cards(); app.processEvents()
    check(_dash5.wall.geometry().bottom() <= _dash5.height(),
          "dashboard wall fits 853x480")
    _dash5.close()

    # 53r19. 已不在设备列表的陈旧卡片不能继续下发
    class _StaleCard:
        did = "gone"; name = "已删除设备"; caps = None
        def set_on(self, *a, **k): _notes.append("STALE_ROLLBACK")
    _fake33 = object.__new__(_App)
    _fake33._devs = []
    _fake33._toast = lambda m: _notes.append(str(m))
    _fake33._has_window = lambda: True
    _fake33._refresh_dashboard_wall = lambda: None
    _fake33._do_card_toggle = lambda *a, **k: _notes.append("STALE_SENT")
    _r10 = _App._on_card_toggle(_fake33, _StaleCard(), "gone", "on", True,
                                confirm=False)
    check(_r10 is False and "STALE_SENT" not in _notes,
          "stale card rejected")

    # 53r11. 个性化里的同步设置要立即生效，不能等重启
    class _Timer:
        def __init__(self): self.iv = 10000; self.on = False
        def setInterval(self, v): self.iv = int(v)
        def start(self): self.on = True
        def stop(self): self.on = False
    _fake25 = object.__new__(_App)
    _fake25.timer = _Timer(); _fake25._game_mode = False
    _App._apply_sync_config(_fake25, {"auto_sync": False, "sync_interval": 60})
    check(_fake25.timer.iv == 60000 and _fake25.timer.on is False,
          "sync settings apply immediately")
    _fake25._game_mode = True
    _App._apply_sync_config(_fake25, {"auto_sync": True, "sync_interval": 10})
    check(_fake25.timer.iv == 30000 and _fake25.timer.on is True,
          "sync interval respects fullscreen minimum")

    # 53r2. 定时目标暂时不在列表：清掉本次标记以便下一轮重试
    import types as _types
    _fake16 = object.__new__(_App)
    _fake16.sched = _types.SimpleNamespace(last={"s1": "2026-12-10 19:20"},
                                            _last={"key": "x"})
    _fake16._toast = lambda m: _notes.append(str(m))
    import app_grid as _AG2
    _oldA2 = _AG2.A
    class _FA2:
        @staticmethod
        def load_cfg():
            return {}
        @staticmethod
        def save_cfg(_c):
            pass
    _AG2.A = _FA2
    try:
        _App._schedule_retry(_fake16, {"id": "s1"}, "稍后重试")
    finally:
        _AG2.A = _oldA2
    check(not _fake16.sched.last and _fake16.sched._last == {}
          and any("稍后重试" in n for n in _notes),
          "missing schedule target retries next cycle")

    # 53p. 启动全屏时挂件对象没创建，退出全屏必须补建
    class _Tray2:
        def showMessage(self, *a, **k):
            pass
    _fake11 = object.__new__(_App)
    _fake11._game_pending_restore = {"widget": True, "obs": False}
    _fake11._game_mode = False
    _fake11._ui_unlocked = lambda: True
    _fake11._any_fullscreen_window = lambda: False
    _fake11._fullscreen_busy = lambda: False
    _fake11._fullscreen_foreground = lambda: False
    _fake11._restore_game_floats = lambda: None
    _fake11._game_restore_main = False
    _fake11.widget = None
    _fake11.win = None
    _fake11.tray = _Tray2()
    _fake11._ensure_widget = lambda *_a, **_k: _notes.append("CREATE")
    _App._restore_after_fullscreen(_fake11)
    check("CREATE" in _notes, "widget recreated after game startup")

    # 53p2. 二级菜单新内容不能被上一轮淡出动画关掉
    class _Fade:
        stopped = False
        def stop(self):
            self.stopped = True
    _wd2 = WidgetDetails()
    _fade = _Fade(); _wd2._fade = _fade
    _wd2.set_item({"kind": "device", "key": "x", "name": "灯",
                   "online": True, "control": "power", "props": {}})
    check(_fade.stopped, "details stops stale fade before new content")
    _wd2.hide()

    # 53p4. 淡出中鼠标移回菜单，要取消淡出
    class _Fade2:
        stopped = False
        def stop(self):
            self.stopped = True
    from PySide6.QtGui import QEnterEvent as _QEE
    _wd3 = WidgetDetails(); _wd3.show(); app.processEvents()
    _f2 = _Fade2(); _wd3._fade = _f2; _wd3._fading_out = True
    _wd3.enterEvent(_QEE(_QPF2(10, 10), _QPF2(10, 10), _QPF2(10, 10)))
    check(_f2.stopped and not _wd3._fading_out,
          "details reenter cancels fade-out")
    _wd3.hide()

    # 53p5. close 后残留的 opacity/动画不能带到下一次打开
    _wd4 = WidgetDetails()
    _wd4.set_item({"kind": "device", "key": "y", "name": "灯",
                   "online": True, "control": "power", "props": {}})
    _wd4.show(); app.processEvents()
    _wd4.close(); app.processEvents()
    check(not _wd4.isVisible(), "details close hides window")
    _wd4.set_item({"kind": "device", "key": "z", "name": "灯",
                   "online": True, "control": "power", "props": {}})
    _wd4.show(); app.processEvents()
    check(_wd4.isVisible(), "details reopen shows window")
    _wd4.hide()

    # 53p3. 挂件淡入未结束又进入全屏，先停淡入再淡出
    class _InFade:
        stopped = False
        def stop(self):
            self.stopped = True
    _wf = DesktopWidget()
    _if = _InFade(); _wf._fade_in_anim = _if
    _wf.setWindowOpacity(0.6); _wf.show(); app.processEvents()
    _wf.hide_faded()
    check(_if.stopped, "widget stops fade-in before fade-out")
    _wf.hide()

    # 53q. 观测恢复失败时必须回退显示主窗，不能留下隐藏窗口
    class _BadPage:
        def _toggle_obs(self):
            raise RuntimeError("obs failed")
    class _Win2:
        page_dashboard = _BadPage()
        def show(self):
            _notes.append("SHOW")
        def raise_(self):
            pass
    _fake12 = object.__new__(_App)
    _fake12._game_pending_restore = {"obs": True, "widget": False}
    _fake12._game_mode = False
    _fake12._ui_unlocked = lambda: True
    _fake12._any_fullscreen_window = lambda: False
    _fake12._fullscreen_busy = lambda: False
    _fake12._fullscreen_foreground = lambda: False
    _fake12._restore_game_floats = lambda: None
    _fake12._game_restore_main = False
    _fake12.win = _Win2()
    _App._restore_after_fullscreen(_fake12)
    check("SHOW" in _notes, "observation restore failure falls back to main")

    # 53r. 锁屏前观测可见，解锁后要恢复观测
    class _Obs2:
        def isVisible(self):
            return False
    class _ObsPage2:
        _obs_overlay = _Obs2()
        def _toggle_obs(self):
            _notes.append("OBS_LOCK")
    class _Win3:
        page_dashboard = _ObsPage2()
    _fake13 = object.__new__(_App)
    _fake13._obs_locked_visible = True
    _fake13._game_mode = False
    _fake13._ui_unlocked = lambda: True
    _fake13.win = _Win3()
    _App._restore_obs_after_lock(_fake13)
    app.processEvents()
    check("OBS_LOCK" in _notes, "observation restored after lock")

    # 53s. 解锁时仍在全屏，锁屏前可见的观测要进入全屏待恢复快照
    _fake14 = object.__new__(_App)
    _fake14._ui_unlocked = lambda: True
    _fake14._game_mode = True
    _fake14._game_saved = {"widget": False, "obs": False}
    _fake14._obs_locked_visible = True
    _fake14._game_floats_hidden = []
    _fake14._floats_locked_visible = []
    _fake14._desktop_restored = True
    _App._restore_floats_after_lock(_fake14)
    check(_fake14._game_saved.get("obs") is True
          and not _fake14._obs_locked_visible,
          "lock observation deferred while game mode")

    # 54. 配置里已删除设备的旧 key 不能继续算已选
    from desktop_widget import WidgetManager as _WM2
    _wm2 = _WM2([{"key": "d1", "name": "灯", "control": "power"}],
                [], ["d1", "gone"], [])
    _rd4 = _wm2.result_data()
    check(_rd4["devices"] == ["d1"],
          "widget manager drops stale selection")
    _wm2.close()

    # 55. 展开后光标仍在窗口内时，不能因 underMouse 抖动而收起
    hov = DesktopWidget([{"kind": "device", "key": "h1", "name": "灯",
                          "on": False, "sub": "在线", "badge": "灯",
                          "control": "power", "props": {}}])
    hov._collapsed = False
    hov._expanding = False
    hov._autohide = True
    hov._cursor_inside = lambda: True
    hov._maybe_collapse()
    check(not hov._collapsed, "widget hover cursor inside stays open")
    hov._cursor_inside = lambda: False
    hov._maybe_collapse()
    check(hov._collapsed, "widget hover cursor outside collapses")
    hov.hide()

    # 56. 应用锁锁定期间，全屏结束不能恢复主窗/挂件
    import app_grid as _AG2
    _a = _AG2.App.__new__(_AG2.App)
    _old_load = _AG2.A.load_cfg
    try:
        _AG2.A.load_cfg = lambda: {"app_lock": {"enabled": True}}
        _a._unlocked = False
        check(not _a._ui_unlocked(), "locked app blocks fullscreen restore")
        _a._unlocked = True
        check(_a._ui_unlocked(), "unlocked app allows fullscreen restore")
        del _a._unlocked
        check(not _a._ui_unlocked(),
              "missing unlocked state blocks fullscreen restore")
        _AG2.A.load_cfg = lambda: {"app_lock": {"enabled": False}}
        _a._unlocked = False
        check(_a._ui_unlocked(), "disabled app lock allows restore")
    finally:
        _AG2.A.load_cfg = _old_load

    # 57. 全屏扫描必须排除覆盖层类，但不能排除浏览器/播放器
    import app_grid as _AG3
    check(_AG3._ignorable_fullscreen_class("CEF-OSC-WIDGET"),
          "fullscreen ignores CEF overlay")
    check(_AG3._ignorable_fullscreen_class("NVIDIA GeForce Overlay"),
          "fullscreen ignores NVIDIA overlay")
    check(not _AG3._ignorable_fullscreen_class("Chrome_WidgetWin_1"),
          "fullscreen keeps browser window")

    # 58. 锁屏时全屏恢复状态不能丢，解锁后还能恢复
    _b = _AG2.App.__new__(_AG2.App)
    _b._game_mode = False
    _b._game_pending_restore = {"widget": False, "timer": 10000}
    _b._ui_unlocked = lambda: False
    _b._restore_after_fullscreen()
    check(_b._game_pending_restore is not None,
          "locked fullscreen restore keeps pending state")
    _b._ui_unlocked = lambda: True
    _b._any_fullscreen_window = lambda: False
    _b._fullscreen_busy = lambda: False
    _b._fullscreen_foreground = lambda: False
    _b._restore_after_fullscreen()
    check(_b._game_pending_restore is None,
          "unlocked fullscreen restore clears pending state")

    # 59. 有全屏待恢复时，解锁不能再走普通 ensure，也不能留下旧标记
    _c = _AG2.App.__new__(_AG2.App)
    _c._game_pending_restore = {"widget": True, "timer": 10000}
    _c._widget_was_visible_before_lock = True
    _calls = []
    _c._ensure_widget = lambda *a, **k: _calls.append(1)
    _c._update_tools = lambda: None
    _old_ss = _AG2.QTimer.singleShot
    try:
        _AG2.QTimer.singleShot = lambda *a, **k: None
        _c._restore_widget_after_lock()
    finally:
        _AG2.QTimer.singleShot = _old_ss
    check(not _calls and not _c._widget_was_visible_before_lock,
          "pending fullscreen restore skips duplicate lock restore")

    # 60. 锁定应用时必须关闭口令台，不能锁屏后还能执行命令
    class _Cmd:
        def __init__(self): self.closed = False
        def close(self): self.closed = True
    class _Win:
        def hide(self): pass
    _d = _AG2.App.__new__(_AG2.App)
    _d._unlocked = True
    _d.widget = None
    _d.win = _Win()
    _d._cmd_win = _Cmd()
    _mgr = _Cmd()
    _d._widget_mgr = _mgr
    _d._update_tools = lambda: None
    _d._toast = lambda *a, **k: None
    _old_cfg = _AG2.A.load_cfg
    try:
        _AG2.A.load_cfg = lambda: {"app_lock": {"enabled": True}}
        _d._lock_now()
    finally:
        _AG2.A.load_cfg = _old_cfg
    check((not _d._unlocked) and _d._cmd_win is None
          and _mgr.closed and _d._widget_mgr is None,
          "lock closes command palette and widget manager")

    # 61. 启动时未解锁不能恢复挂件，避免叠第二个解锁框
    _e = _AG2.App.__new__(_AG2.App)
    _ecalls = []
    _e._ensure_widget = lambda *a, **k: _ecalls.append(1)
    _e._restore_device_card = lambda: None
    _e._devs = [{"did": "d1"}]
    _e._ui_unlocked = lambda: False
    _e._startup_widget()
    check(not _ecalls, "startup widget skips while locked")
    _e._ui_unlocked = lambda: True
    _e._startup_widget()
    check(_ecalls == [1], "startup widget restores after unlock")

    # 62. 全屏反复重建时不能丢待恢复状态，否则挂件永久不回来
    _f = _AG2.App.__new__(_AG2.App)
    _f._game_mode = False
    _f._game_pending_restore = {"widget": False, "timer": 10000}
    _f._ui_unlocked = lambda: True
    _f._any_fullscreen_window = lambda: True
    _f._fullscreen_busy = lambda: False
    _f._fullscreen_foreground = lambda: False
    _timers = []
    _old_ss2 = _AG2.QTimer.singleShot
    try:
        _AG2.QTimer.singleShot = lambda ms, fn: _timers.append((ms, fn))
        _f._restore_after_fullscreen()
    finally:
        _AG2.QTimer.singleShot = _old_ss2
    check(_f._game_pending_restore is not None and len(_timers) == 1,
          "fullscreen restore retries instead of dropping state")

    # 63. 全屏重建进入 game mode 时，必须继承原待恢复快照
    class _Tm:
        def interval(self): return 10000
        def setInterval(self, v): self.v = v
    _g = _AG2.App.__new__(_AG2.App)
    _g._game_mode = False
    _g._game_pending_restore = {"widget": True, "timer": 30000}
    _g.widget = None
    _g.win = None
    _g.timer = _Tm()
    _g._update_tools = lambda: None
    _g._game_restore_main = False
    _g._enter_game_mode()
    check(_g._game_saved == {"widget": True, "timer": 30000, "obs": False}
          and _g._game_pending_restore is None,
          "game reenter inherits pending snapshot")

    # 64. 已有解锁框时，启动解锁/托盘唤醒不能再开第二个
    class _Dlg:
        def raise_(self): pass
        def activateWindow(self): pass
    _h = _AG2.App.__new__(_AG2.App)
    _h._unlocked = False
    _h._unlock_dialog = _Dlg()
    _h.win = None
    _h.quit = lambda: (_ for _ in ()).throw(AssertionError("must not quit"))
    _old_cfg2 = _AG2.A.load_cfg
    try:
        _AG2.A.load_cfg = lambda: {"app_lock": {"enabled": True}}
        _h._unlock_startup()
    finally:
        _AG2.A.load_cfg = _old_cfg2
    check(_h._unlock_dialog is not None,
          "startup unlock reuses existing dialog")

    # 65. 淡入不能把个性化设置的挂件透明度覆盖成 1.0
    _w = DesktopWidget([])
    _w.setWindowOpacity(0.72)
    _w.show_faded()
    QTest.qWait(300)
    check(abs(_w.windowOpacity() - 0.72) < 0.03,
          "fade in keeps configured widget opacity")
    _w.hide()

    # 66. 挂件隐藏时必须停掉悬停展开计时器，避免隐藏后仍展开
    _hw = DesktopWidget([])
    _hw.show(); app.processEvents()
    _hw._hover_timer.start()
    _hw._collapse_timer.start()
    check(_hw._hover_timer.isActive(), "hover timer active before hide")
    _hw.hide(); app.processEvents()
    check(not _hw._hover_timer.isActive(), "hover timer stopped on hide")
    check(not _hw._collapse_timer.isActive(), "collapse timer stopped on hide")

    # 67. 菜单关闭时如果挂件已隐藏，不能再启动收起计时器
    _mw = DesktopWidget([])
    _mw._autohide = True
    _mw._collapse_timer.stop()
    _mw.hide()
    _mw._menu_closed()
    check(not _mw._collapse_timer.isActive(),
          "menu close does not start collapse while hidden")

    # 68. 锁定时要关闭任意应用模态弹窗
    from PySide6.QtWidgets import QDialog
    _md = QDialog()
    _md.setModal(True)
    _md.show()
    app.processEvents()
    _old_active = _AG2.QApplication.activeModalWidget
    _AG2.QApplication.activeModalWidget = staticmethod(lambda: _md)
    _lm = _AG2.App.__new__(_AG2.App)
    _lm._unlocked = True
    _lm.widget = None
    _lm.win = None
    _lm._update_tools = lambda: None
    _lm._toast = lambda *a, **k: None
    _old_cfg3 = _AG2.A.load_cfg
    try:
        _AG2.A.load_cfg = lambda: {"app_lock": {"enabled": True}}
        _lm._lock_now()
    finally:
        _AG2.A.load_cfg = _old_cfg3
        _AG2.QApplication.activeModalWidget = _old_active
    check(not _md.isVisible(), "lock closes active modal dialog")
    _md.close()

    # 69. 菜单关闭时用全局光标判断，光标还在窗口内不要收起
    _cw = DesktopWidget([])
    _cw._autohide = True
    _cw.show(); app.processEvents()
    _cw._cursor_inside = lambda: True
    _cw._collapse_timer.stop()
    _cw._menu_closed()
    check(not _cw._collapse_timer.isActive(),
          "menu close keeps open while cursor inside")
    _cw._cursor_inside = lambda: False
    _cw._menu_closed()
    check(_cw._collapse_timer.isActive(),
          "menu close collapses when cursor outside")
    _cw.hide()

    # 70. 菜单关闭时属性窗刚打开，不能把 details 标记清掉
    _dw = DesktopWidget([])
    _dw._autohide = True
    _dw.show(); app.processEvents()
    _dw._cursor_inside = lambda: False
    _dw._details_open = True
    _dw._collapse_timer.stop()
    _dw._menu_closed()
    check(not _dw._collapse_timer.isActive(),
          "menu close keeps open while details visible")
    _dw._details_closed()
    check(_dw._collapse_timer.isActive(),
          "details close allows collapse")

    # 71. 锁屏必须隐藏桌面悬浮小部件，解锁后恢复
    class _Float:
        def __init__(self): self.visible = True; self.shown = False
        def isVisible(self): return self.visible
        def hide(self): self.visible = False
        def show(self): self.visible = True; self.shown = True
        def raise_(self): pass
    _fl = _Float()
    _lf = _AG2.App.__new__(_AG2.App)
    _lf._unlocked = True
    _lf.widget = None
    _lf.win = None
    _lf._cmd_win = None
    _lf._widget_mgr = None
    _lf._desktop_floats = [_fl]
    _lf._desktop_restored = True
    _lf._update_tools = lambda: None
    _lf._toast = lambda *a, **k: None
    _old_cfg4 = _AG2.A.load_cfg
    try:
        _AG2.A.load_cfg = lambda: {"app_lock": {"enabled": True}}
        _lf._lock_now()
        check(not _fl.visible, "lock hides desktop floats")
        _lf._unlocked = True
        _lf._restore_floats_after_lock()
        check(_fl.visible and _fl.shown, "unlock restores desktop floats")
    finally:
        _AG2.A.load_cfg = _old_cfg4

    # 72. 悬浮小部件恢复到屏幕外坐标时，必须夹回可见区域
    _cp = _AG2.App.__new__(_AG2.App)
    _nx, _ny = _cp._clamp_float_pos(-5000, 5000, 260, 104)
    _sc = app.primaryScreen().availableGeometry()
    check(_sc.left() <= _nx <= _sc.right() - 259
          and _sc.top() <= _ny <= _sc.bottom() - 103,
          "floating position clamped on restore")

    # 73. 全屏游戏/视频时，桌面悬浮小部件也要隐藏，退出后恢复
    class _GF:
        def __init__(self): self.visible = True; self.shown = False
        def isVisible(self): return self.visible
        def hide(self): self.visible = False
        def show(self): self.visible = True; self.shown = True
        def raise_(self): pass
    _gf = _GF()
    _ga = _AG2.App.__new__(_AG2.App)
    _ga._desktop_floats = [_gf]
    _ga._game_mode = False
    _ga._ui_unlocked = lambda: True
    _ga._hide_floats_for_game()
    check(not _gf.visible, "fullscreen hides desktop floats")
    _ga._restore_game_floats()
    check(_gf.visible and _gf.shown, "fullscreen exit restores desktop floats")

    # 74. 启动锁定时不能把桌面小部件标记为“已恢复”，解锁后还要恢复
    _rf = _AG2.App.__new__(_AG2.App)
    _rf._desktop_restored = False
    _rf._ui_unlocked = lambda: False
    _rf._restore_desktop_floats()
    check(not _rf._desktop_restored,
          "locked startup keeps floats pending")
    _rf._ui_unlocked = lambda: True
    _old_cfg5 = _AG2.A.load_cfg
    try:
        _AG2.A.load_cfg = lambda: {"desktop_floats": []}
        _rf._restore_desktop_floats()
    finally:
        _AG2.A.load_cfg = _old_cfg5
    check(_rf._desktop_restored,
          "unlocked startup marks floats restored")

    # 75. 连续新增悬浮小部件要错开，不能全叠在屏幕中心
    from PySide6.QtCore import QRect
    _fp = _AG2.App.__new__(_AG2.App)
    _r = QRect(0, 0, 800, 800)
    _p0 = _fp._float_add_pos(0, _r)
    _p1 = _fp._float_add_pos(1, _r)
    check(_p0 != _p1, "new floating widgets are offset")
    _sc2 = app.primaryScreen().availableGeometry()
    _all_in = all(_sc2.left() <= _fp._float_add_pos(i, _r).x() <= _sc2.right() - 259
                  and _sc2.top() <= _fp._float_add_pos(i, _r).y() <= _sc2.bottom() - 103
                  for i in range(6))
    check(_all_in, "new floating widgets stay on screen")

    # 76. 拖到屏幕外的悬浮小部件，保存时要拉回可见区域
    class _SF:
        variant = "clock"
        def __init__(self): self._x = -5000; self._y = 5000
        def x(self): return self._x
        def y(self): return self._y
        def width(self): return 260
        def height(self): return 104
        def move(self, x, y): self._x, self._y = x, y
    _sf = _SF()
    _sa = _AG2.App.__new__(_AG2.App)
    _sa._desktop_floats = [_sf]
    _saved = {}
    _old_load2 = _AG2.A.load_cfg
    _old_save2 = _AG2.A.save_cfg
    try:
        _AG2.A.load_cfg = lambda: {"desktop_floats": []}
        _AG2.A.save_cfg = lambda c: _saved.update(c)
        _sa._save_desktop_floats()
    finally:
        _AG2.A.load_cfg = _old_load2
        _AG2.A.save_cfg = _old_save2
    _sc3 = app.primaryScreen().availableGeometry()
    check(_sc3.left() <= _sf.x() <= _sc3.right() - 259
          and _sc3.top() <= _sf.y() <= _sc3.bottom() - 103,
          "floating widget clamped before save")

    # 77. 锁定时管理挂件入口必须被拒绝，不能绕过应用锁
    _mg = _AG2.App.__new__(_AG2.App)
    _mg._guard_unlocked = lambda: False
    _mg._widget_catalog = lambda: (_ for _ in ()).throw(
        AssertionError("should not load widget catalog while locked"))
    _mg._manage_widget()
    check(True, "locked manager entry rejected")

    # 78. 锁定时托盘里的定时任务/调整外观不能打开
    _tg = _AG2.App.__new__(_AG2.App)
    _tg._guard_unlocked = lambda: False
    _tg._widget_catalog = lambda: (_ for _ in ()).throw(
        AssertionError("should not load catalog while locked"))
    _tg._open_schedules()
    _tg._open_personalize()
    _old_load3 = _AG2.A.load_cfg
    try:
        _AG2.A.load_cfg = lambda: (_ for _ in ()).throw(
            AssertionError("should not write config while locked"))
        _tg._show_widget_remember()
    finally:
        _AG2.A.load_cfg = _old_load3
    check(True, "locked tray actions rejected")

    # 79. 单条悬浮小部件构造失败，不能拖垮后面的合法记录
    import floating_game as _FG
    class _FSig:
        def connect(self, *a, **k): pass
    class _FFake:
        def __init__(self, variant, parent, pos, desktop=False):
            if variant == "bad":
                raise RuntimeError("boom")
            self.variant = variant; self.moved = _FSig(); self.removed = _FSig()
        def show(self): pass
        def raise_(self): pass
        def width(self): return 260
        def height(self): return 104
        def move(self, x, y): pass
    _old_fg = _FG.FloatingGame
    _old_cfg6 = _AG2.A.load_cfg
    _fr = _AG2.App.__new__(_AG2.App)
    _fr._ui_unlocked = lambda: True
    _fr._desktop_restored = False
    _fr._desktop_floats = []
    try:
        _FG.FloatingGame = _FFake
        _AG2.A.load_cfg = lambda: {"desktop_floats": [
            {"variant": "bad", "x": 10, "y": 10},
            {"variant": "clock", "x": 20, "y": 20},
        ]}
        _fr._restore_desktop_floats()
    finally:
        _FG.FloatingGame = _old_fg
        _AG2.A.load_cfg = _old_cfg6
    check(len(_fr._desktop_floats) == 1
          and getattr(_fr._desktop_floats[0], "variant", "") == "clock",
          "failed float record does not abort later restore")

    # 79b. 退登清理只收窗口，绝不能把 desktop_floats 写成空
    class _PDClear:
        def clear_all_floats(self, notify=False): pass
    class _WClear:
        page_devices = _PDClear()
    class _FClear:
        def close(self): pass
        def deleteLater(self): pass
    _lc = _AG2.App.__new__(_AG2.App)
    _lc.win = _WClear()
    _lc._desktop_floats = [_FClear()]
    _lc._save_desktop_floats = lambda: (_ for _ in ()).throw(
        AssertionError("logout cleanup must not save empty floats"))
    _lc._clear_desktop_floats(persist=False)
    check(_lc._desktop_floats == [],
          "logout cleanup does not rewrite desktop_floats")

    # 80. 全屏游戏/视频进入时，口令台也要关闭并停语音
    class _TCmd:
        def __init__(self): self.closed = False
        def close(self): self.closed = True
    class _TTm:
        def interval(self): return 10000
        def setInterval(self, v): pass
    _gc = _AG2.App.__new__(_AG2.App)
    _gc._game_mode = False
    _gc._game_pending_restore = None
    _gc.widget = None
    _gc.win = None
    _gc.timer = _TTm()
    _gc._update_tools = lambda: None
    _gc._cmd_win = _TCmd()
    _gc._desktop_floats = []
    _gc._game_restore_main = False
    _cmd_ref = _gc._cmd_win
    _gc._enter_game_mode()
    check(_cmd_ref.closed and _gc._cmd_win is None,
          "game mode closes command palette")

    print("ALL UI FIXTURES PASSED")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("FAIL", type(exc).__name__, exc)
        raise SystemExit(1)
