# -*- coding: utf-8 -*-
"""回归夹具：挂件显示状态、主题定制、二级面板滚动、观测扩展数据、切页动画。

全部离屏运行，不读真实账号，不发任何设备指令。
运行：python tests_ui_regressions.py
"""
import copy
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)

from tests_ui_fixtures import check  # noqa: E402  (仅复用断言函数；不会执行它的 main)
import api as A  # noqa: E402
import app_grid as AG  # noqa: E402
import desktop_widget as DW  # noqa: E402
import observation as OB  # noqa: E402
from scheduler import ScheduleDialog  # noqa: E402


def _patch_cfg(initial):
    """内存配置替身；返回 (state, restore)。绝不碰用户真实 config.json。"""
    state = {"cfg": copy.deepcopy(initial)}
    old_load, old_save = A.load_cfg, A.save_cfg

    def load():
        return copy.deepcopy(state["cfg"])

    def save(cfg):
        state["cfg"] = copy.deepcopy(cfg)
        return True

    A.load_cfg, A.save_cfg = load, save

    def restore():
        A.load_cfg, A.save_cfg = old_load, old_save

    return state, restore


def test_widget_visibility():
    f = AG.App.__new__(AG.App)
    state, restore = _patch_cfg({})
    try:
        # 缺省关闭；只有用户明确开启且有条目才随软件显示
        for wi, want in (
                ({"devices": ["d1"]}, False),
                ({"devices": ["d1"], "auto_start": False}, False),
                ({"devices": ["d1"], "auto_start": True}, True),
                ({"scenes": ["s1"], "auto_start": True}, True),
                ({"devices": [], "auto_start": True}, False),
                ({"devices": ["d1"], "auto_start": "false"}, True)):
            state["cfg"] = {"widget_items": wi}
            got = bool(AG.App._widget_auto_start(f))
            # 字符串 "false" 是旧配置/手改配置常见的坑；bool("false") 曾把隐藏变成显示
            if wi.get("auto_start") == "false":
                want = False
            check(got is want, "widget auto_start %r -> %r" % (wi, want))
    finally:
        restore()


def test_widget_hide_persists():
    class _W:
        def __init__(self):
            self.visible = True

        def hide(self):
            self.visible = False

    state, restore = _patch_cfg({"widget_items": {
        "devices": ["d1"], "auto_start": True, "auto_start_migrated": True}})
    try:
        f = object.__new__(AG.App)
        f.widget = _W()
        f._game_saved = {"widget": True, "timer": 10000, "obs": False}
        f._game_pending_restore = {"widget": True}
        f._widget_was_visible_before_lock = True
        f._update_tools = lambda: None
        AG.App._hide_widget(f)
        check(not f.widget.visible, "widget hide() called")
        check(state["cfg"]["widget_items"]["auto_start"] is False,
              "widget hidden state persisted")
        check(f._game_saved["widget"] is False
              and f._game_pending_restore["widget"] is False
              and f._widget_was_visible_before_lock is False,
              "widget hide clears fullscreen/lock restore flags")
    finally:
        restore()


def test_widget_customization():
    from desktop_widget import WidgetManager, DesktopWidget
    wm = WidgetManager([], [], [], [])
    rd = wm.result_data()
    check(rd["accent"] == "blue" and rd["density"] == "standard" and rd["glow"] is True,
          "widget manager visual defaults")
    check(wm.accent_combo.count() == 5, "widget manager exposes 5 accent colors")
    wm.accent_combo.setCurrentIndex(next(i for i in range(wm.accent_combo.count())
                                         if wm.accent_combo.itemData(i) == "violet"))
    wm.density_combo.setCurrentIndex(next(i for i in range(wm.density_combo.count())
                                          if wm.density_combo.itemData(i) == "compact"))
    wm.glow_cb.setChecked(False)
    rd = wm.result_data()
    check(rd["accent"] == "violet" and rd["density"] == "compact"
          and rd["glow"] is False, "widget manager visual options round-trip")
    wm.close()

    dw = DesktopWidget([{"kind": "device", "key": "d1", "name": "测试灯",
                         "sub": "在线", "on": False, "control": "power",
                         "props": {}, "badge": "灯"}])
    dw.set_visual_opts("rose", False, "spacious")
    check(dw._accent_key == "rose" and dw._glow is False, "widget accent/glow applied")
    check(dw.TILE_W == 208 and dw.PAGE == 4, "widget spacious density applied")
    dw.set_visual_opts("bogus", True, "bogus")
    check(dw._accent_key == "blue" and dw._density == "standard",
          "widget invalid visual options fall back")
    dw.show()
    app.processEvents()
    dw.grab()
    dw.close()


def test_widget_color_temp():
    wd = DW.WidgetDetails()
    got = []
    wd.colorTempSet.connect(lambda v: got.append(int(v)))
    wd.show()
    app.processEvents()
    item = {"kind": "device", "key": "l1", "name": "测试灯", "on": True,
            "online": True, "control": "power",
            "caps": {"has_power": True, "brightness": True, "color_temp": True},
            "props": {"on": True, "brightness": 77, "color-temperature": 4200},
            "ranges": {"brightness": [1, 100, 1], "color_temp": [2700, 6500, 100]}}
    wd.set_item(item, None)
    app.processEvents()
    check(wd._ct_row.isVisible(), "widget details shows color temperature row")
    check(wd._ct_slider.value() == 4200, "widget details color temp value")
    wd._ct_slider.setValue(5000)
    wd._ct_slider.sliderReleased.emit()
    app.processEvents()
    check(got and got[-1] == 5000, "widget details emits color temp command")
    wd.set_item({"kind": "device", "key": "l2", "name": "纯开关", "on": True,
                 "online": True, "control": "power", "caps": {"has_power": True},
                 "props": {"on": True}, "ranges": {}}, None)
    check(not wd._ct_row.isVisible(), "widget details hides color temp when unsupported")
    wd.close()
    wd.deleteLater()


def test_drawer_scrolls_long_body():
    from PySide6.QtWidgets import QWidget, QLabel
    from drawer import SlideDrawer

    class Host(QWidget):
        pass

    host = Host()
    host.resize(800, 480)
    host.show()
    body = QWidget()
    v = __import__("PySide6.QtWidgets", fromlist=["QVBoxLayout"]).QVBoxLayout(body)
    for i in range(30):
        v.addWidget(QLabel("行 %d" % i, body))
    d = SlideDrawer(host, "测试面板", lambda _p: body, width=400, mask=None,
                    subtitle="长内容")
    d.show()
    app.processEvents()
    d.open_drawer()
    app.processEvents()
    check(d.geometry().height() <= host.height(), "drawer stays inside parent height")
    check(d.scroll.verticalScrollBar().maximum() > 0,
          "drawer exposes scroll for long body")
    check(d.scroll.widget() is body, "drawer body is wrapped without losing identity")
    d.close_drawer()
    app.processEvents()


def test_scheduler_target_sync():
    sd = ScheduleDialog([], [{"did": "d1", "name": "灯"}],
                        [{"id": "s1", "name": "回家"}])
    check(sd.action.isEnabled(), "schedule device action enabled by default")
    i = next(k for k in range(sd.target.count())
             if sd.target.itemData(k)[0] == "scene")
    sd.target.setCurrentIndex(i)
    app.processEvents()
    check(not sd.action.isEnabled() and sd.action.currentIndex() == 2,
          "schedule scene target forces run action")
    sd._add()
    data = sd.result_data()
    check(data and data[0]["kind"] == "scene" and data[0]["action"] == "run",
          "schedule scene task saves run action")
    sd.target.setCurrentIndex(0)
    app.processEvents()
    check(sd.action.isEnabled() and sd.action.currentIndex() == 0,
          "schedule switching back restores device action")
    sd._add()
    check(sd.result_data()[-1]["action"] == "on", "schedule device task saves on")
    sd.close()

    empty = ScheduleDialog([], [], [])
    check(not empty._add_btn.isEnabled(), "schedule add disabled without targets")
    empty._add()
    check(empty.result_data() == [], "schedule empty target does not add garbage")
    empty.close()

    small = ScheduleDialog([], [{"did": "d1", "name": "灯"}], [], None)
    small.resize(760, 440)
    small.show()
    app.processEvents()
    check(small.height() <= 440, "schedule dialog fits short screen")
    check(small._body_scroll.verticalScrollBar().maximum() > 0,
          "schedule body scrolls on short screen")
    small.close()


def test_observation_enriched():
    data = {
        "devices": 4, "online": 3, "temp": 25.3, "hum": 54, "watt": 321,
        "energy": 1.7, "scenes": 3, "rooms": 2, "sensors": 2, "groups": 1,
        "nodes": [
            {"did": "d1", "name": "客厅灯", "online": True, "on": True,
             "kind": "light", "brightness": 80},
            {"did": "d2", "name": "温湿度计", "online": True, "on": False,
             "kind": "sensor", "temp": 25.3, "hum": 54, "battery": 76},
            {"did": "d3", "name": "空调", "online": True, "on": True,
             "kind": "ac", "watt": 812},
            {"did": "d4", "name": "插座", "online": False, "on": False,
             "kind": "switch"},
        ],
        "scene_names": ["回家", "离家", "晚安"],
        "top": [{"name": "空调", "watt": 812}],
        "has_power": True, "has_temp": True, "has_hum": True,
        "type_stats": [{"key": "light", "label": "灯", "count": 2, "online": 2},
                       {"key": "switch", "label": "开关", "count": 2, "online": 1}],
        "room_stats": [{"name": "客厅", "count": 3, "online": 2, "watt": 812.0},
                       {"name": "主卧", "count": 1, "online": 1, "watt": 0.0}],
        "alerts": [{"name": "插座", "reason": "离线", "level": "bad"}],
        "links": [{"name": "客厅灯", "count": 3, "members": ["客厅灯", "床头"]}],
        "schedule_count": 2, "schedule_next": "18:30",
        "events": [{"ts": int(time.time()), "kind": "device", "title": "客厅灯",
                    "detail": "打开", "ok": True}],
    }
    ov = OB.ObservationOverlay()
    ov.resize(1024, 720)
    ov._intro_t0 = time.time() - 3.0
    ov.show()
    app.processEvents()
    ov.set_data(data)
    check(len(ov._type_stats) == 2 and len(ov._room_stats) == 2
          and len(ov._alerts) == 1 and ov._schedule_next == "18:30",
          "observation stores enriched telemetry")
    ov._intro = 1.0
    for m in range(3):
        ov._mode = m
        ov._ui_key = None
        ov.repaint()
        pm = ov.grab()
        check(not pm.isNull(), "observation enriched mode %d renders" % m)
        app.processEvents()
    ov._set_mode(0)
    check(ov._mode_switched_at > 0, "observation mode switch schedules fade")
    ov._selected = 1
    ov._ui_key = None
    ov.grab()
    ov.close()


def test_page_crossfade():
    import grid_ui as G
    w = G.MainWindow()
    w.show()
    app.processEvents()
    w.switchTo(w.page_devices)
    app.processEvents()
    check(getattr(w, "_switch_overlay", None) is None,
          "leaving the heavy dashboard skips its expensive old-page grab")
    w.switchTo(w.page_types)
    app.processEvents()
    check(getattr(w, "_switch_overlay", None) is None,
          "leaving a heavy grid page skips its expensive old-page grab")
    w.switchTo(w.page_tools)
    app.processEvents()
    check(getattr(w, "_switch_overlay", None) is not None,
          "page switch creates old-page fade overlay")
    for _ in range(40):
        app.processEvents()
        time.sleep(0.01)
    check(getattr(w, "_switch_overlay", None) is None,
          "page fade overlay cleaned up")
    w.switchTo(w.page_types)
    app.processEvents()
    w.switchTo(w.page_tools)
    app.processEvents()
    for _ in range(40):
        app.processEvents()
        time.sleep(0.01)
    check(w.stackedWidget.currentWidget() is w.page_tools
          and getattr(w, "_switch_overlay", None) is None,
          "rapid page switch lands on newest page and cleans overlay")
    w.close()


def test_header_density():
    import grid_ui as G
    p = G.GridPage("设备", "pageDevices")
    p.set_bucket_options(["light", "switch", "ac"])
    p.set_env_status("25.3°  ·  54%  ·  在线 80%")
    p.set_room_label("主卧")
    p.set_hidden_count(2)
    p.resize(1000, 600)
    p.show()
    app.processEvents()
    for width in (1000, 900, 800, 700, 600):
        p.resize(width, 600)
        app.processEvents()
        check(p.width() == width, "device header page can shrink to %d" % width)
        rights = []
        for nm in ("record_btn", "type_btn", "env_chip", "stats", "hint",
                   "all_btn", "online_only", "refresh_btn", "hidden_btn"):
            w = getattr(p, nm)
            if w.isVisible():
                rights.append(w.geometry().x() + w.width())
        check(max(rights or [0]) <= p.width(),
              "device header controls stay inside width %d" % width)
    check(p.env_chip.text() and p.hint.text(),
          "collapsed header text stays available for wide restore")
    p.resize(1200, 600)
    app.processEvents()
    check(p.env_chip.isVisible() and p.stats.isVisible(),
          "device header restores optional info at wide width")
    p.close()


def test_secondary_dialogs_construct():
    """二级面板构造冒烟：脏/空数据也不能在构造时抛异常。"""
    from scheduler import ScheduleDialog
    from personalize_dialog import PersonalizeDialog
    from record_dialog import RecordDialog
    from about_dialog import AboutDialog
    from sponsor_dialog import SponsorDialog
    from restart_dialog import RestartDialog
    from relation_dialog import RelationDialog, RelationHelp, RenameDialog
    from scene_detail import SceneDetail
    from build_page import BuildPage
    from device_float import DeviceCardPicker
    from app_lock import SetPasswordDialog, UnlockDialog
    import grid_ui as G

    class _Log:
        def all(self):
            return []

    factories = [
        ("scheduler", lambda: ScheduleDialog([], [], [])),
        ("scheduler-data", lambda: ScheduleDialog(
            [{"id": "x", "time": "08:00", "repeat": "daily", "name": "灯",
              "action": "on", "kind": "device", "target": "d1"}],
            [{"did": "d1", "name": "灯"}], [{"id": "s1", "name": "回家"}])),
        ("personalize", lambda: PersonalizeDialog({})),
        ("record", lambda: RecordDialog(_Log(), None)),
        ("about", lambda: AboutDialog(None)),
        ("sponsor", lambda: SponsorDialog(None)),
        ("restart", lambda: RestartDialog(None)),
        ("relation", lambda: RelationDialog(
            None, "灯", [{"did": "l1", "name": "客厅灯"}],
            [{"did": "s1", "name": "开关"}], None, [], lambda t, p: None)),
        ("relation-help", lambda: RelationHelp(None)),
        ("rename", lambda: RenameDialog(None, "灯", lambda x: None)),
        ("scene-detail", lambda: SceneDetail(
            {"name": "回家", "local": True,
             "actions": [{"did": "d1", "name": "灯", "key": "on",
                          "kind": "bool", "value": True}]},
            lambda s: None, None)),
        ("build", lambda: BuildPage(None)),
        ("card-picker", lambda: DeviceCardPicker(
            [{"did": "d1", "name": "空调", "room": "客厅"}], None)),
        ("end-game", lambda: G.EndGameModeDialog(None)),
        ("app-lock-set", lambda: SetPasswordDialog(None)),
        ("app-lock-unlock", lambda: UnlockDialog(
            {"salt": "aa", "hash": "bb"}, None)),
    ]
    for name, factory in factories:
        d = None
        try:
            d = factory()
            check(d is not None, "secondary dialog constructs: " + name)
        finally:
            if d is not None:
                try:
                    d.close()
                    d.deleteLater()
                except Exception:
                    pass
        app.processEvents()


def test_app_lock_buttons():
    from PySide6.QtWidgets import QPushButton
    import app_lock
    s = app_lock.SetPasswordDialog(None)
    s.pw1.setText("abcd")
    s.pw2.setText("abcd")
    btn = [b for b in s.findChildren(QPushButton) if b.text() == "保存"][0]
    btn.click()
    app.processEvents()
    check(s.result() == 1 and s.password() == "abcd",
          "app-lock password dialog save button accepts")
    rec = app_lock.make_hash("abcd")
    rec["enabled"] = True
    u = app_lock.UnlockDialog(rec, None)
    u.pw.setText("abcd")
    btn = [b for b in u.findChildren(QPushButton) if b.text() == "解锁"][0]
    btn.click()
    app.processEvents()
    check(u.result() == 1, "app-lock unlock button accepts correct password")
    s.close(); s.deleteLater(); u.close(); u.deleteLater()


def test_tools_widget_status():
    from tools_page import ToolsPage
    tp = ToolsPage()
    tp.set_status(widget_visible=False, widget_auto=False)
    check("不会自动弹出" in tp._widget_status.text(),
          "tools page shows widget stays hidden after dismissal")
    tp.set_status(widget_visible=False, widget_auto=True)
    check("下次启动自动显示" in tp._widget_status.text(),
          "tools page distinguishes auto-start-ready hidden widget")
    check("下次启动也不会自动显示" in tp._widget_hide_btn.toolTip(),
          "tools hide button explains persistent hide")
    tp.close()
    tp.deleteLater()


def test_zoom_persistence():
    import grid_ui as G
    n = A._normalize_cfg({"device_card_width": 300, "device_card_base": 300,
                          "device_card_pct": 110})
    check(n["device_card_width"] == 300 and n["device_card_pct"] == 110,
          "config normalization keeps saved card zoom")
    bad = A._normalize_cfg({"device_card_width": 9999,
                            "device_card_base": -1, "device_card_pct": 9})
    check(bad["device_card_width"] == 0 and bad["device_card_pct"] == 100,
          "config normalization rejects bad card zoom")
    state, restore = _patch_cfg({
        "device_card_width": 300,
        "device_card_base": 300,
        "device_card_pct": 110,
    })
    p = None
    try:
        p = G.GridPage("设备", "pageDevices")
        p.resize(900, 600)
        p.show()
        app.processEvents()
        check(p.flow.fixed_w == 300 and p._zoom_pct == 110,
              "saved card zoom restored")
        from device_card import DeviceCard
        _card = DeviceCard({"did": "z1", "model": "fixture.light", "name": "灯",
                            "isOnline": True}, {"on": True})
        p.flow.addWidget(_card)
        p._force_flow()
        app.processEvents()
        check(_card.width() == 300, "saved card zoom drives actual card width")
        p._zoom_base = 300
        p.flow.fixed_w = 280
        p.flow.min_w = 280
        p._zoom_pct = 93
        p._save_zoom_state()
        cfg = state["cfg"]
        check(cfg.get("device_card_width") == 280
              and cfg.get("device_card_base") == 300
              and cfg.get("device_card_pct") == 93,
              "card zoom state saved")
        p.reset_card_zoom()
        app.processEvents()
        check(p._zoom_pct == 100 and int(getattr(p.flow, "fixed_w", 0) or 0) == 0,
              "card zoom reset")
        check("device_card_width" not in state["cfg"],
              "reset card zoom clears saved keys")
    finally:
        if p is not None:
            p.close()
            p.deleteLater()
            app.processEvents()
        restore()


def test_zoom_config_roundtrip():
    """走真实 save_cfg/load_cfg（临时文件），确认缩放键不是只在内存里通过。"""
    import tempfile
    import shutil
    from pathlib import Path
    old = A.CFG_PATH
    tmpdir = tempfile.mkdtemp(prefix="jiami_zoom_test_")
    A.CFG_PATH = Path(tmpdir) / "config.json"
    try:
        c = A.load_cfg()
        c["device_card_width"] = 304
        c["device_card_base"] = 300
        c["device_card_pct"] = 101
        check(A.save_cfg(c) is True, "zoom config temp save succeeds")
        d = A.load_cfg()
        check(d["device_card_width"] == 304 and d["device_card_base"] == 300
              and d["device_card_pct"] == 101,
              "zoom settings survive real config save/load roundtrip")
    finally:
        A.CFG_PATH = old
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_device_float_config_roundtrip():
    """单设备悬浮卡位置记录曾经不在配置白名单里，保存后会被 load_cfg 丢掉。"""
    import tempfile
    import shutil
    from pathlib import Path
    n = A._normalize_cfg({"device_float": {"did": "d1", "x": 12, "y": 34}})
    check(n["device_float"] == {"did": "d1", "x": 12, "y": 34},
          "device float config normalized")
    bad = A._normalize_cfg({"device_float": {"x": 1, "y": 2}})
    check(bad["device_float"] == {}, "device float without did dropped")
    old = A.CFG_PATH
    tmpdir = tempfile.mkdtemp(prefix="jiami_float_test_")
    A.CFG_PATH = Path(tmpdir) / "config.json"
    try:
        c = A.load_cfg()
        c["device_float"] = {"did": "d1", "x": 12, "y": 34}
        check(A.save_cfg(c) is True, "device float temp save succeeds")
        d = A.load_cfg()
        check(d.get("device_float") == {"did": "d1", "x": 12, "y": 34},
              "device float survives real config save/load roundtrip")
        c = A.load_cfg()
        c["device_float"] = {}
        A.save_cfg(c)
        check(A.load_cfg().get("device_float") == {},
              "device float removal persists")
    finally:
        A.CFG_PATH = old
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_personalization_keys_persist():
    """面板里每个可改选项都必须在 normalize 白名单内，不能保存后丢失。"""
    from personalize_dialog import PersonalizeDialog
    d = PersonalizeDialog({})
    opts = d.options()
    from PySide6.QtTest import QTest as _QT_P
    d.edge_snap.setChecked(False)
    _QT_P.qWait(10)
    check(not d.edge_idle.isEnabled(),
          "turning edge snap off disables its idle-delay option immediately")
    d.edge_snap.setChecked(True)
    _QT_P.qWait(10)
    check(d.edge_idle.isEnabled(),
          "turning edge snap on enables its idle-delay option immediately")
    d.close()
    d.deleteLater()
    sample = dict(opts)
    sample.update(widget_opacity=73, widget_lock=True, dnd_enabled=True,
                  dnd_from=21, dnd_to=6, game_hide=False, cmd_click_close=False)
    n = A._normalize_cfg({"personalization": sample})["personalization"]
    missing = sorted((set(opts) - {"dashboard_style"}) - set(n))
    check(not missing, "all personalization options survive normalization: %r" % missing)
    for k in ("widget_opacity", "widget_lock", "dnd_enabled", "dnd_from",
              "dnd_to", "game_hide", "cmd_click_close"):
        check(n[k] == sample[k], "personalization value kept: " + k)
    bad = A._normalize_cfg({"personalization": {
        "widget_opacity": 9999, "dnd_from": -8, "dnd_to": 99}})["personalization"]
    check(bad["widget_opacity"] == 100 and bad["dnd_from"] == 0 and bad["dnd_to"] == 23,
          "personalization numeric fields are clamped")
    import tempfile
    import shutil
    from pathlib import Path
    old = A.CFG_PATH
    tmpdir = tempfile.mkdtemp(prefix="jiami_personal_test_")
    A.CFG_PATH = Path(tmpdir) / "config.json"
    try:
        c = A.load_cfg()
        c["personalization"].update(sample)
        check(A.save_cfg(c) is True, "personalization temp save succeeds")
        got = A.load_cfg()["personalization"]
        for k in ("widget_opacity", "widget_lock", "dnd_enabled", "dnd_from",
                  "dnd_to", "game_hide", "cmd_click_close"):
            check(got.get(k) == sample[k],
                  "personalization survives real save/load: " + k)
    finally:
        A.CFG_PATH = old
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_empty_config_recovers_backup():
    """主配置意外变成 {} 时，不能把用户设置全部重置；应回退到 .bak。"""
    import tempfile
    import shutil
    from pathlib import Path
    old = A.CFG_PATH
    tmpdir = tempfile.mkdtemp(prefix="jiami_cfg_recover_")
    A.CFG_PATH = Path(tmpdir) / "config.json"
    try:
        c = A.load_cfg()
        c["widget_items"] = {"devices": ["d-recover"], "auto_start": False}
        c["theme"] = "dark"
        A.save_cfg(c)
        c = A.load_cfg()
        c["dashboard_style"] = "promo"
        A.save_cfg(c)  # 第二次保存会把上一份完整配置放进 .bak
        A.CFG_PATH.write_text("{}", encoding="utf-8")
        c = A.load_cfg()
        check(c.get("widget_items", {}).get("devices") == ["d-recover"]
              and c.get("theme") == "dark",
              "empty config recovers previous settings from .bak")
        check(c.get("dashboard_style") == "classic",
              "empty config recovery uses backup snapshot, not defaults")
        check(A.save_cfg(c) is True,
              "save allowed after empty-config backup recovery")
        import json
        check(json.loads(A.CFG_PATH.read_text("utf-8")).get("theme") == "dark",
              "next save rebuilds empty main config from recovered snapshot")
    finally:
        A.CFG_PATH = old
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_about_entry_and_version():
    """关于与安全必须真的能打开；版本号不能用写死的旧文本。"""
    from about_dialog import AboutDialog, APP_VERSION
    from tools_page import ToolsPage
    from PySide6.QtWidgets import QPushButton
    tp = ToolsPage()
    check(APP_VERSION in tp._about_ver_label.text(),
          "tools about card shows the real app version")
    got = []
    tp.aboutRequested.connect(lambda: got.append(1))
    btn = next((b for b in tp.about_card.findChildren(QPushButton)
                if "版本与安全说明" in b.text()), None)
    check(btn is not None, "tools about card has a visible About-Safety button")
    if btn is not None:
        btn.click()
        check(got == [1], "tools About-Safety button emits aboutRequested")
    tp.close(); tp.deleteLater(); app.processEvents()

    import grid_ui as G
    w = G.MainWindow()
    got2 = []
    w.aboutRequested.connect(lambda: got2.append(1))
    ub = w.navigationInterface.widget("user")
    check(ub is not None and "关于与安全" in ub.toolTip(),
          "bottom-left brand nav advertises About-Safety")
    if ub is not None:
        ub.click(); app.processEvents()
        check(got2 == [1], "bottom-left brand nav emits aboutRequested")
    w.close(); w.deleteLater(); app.processEvents()

    d = AboutDialog(None)
    check(len(getattr(d, "_sections", [])) >= 4,
          "About-Safety sections are collapsible")
    check(all(not s._expanded for s in d._sections),
          "all About sections start collapsed for a clean first view")
    check(d.height() <= 640, "About dialog starts compact")
    check(d._logo.pixmap().width() >= 68,
          "About uses the crisp high-resolution brand icon")
    d._sections[1]._title_btn.click()
    app.processEvents()
    check(d._sections[1]._expanded
          and not d._sections[1]._body_label.isHidden(),
          "clicking About section title expands its text")
    d.close(); d.deleteLater(); app.processEvents()


def test_brand_icons_use_new_tile():
    """所有显示用品牌图标都应是新的深色圆角房子闪电标，不能再混旧轨道图。"""
    from pathlib import Path
    from PySide6.QtGui import QPixmap
    root = Path(__file__).with_name("assets")
    for name in ("logo_icon.png", "logo_icon_white.png", "logo_icon_with_dot.png",
                 "logo_nav.png", "logo_nav_white.png", "logo_shell_256.png"):
        pm = QPixmap(str(root / name))
        check(not pm.isNull(), "brand icon exists: " + name)
        img = pm.toImage()
        c = img.pixelColor(img.width() // 2, img.height() // 2)
        check(c.alpha() > 200 and c.red() > 200 and c.green() > 200
              and c.blue() > 200,
              "brand icon is the new white-house-on-dark tile: " + name)


def test_widget_controls_wired():
    """挂件属性小窗的电源/滑杆信号必须真正连到 App 的处理器。"""
    class _FA(AG.App):
        def _on_widget_command(self, kind, key, prop, value):
            self.got_cmd.append((kind, key, prop, value))

        def _on_widget_position(self, kind, key, value):
            self.got_pos.append((kind, key, value))

    f = object.__new__(_FA)
    f.got_cmd, f.got_pos = [], []
    f.widget = None
    f._game_mode = False
    f._refresh_widget = lambda: None
    f.app = None
    state, restore = _patch_cfg({"widget_items": {
        "devices": ["d1"], "auto_start": True}})
    try:
        AG.App._ensure_widget(f, False)
        w = f.widget
        check(w is not None, "ensure_widget creates the desktop widget")
        w.itemCommand.emit("device", "d1", "brightness", 77)
        w.itemCommand.emit("device", "d1", "fan", 2)
        w.itemCommand.emit("device", "d1", "color_temp", 4200)
        w.itemPosition.emit("device", "d1", 42)
        app.processEvents()
        check(f.got_cmd == [("device", "d1", "brightness", 77),
                            ("device", "d1", "fan", 2),
                            ("device", "d1", "color_temp", 4200)],
              "widget itemCommand reaches App handler")
        check(f.got_pos == [("device", "d1", 42)],
              "widget itemPosition reaches App handler")
        w.grab()
        w.close()
        w.deleteLater()
    finally:
        restore()
        app.processEvents()


def test_widget_tile_click_routes():
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    items = [
        {"kind": "device", "key": "d1", "name": "灯", "on": False,
         "online": True, "control": "power", "sub": "在线", "props": {},
         "caps": {"has_power": True}},
        {"kind": "scene", "key": "s1", "name": "回家", "on": False,
         "online": True, "sub": "本地场景", "props": {}, "caps": {}},
    ]
    w = DW.DesktopWidget(items)
    w._collapsed = False
    w._resize_to_items()
    w.show()
    app.processEvents()
    clicks, opens, details = [], [], []
    w.itemClicked.connect(lambda *a: clicks.append(a))
    w.itemOpen.connect(lambda *a: opens.append(a))
    w._show_details = lambda it, pos=None: details.append(it.get("key"))
    trs = w.tile_rects()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton,
                     pos=QPoint(int(trs[0].right() - 20),
                                int(trs[0].center().y())))
    app.processEvents()
    check(clicks == [("device", "d1", "灯", True)],
          "widget power pill emits direct toggle")
    QTest.mouseClick(w, Qt.MouseButton.LeftButton,
                     pos=QPoint(int(trs[0].left() + 50),
                                int(trs[0].center().y())))
    app.processEvents()
    check(details == ["d1"] and len(clicks) == 1,
          "widget device body opens details, not toggle")
    QTest.mouseClick(w, Qt.MouseButton.LeftButton,
                     pos=QPoint(int(trs[1].right() - 20),
                                int(trs[1].center().y())))
    app.processEvents()
    check(clicks[-1] == ("scene", "s1", "回家", True),
          "widget scene pill executes scene")
    QTest.mouseClick(w, Qt.MouseButton.LeftButton,
                     pos=QPoint(int(trs[1].left() + 50),
                                int(trs[1].center().y())))
    app.processEvents()
    check(opens == [("scene", "s1", "回家")],
          "widget scene body only asks for right-side execute pill")
    w._expand_to(True)
    for _ in range(25):
        app.processEvents()
        time.sleep(0.01)
    w.grab()
    w.close()
    w.deleteLater()
    app.processEvents()


def test_widget_enum_brightness():
    import types
    prop = types.SimpleNamespace(
        range=None,
        value_list=[{"value": 0, "desc_zh_cn": "自动"},
                    {"value": 1, "desc_zh_cn": "中亮"},
                    {"value": 2, "description": "High"}])
    rv, chs = AG.App._widget_meta_range_choices(prop)
    check(rv == [0.0, 2.0] and
          chs == [[0, "自动"], [1, "中亮"], [2, "高亮"]],
          "AC enum brightness metadata gives real range + labels")
    f = object.__new__(AG.App)
    f.ctrl = types.SimpleNamespace(
        dev=lambda did: types.SimpleNamespace(prop_list={"brightness": prop}))
    f.service = types.SimpleNamespace(PROPS={})
    check(AG.App._widget_prop_meta(f, "air1", "brightness") is prop,
          "widget metadata helper reads real controller prop_list")

    wd = DW.WidgetDetails()
    got = []
    wd.brightnessSet.connect(lambda v: got.append(int(v)))
    wd.show()
    app.processEvents()
    wd.set_item({
        "kind": "device", "key": "air1", "name": "空调", "on": True,
        "online": True, "control": "power",
        "caps": {"has_power": True, "brightness": True},
        "props": {"on": True, "brightness": 1},
        "ranges": {"brightness": [0, 2, 1]},
        "choices": {"brightness": chs},
    }, None)
    app.processEvents()
    check(wd._bright.maximum() == 2 and wd._bright.value() == 1,
          "enum brightness uses option-index slider")
    check("中亮" in wd._bright_lbl.text() and "%" not in wd._bright_lbl.text(),
          "enum brightness label shows real option, not percent")
    wd._bright.setValue(2)
    app.processEvents()
    check(got and got[-1] == 2, "enum brightness right end sends value 2")
    wd._bright.setValue(0)
    app.processEvents()
    check(got[-1] == 0, "enum brightness left end sends real value 0 (自动)")
    check(wd._bright.styleSheet() == wd._pos_slider.styleSheet()
          == wd._ct_slider.styleSheet(),
          "widget sliders share one accent-aware style")
    wd.set_accent("rose")
    check(wd._bright.styleSheet() == wd._pos_slider.styleSheet()
          and "#db2777" in wd._bright.styleSheet().lower(),
          "widget slider style follows accent change")
    wd.close()
    wd.deleteLater()
    app.processEvents()


def test_widget_enum_rows():
    from PySide6.QtWidgets import QLabel
    wd = DW.WidgetDetails()
    wd.set_item({
        "kind": "device", "key": "air1", "name": "小米巨省电空调", "on": True,
        "online": True, "control": "power",
        "caps": {"has_power": True, "target_temp": True, "brightness": True,
                  "fan": True, "bucket": "ac"},
        "props": {"on": True, "on-2": True, "on-6": False, "temp": 25,
                  "cur_temp": 27.5, "mode": 2, "fan": 1,
                  "brightness": 1, "watt": 12},
        "ranges": {"temp": [17, 30, 1], "brightness": [0, 2, 1],
                   "fan": [0, 2, 1]},
        "choices": {"brightness": [[0, "自动"], [1, "中亮"], [2, "高亮"]],
                    "mode": [[2, "制冷"], [3, "除湿"], [4, "风扇"], [5, "制热"]],
                    "fan": [[0, "自动"], [1, "一档"], [2, "二档"]]},
    }, None)
    app.processEvents()
    rows = []
    for i in range(wd._rows.count()):
        w = wd._rows.itemAt(i).widget()
        if w is not None:
            rows.append([x.text() for x in w.findChildren(QLabel)])
    flat = [" ".join(r) for r in rows]
    check("当前温度 27.5°C" in flat,
          "AC details keeps the useful room-temperature reading")
    check("模式 制冷" in flat,
          "AC details converts raw mode enum to labels")
    check(not any("on 2" in s.lower() or "on 6" in s.lower()
                  or "on-2" in s.lower() or "on-6" in s.lower() for s in flat),
          "AC details hides raw multi-gang on-2/on-6 fields")
    check(not any(s.startswith("亮度") or s.startswith("目标温度")
                  for s in flat),
          "AC details does not duplicate controls (brightness/target temp) as rows")
    check(wd._bright_row.isHidden() and not wd._fan_row.isHidden(),
          "AC uses a fan-speed slider instead of a brightness slider")
    check(wd._fan_lbl.text() == "风速：一档",
          "AC fan slider starts at the real fan-level label")
    fan_got = []
    wd.fanSet.connect(lambda v: fan_got.append(int(v)))
    wd._fan.setValue(2)
    app.processEvents()
    check(fan_got and fan_got[-1] == 2, "AC fan slider emits device value 2")
    wd._fan.setValue(0)
    app.processEvents()
    check(fan_got[-1] == 0, "AC fan slider can emit Auto value 0")
    wd.close(); wd.deleteLater(); app.processEvents()


def test_widget_details_more_button():
    item = {"kind": "device", "key": "d1", "name": "空调", "online": True,
            "control": "power", "caps": {"has_power": True, "target_temp": True},
            "props": {"on": True, "temp": 25}, "ranges": {"temp": [17, 30, 1]}}
    w = DW.DesktopWidget([item])
    got = []
    w.itemOpen.connect(lambda *a: got.append(a))
    w._show_details(item)
    app.processEvents()
    check(w._details is not None and w._details._more_btn.isVisible(),
          "widget details exposes a full-control-panel button")
    w._details._more_btn.click()
    app.processEvents()
    check(got == [("device", "d1", "空调")],
          "widget details More button requests full control panel")
    w.close(); w.deleteLater(); app.processEvents()


def test_widget_details_set_item_does_not_emit():
    """回填/刷新滑杆值只能改界面，不能因为 setRange 钳位旧值而给设备发命令。"""
    wd = DW.WidgetDetails()
    got = []
    for sig in (wd.brightnessSet, wd.fanSet, wd.colorTempSet,
                wd.tempSet, wd.positionSet, wd.powerSet):
        sig.connect(lambda *a: got.append(a))
    item = {"kind": "device", "key": "light1", "name": "卧室灯",
            "on": True, "online": True, "control": "power",
            "caps": {"has_power": True, "brightness": True,
                     "color_temp": True, "bucket": "light"},
            "props": {"on": True, "brightness": 28, "color_temp": 3000},
            "ranges": {"brightness": [1, 100, 1],
                       "color_temp": [2700, 6500, 100]}}
    wd.set_item(item, None)
    app.processEvents()
    check(got == [], "opening widget details must not emit any control command")
    item2 = dict(item)
    item2["props"] = {"on": True, "brightness": 80, "color_temp": 5000}
    wd.set_item(item2, None)
    app.processEvents()
    check(got == [], "refreshing slider values must not emit any control command")
    wd._ct_slider.setValue(4200)
    app.processEvents()
    check(got and got[-1] == (4200,),
          "manual color-temp change still emits after programmatic sync")
    wd.close(); wd.deleteLater(); app.processEvents()


def test_widget_fan_command_handler():
    """App 收到挂件风速命令时写的是 fan-level，不是误走温度/亮度分支。"""
    import types
    f = object.__new__(AG.App)
    f._devs = []
    f.cache = {"air1": {"on": True, "fan": 1, "fan-level": 1}}
    f._recent_writes = {}
    calls, toasts = [], []
    f._widget_catalog = lambda: ([{
        "kind": "device", "key": "air1", "name": "小米巨省电空调",
        "online": True, "caps": {"fan": True, "bucket": "ac"},
        "choices": {"fan": [[0, "自动"], [1, "一档"], [2, "二档"]]},
    }], [])
    f.service = types.SimpleNamespace(
        toggle=lambda *a, **k: calls.append((a, k)))
    f._toast = lambda *a: toasts.append(a)
    f._refresh_widget = lambda: None
    AG.App._on_widget_command(f, "device", "air1", "fan", 2)
    check(calls and calls[-1][0][2] == "fan-level"
          and calls[-1][0][3] == 2,
          "fan slider command is written as real fan-level property")
    check("风速 二档" in calls[-1][1].get("label", ""),
          "fan command label uses the real option name")
    check(f.cache["air1"].get("fan") == 2
          and f.cache["air1"].get("fan-level") == 2,
          "fan cache alias is updated to avoid bouncing back")
    check(f._recent_writes.get("air1", (None, None))[:2] == ("fan-level", 2),
          "dashed widget command arms recent-write protection against stale poll")


def test_legacy_shiftq_hotkey_is_removed():
    """全局热键默认全部关闭，旧的默认 Shift+Q 不再注册。"""
    check(A._default_cfg().get("command_hotkey") == "",
          "global command hotkey is off by default")
    check(A._default_cfg().get("shortcuts_enabled") is False,
          "global shortcuts master switch defaults off")
    check(A._default_cfg()["personalization"].get("game_hide") is False,
          "fullscreen guard defaults off")
    _pd = A._default_cfg()["personalization"]
    check(_pd.get("edge_snap") is True and _pd.get("edge_idle_sec") == 5
          and _pd.get("detail_anim") is True,
          "edge snap, idle delay and menu animation have personalization defaults")
    check(A._normalize_cfg({"command_hotkey": "shift+q"}).get("command_hotkey")
          == "",
          "legacy default shift+q hotkey is cleared")
    check(A._normalize_cfg({"command_hotkey": "ctrl+alt+q"}).get("command_hotkey")
          == "ctrl+alt+q",
          "explicitly configured modifier hotkey value is preserved")
    check(all(not (v or "").strip()
              for v in A._default_cfg().get("hotkeys", {}).values()),
          "other global hotkeys stay unused/closed")


def test_widget_edge_bar_behavior():
    """小球靠近屏幕边缘吸附成条，点条变回球，5 秒无操作自动回条。"""
    from PySide6.QtTest import QTest
    w = DW.DesktopWidget([{"kind": "device", "key": "e1", "name": "灯",
                           "on": False, "online": True, "control": "power",
                           "props": {}, "caps": {"has_power": True}}])
    w._hover_expand = False
    w._click_expand = False
    w._autohide = False
    av = w.screen().availableGeometry()
    w.move(av.left() + 5, av.top() + 100)
    w.show()
    QTest.qWait(260)
    check(w._edge_bar and w._edge_side == "left",
          "widget near edge snaps into an edge bar")
    check(w.width() == w.EDGE_BAR_THICK and w.height() == w.EDGE_BAR_LONG
          and w.x() == av.left(),
          "edge bar is a visible capsule attached to the left edge")
    from PySide6.QtCore import Qt as _QtE
    QTest.mouseClick(w, _QtE.MouseButton.LeftButton, pos=w.rect().center())
    QTest.qWait(260)
    check(not w._edge_bar and w.width() == w.ORB and w.height() == w.ORB,
          "clicking edge bar morphs back to the ball")
    check(w._edge_idle_timer.isActive()
          and w._edge_idle_timer.interval() == w.EDGE_IDLE_MS,
          "ball starts the 5 second auto-edge timer")
    w._edge_idle_to_bar()
    QTest.qWait(260)
    check(w._edge_bar and w._edge_side == "left",
          "idle ball automatically snaps back to an edge bar")
    # 展开面板后鼠标移开：回到小球（就像最开始一样），5 秒空闲到点才成条。
    w._autohide = True
    w._cursor_inside = lambda: True
    w._edge_bar = False
    w._expand_to(False); QTest.qWait(260)
    from PySide6.QtCore import QEvent
    w._cursor_inside = lambda: False
    w.leaveEvent(QEvent(QEvent.Type.Leave)); QTest.qWait(600)
    check(w._collapsed and not w._edge_bar and w.width() == w.ORB
          and w.height() == w.ORB,
          "mouse leave collapses expanded widget back to the ball, not the edge bar")
    w._edge_idle_to_bar(); QTest.qWait(300)
    check(w._edge_bar and w.width() == w.EDGE_BAR_THICK
          and w.height() == w.EDGE_BAR_LONG,
          "after the 5 second idle timer the ball still becomes an edge bar")
    got_dir = []
    w.orientationChanged.connect(lambda v: got_dir.append(bool(v)))
    w._toggle_vertical()
    check(w._vertical is True and got_dir == [True],
          "context-menu orientation toggle switches to vertical and notifies App")
    w._toggle_vertical()
    check(w._vertical is False and got_dir == [True, False],
          "second orientation toggle switches back to horizontal")
    w.set_behavior_opts(False, 8, False)
    QTest.qWait(260)
    check(not w._edge_snap_enabled and w._edge_idle_timer.interval() == 8000
          and w._detail_anim is False and not w._edge_bar
          and w.width() == w.ORB,
          "personalization can disable edge snap, change delay and disable menu animation")
    w.close(); w.deleteLater(); app.processEvents()
    # hover 模式：点条回球后鼠标仍在球上，应自动继续展开，不用移出再移入。
    h = DW.DesktopWidget([{"kind": "device", "key": "h1", "name": "灯",
                           "on": False, "online": True, "control": "power",
                           "props": {}, "caps": {"has_power": True}}])
    h._hover_expand = True; h._click_expand = False; h._autohide = True
    h._cursor_inside = lambda: True
    h.move(av.left() + 5, av.top() + 120); h.show(); QTest.qWait(260)
    QTest.mouseClick(h, _QtE.MouseButton.LeftButton, pos=h.rect().center())
    QTest.qWait(780)
    check(not h._collapsed and not h._edge_bar,
          "after edge bar click in hover mode, ball continues into expanded panel")
    # 二级菜单打开后关闭：鼠标仍停在挂件上（_cursor_inside=True）也要重启 5 秒计时并收起。
    h._edge_idle_timer.stop()
    h._show_details(h._items[0], None)
    QTest.qWait(300)
    check(h._details is not None and h._details.isVisible()
          and h._popup_open(),
          "device details open from expanded widget")
    h._details.close()
    QTest.qWait(80)
    check(h._edge_idle_timer.isActive(),
          "closing device details restarts idle timer even with cursor still inside")
    h._edge_idle_to_bar()
    QTest.qWait(320)
    check(h._collapsed and h._edge_bar,
          "after closing details the widget collapses directly to edge bar on idle")
    h.close(); h.deleteLater(); app.processEvents()
    # 右侧锚点切竖向后应重新贴住右边缘，而不是停在旧横向宽度对应的 left。
    r = DW.DesktopWidget([{"kind": "device", "key": "r1", "name": "灯",
                           "on": False, "online": True, "control": "power",
                           "props": {}, "caps": {"has_power": True}}])
    r._hover_expand = False; r._click_expand = False; r._autohide = False
    r.move(av.right() - r.ORB + 1, av.top() + 120)
    r.show(); QTest.qWait(260)
    check(r._edge_bar and r._edge_side == "right",
          "widget snaps to right edge as vertical bar")
    QTest.mouseClick(r, _QtE.MouseButton.LeftButton, pos=r.rect().center())
    QTest.qWait(260)
    r._expand_to(False); QTest.qWait(260)
    r._toggle_vertical(); QTest.qWait(20)
    check(r.x() + r.width() - 1 == av.right(),
          "right-edge orientation toggle re-anchors the narrower vertical panel")
    r.close(); r.deleteLater(); app.processEvents()


def test_widget_refresh_keeps_count_and_vertical_footer():
    """选中项短暂缺失时保持挂件数量稳定；竖排多页页码不压住最后一格。"""
    import types
    from PySide6.QtTest import QTest
    gate = types.SimpleNamespace(
        _items=[{"kind": "device", "key": "d%d" % i, "name": "设备%d" % i,
                 "on": False, "online": True, "control": "power",
                 "props": {}, "caps": {"has_power": True}} for i in range(6)])
    captured = []
    gate.set_items = lambda its: captured.append(list(its))
    f = object.__new__(AG.App)
    f.widget = gate
    f.cache = {}
    f._refresh_device_card = lambda: None
    f._widget_selected_items = lambda: [
        {"kind": "device", "key": "d%d" % i, "name": "设备%d" % i,
         "on": False, "online": True, "control": "power",
         "props": {}, "caps": {"has_power": True}} for i in range(5)]
    state, restore = _patch_cfg({"widget_items": {
        "devices": ["d%d" % i for i in range(6)], "scenes": []}})
    try:
        AG.App._refresh_widget(f)
        check(captured and len(captured[-1]) == 6,
              "transient missing selected item does not shrink widget count")
    finally:
        restore()

    v = DW.DesktopWidget(gate._items)
    v.set_behavior_opts(False, 5, True)
    v._vertical = True
    av = v.screen().availableGeometry()
    v.move(av.left() + 100, av.top() + 80)
    v.show(); QTest.qWait(40)
    v._expand_to(False); QTest.qWait(280)
    tiles = v.tile_rects()
    check(len(tiles) == 5 and v._page_count > 1
          and tiles[-1].bottom() < v.height() - 18,
          "vertical multi-page last row clears the footer text")
    v.close(); v.deleteLater(); app.processEvents()
    # 普通点击（翻页/开关药丸）后也必须重新开始 5 秒空闲计时。
    from PySide6.QtCore import QPoint, Qt as _QtI
    g = DW.DesktopWidget(gate._items)
    g._autohide = True
    g._hover_expand = False
    g._cursor_inside = lambda: True
    av2 = g.screen().availableGeometry()
    g.move(av2.left() + 100, av2.top() + 80)
    g.show(); QTest.qWait(40)
    g._expand_to(False); QTest.qWait(280)
    g._edge_idle_timer.stop()
    QTest.mouseClick(g, _QtI.MouseButton.LeftButton,
                     pos=QPoint(g.width() // 2, g.height() - 10))
    QTest.qWait(80)
    check(g._edge_idle_timer.isActive() and g._page == 1,
          "normal footer click restarts the 5 second idle timer after page flip")
    g.close(); g.deleteLater(); app.processEvents()


def test_on_values_filters_all_recent_on_aliases():
    """刚下发 on-2=False 时，worker 同时回传的 on / on-2 旧 True 都要被过滤。"""
    import time
    import types
    f = object.__new__(AG.App)
    f.win = types.SimpleNamespace(page_devices=types.SimpleNamespace(cards=lambda: []))
    f._update_env_chip = lambda: None
    f._specs_seeded = True
    f._devs = []
    f.cache = {"air": {"on": False, "on-2": False}}
    f._recent_writes = {"air": ("on-2", False, time.time())}
    f.link_bus = types.SimpleNamespace(
        sync=types.SimpleNamespace(emit=lambda *a: None))
    f._link_hold = lambda did: None
    f._occupied_did = lambda: None
    f._apply_view = lambda vals: None
    f._link_reconcile = lambda: None
    f._push_dashboard = lambda vals: None
    vals = {"air": {"on": True, "on-2": True, "brightness": 77}}
    AG.App._on_values(f, vals)
    check(vals.get("air") == {"brightness": 77},
          "recent on-2 write filters both worker on and on-2 stale aliases")
    check(f.cache["air"].get("brightness") == 77,
          "filtering on aliases leaves other properties in the same refresh intact")
    check(f.cache["air"].get("on") is False
          and f.cache["air"].get("on-2") is False,
          "filtered stale aliases do not overwrite the just-written off cache")
    # 非零数值不能按 bool 当成相等：亮度 50 刚写入时，云端旧值 49 要被过滤。
    f.cache["air"]["brightness"] = 50
    f._recent_writes = {"air": ("brightness", 50, time.time())}
    vals = {"air": {"brightness": 49, "temp": 25}}
    AG.App._on_values(f, vals)
    check(vals["air"] == {"temp": 25},
          "numeric recent-write guard compares values, not truthiness")
    check(f.cache["air"].get("brightness") == 50
          and f.cache["air"].get("temp") == 25,
          "fresh non-write fields pass while stale numeric write is filtered")
    # 滑杆记录真实键 target-position，worker 回传短标签 position，也必须拦截旧值。
    f.cache["curtain"] = {"position": 67}
    f._recent_writes = {"curtain": ("target-position", 67, time.time())}
    vals = {"curtain": {"position": 42}}
    AG.App._on_values(f, vals)
    check(vals["curtain"] == {} and f.cache["curtain"]["position"] == 67,
          "worker short position tag is matched to recent target-position write")


def test_dashboard_motion_toggle_stops_tick():
    import types
    import dashboard_page as DP
    class _Card:
        def __init__(self): self.calls = 0
        def tick(self, phase): self.calls += 1
        def isVisible(self): return True
    h = types.SimpleNamespace()
    h._motion = False
    h._backdrop_dirty = False
    h.isVisible = lambda: True
    h.window = lambda: types.SimpleNamespace(isActiveWindow=lambda: True)
    h.temp = _Card(); h.hum = _Card(); h.energy = _Card(); h.activity = _Card()
    DP.DashboardPage._tick(h)
    check(not any(c.calls for c in (h.temp, h.hum, h.energy, h.activity)),
          "motion-off dashboard tick stops repainting four cards")
    h._motion = True
    h._phase = 0.0; h._t0 = time.time()
    DP.DashboardPage._tick(h)
    check(all(c.calls == 1 for c in (h.temp, h.hum, h.energy, h.activity)),
          "motion-on dashboard tick still updates visible cards")


def test_worker_devices_fingerprint_dedup():
    from worker import DataService
    import types
    ds = DataService(types.SimpleNamespace(), types.SimpleNamespace())
    ds._devices_fp = None
    a = [{"did": "a", "name": "灯", "isOnline": True},
         {"did": "b", "name": "空调", "isOnline": True}]
    check(ds._device_list_changed(a), "first device list emits devicesReady")
    check(not ds._device_list_changed([
        {"isOnline": True, "name": "空调", "did": "b"},
        {"isOnline": True, "name": "灯", "did": "a"}]),
          "unchanged device list across 10s poll skips heavy main-thread refresh")
    check(ds._device_list_changed([
        {"did": "a", "name": "灯", "isOnline": False},
        {"did": "b", "name": "空调", "isOnline": True}]),
          "online-state change still emits device list")
    ds._devices_fp = None
    check(ds._device_list_changed(a), "reset fingerprint re-emits after re-login")


def test_device_catalog_match_cache():
    import device_catalog as DC
    DC._MATCH_CACHE.clear()
    first = DC.match("cuco.plug.v3", "")
    check(first in DC._MATCH_CACHE.values(),
          "device catalog classification result is cached")
    check(DC.match("cuco.plug.v3", "") == first,
          "cached classification keeps the same category result")
    check(DC.match("totally-unknown-model", "") == DC.OTHER,
          "unknown device still falls back to OTHER with cache")


def test_room_mode_skips_unchanged_cards():
    import grid_ui as GU
    import types
    class _C:
        def __init__(self): self._show_room = None; self.calls = 0
        def set_show_room(self, on):
            self._show_room = bool(on); self.calls += 1
    cs = [_C(), _C()]
    h = types.SimpleNamespace(cards=lambda: cs)
    GU.GridPage.set_room_mode(h, False)
    check([c.calls for c in cs] == [1, 1] and all(c._show_room for c in cs),
          "first room-mode application updates every card")
    GU.GridPage.set_room_mode(h, False)
    check([c.calls for c in cs] == [1, 1],
          "unchanged room mode skips the 10s _apply_view card update loop")
    GU.GridPage.set_room_mode(h, True)
    check([c.calls for c in cs] == [2, 2] and not any(c._show_room for c in cs),
          "room-mode change still updates all cards")


def test_startup_widget_waits_for_devices():
    import types
    f = object.__new__(AG.App)
    f._ui_unlocked = lambda: True
    f._devs = []
    f._startup_widget_retry = 0
    calls = []
    f._ensure_widget = lambda show: calls.append("ensure")
    f._restore_device_card = lambda: calls.append("card")
    orig = AG.QTimer
    class _T:
        @staticmethod
        def singleShot(ms, fn): calls.append(("schedule", ms))
    AG.QTimer = _T
    try:
        AG.App._startup_widget(f)
        check(calls == [("schedule", 1000)] and f._startup_widget_retry == 1,
              "startup widget waits instead of opening manager before devices arrive")
        f._devs = [{"did": "d1"}]
        calls.clear()
        AG.App._startup_widget(f)
        check(calls == ["ensure", "card"] and f._startup_widget_retry == 0,
              "startup widget displays normally once devices have arrived")
    finally:
        AG.QTimer = orig


def test_widget_cursor_fallback_collapse():
    from PySide6.QtTest import QTest
    inside = [True]
    w = DW.DesktopWidget([{"kind": "device", "key": "d", "name": "灯",
                           "on": True, "online": True, "control": "power",
                           "props": {}, "caps": {"has_power": True}}])
    w._autohide = True
    w._hover_expand = True
    w._cursor_inside = lambda: inside[0]
    av = w.screen().availableGeometry()
    w.move(av.left() + 100, av.top() + 100)
    w.show(); QTest.qWait(150)
    w._expand_to(False); QTest.qWait(300)
    check(not w._collapsed and w._cursor_watch_timer.isActive(),
          "expanded widget arms cursor-outside fallback watcher")
    # 模拟 Windows 没送 leaveEvent：只把光标状态改成窗口外。
    inside[0] = False
    QTest.qWait(500)
    check(w._collapsed, "cursor-outside fallback collapses without a leaveEvent")
    w.close(); w.deleteLater(); app.processEvents()


def test_room_counts_skip_unchanged():
    import types
    class _RC:
        def __init__(self): self.calls = []
        def set_counts(self, n, on): self.calls.append((n, on))
    c = _RC()
    f = kinds = types.SimpleNamespace()
    f._update_rooms_hint = lambda: None
    f._room_cards = [("卧室", ["d1"], c)]
    f._devs = [{"did": "d1", "room": "卧室", "isOnline": True}]
    AG.App._update_room_counts(f)
    check(c.calls == [(1, 1)], "first room count update sets card counts")
    AG.App._update_room_counts(f)
    check(c.calls == [(1, 1)], "unchanged room counts skip repeated set_counts/_fit")
    f._devs[0]["isOnline"] = False
    AG.App._update_room_counts(f)
    check(c.calls == [(1, 1), (1, 0)], "online change still updates room counts")


def test_view_devs_cache_and_filter_invalidation():
    f = object.__new__(AG.App)
    f._devs = [
        {"did": "a", "name": "灯", "model": "yeelight.light",
         "spec_type": "light", "isOnline": True},
        {"did": "b", "name": "空调", "model": "xiaomi.aircondition",
         "spec_type": "ac", "isOnline": False},
    ]
    f.link_groups = []
    f._bucket_filter = None
    f._kind_dids = None
    f._room_filter = None
    f._room_chip = ""
    f._online_only = False
    f._room_map = {}
    v1 = AG.App._view_devs(f)
    v2 = AG.App._view_devs(f)
    check(len(v1) == 2 and v1 == v2 and v1 is not v2,
          "cached view returns a copied list without recomputing")
    f._online_only = True
    v3 = AG.App._view_devs(f)
    check(len(v3) == 1 and v3[0]["did"] == "a",
          "online-only filter change invalidates the view cache immediately")
    f._devs[0]["isOnline"] = False
    f._devs[1]["isOnline"] = True
    v4 = AG.App._view_devs(f)
    check(len(v4) == 1 and v4[0]["did"] == "b",
          "in-place device online update invalidates view cache (not stale by id)")


def test_expand_starts_from_first_page():
    from PySide6.QtTest import QTest
    its = [{"kind": "device", "key": "p%d" % i, "name": "设备%d" % i,
            "on": False, "online": True, "control": "power",
            "props": {}, "caps": {"has_power": True}, "ranges": {}, "choices": {}}
           for i in range(6)]
    w = DW.DesktopWidget(its)
    w._autohide = False
    w.show(); QTest.qWait(100)
    w._page = 1
    w._expand_to(False); QTest.qWait(260)
    check(w._page == 0 and len(w.tile_rects()) == 5,
          "every fresh expansion resets to page 1 instead of keeping stale page")
    w.close(); w.deleteLater(); app.processEvents()


def test_click_during_expand_animation_settles_full_size_then_collapses():
    """展开动画中途点设备：不能停在3个tile的半截 + _expanding残留让鼠标移开永不收。"""
    from PySide6.QtTest import QTest
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent, QPointF, Qt
    its = [{"kind": "device", "key": "t%d" % i, "name": "设备%d" % i,
            "on": False, "online": True, "control": "power",
            "props": {}, "caps": {"has_power": True}, "ranges": {}, "choices": {}}
           for i in range(6)]
    w = DW.DesktopWidget(its)
    w._autohide = True
    w._cursor_inside = lambda: True
    w.show(); QTest.qWait(100)
    w._expand_to(False); QTest.qWait(70)
    check(w._expanding and w.width() < 884,
          "expansion animation is mid-flight before the click")
    ev = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(50, 20),
                     Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier)
    w.mousePressEvent(ev)
    check(not w._expanding and w.width() == 884,
          "click during expand settles animation to full 5-tile width (not 3 truncated)")
    w._press_pos = None; w._drag_from = None
    w._cursor_inside = lambda: False
    w.leaveEvent(QEvent(QEvent.Type.Leave)); QTest.qWait(650)
    check(w._collapsed and not w._edge_bar and w.width() == w.ORB,
          "after mid-expand click, mouse leave still collapses the full panel to ball")
    w.close(); w.deleteLater(); app.processEvents()


def test_type_page_reuses_cards_when_counts_unchanged():
    from type_page import TypePage
    tp = TypePage()
    devs = [{"category": "灯", "bucket": "light"},
            {"category": "空调", "bucket": "ac"}]
    tp.set_devices(devs)
    first = list(tp._cards)
    check(len(first) == 2, "type page builds cards for two categories")
    tp.set_devices(list(reversed(devs)))
    check(len(tp._cards) == 2 and tp._cards[0] is first[0]
          and tp._cards[1] is first[1],
          "same category counts reuse TypeCard objects (no 10s rebuild/scroll reset)")
    tp.set_devices(devs + [{"category": "其他", "bucket": "other"}])
    check(len(tp._cards) == 3,
          "new category count still rebuilds the type page")
    tp.close(); tp.deleteLater(); app.processEvents()


def test_tools_status_skips_same_signature():
    from tools_page import ToolsPage
    tp = ToolsPage()
    tp.set_status(widget_visible=False, schedules=1, devices=3, online=2)
    tp._widget_status.setText("MARKER")
    tp.set_status(widget_visible=False, schedules=1, devices=3, online=2)
    check(tp._widget_status.text() == "MARKER",
          "unchanged tools status skips re-setting all switches/labels")
    tp.set_status(widget_visible=False, schedules=1, devices=4, online=2)
    check(tp._widget_status.text() != "MARKER",
          "tools status change still refreshes controls")
    tp.close(); tp.deleteLater(); app.processEvents()


def test_dashboard_event_cards_skip_unchanged_repaint():
    import dashboard_page as DP
    for cls in (DP.TrendCard, DP.EventsCard):
        c = cls()
        calls = []
        c.update = lambda _c=c, _calls=calls: _calls.append(1)
        ev = [{"ts": time.time(), "kind": "device", "title": "x"}]
        c.set_events(ev)
        n = len(calls)
        c.set_events([dict(ev[0])])
        check(len(calls) == n, "%s skips repaint for identical event list" % cls.__name__)
        ev[0]["title"] = "changed"
        c.set_events(ev)
        check(len(calls) == n + 1, "%s repaints when events actually change" % cls.__name__)
        c.deleteLater()
    app.processEvents()


def test_dashboard_stat_cards_skip_same_value_repaint():
    import dashboard_page as DP
    s = DP.StatCard("x")
    s._no_anim = True
    s.set_value(5)
    calls = []
    s.update = lambda: calls.append(1)
    s.set_value(5)
    check(not calls, "unchanged StatCard value does not repaint")
    s.set_value(6)
    check(bool(calls), "changed StatCard value repaints")
    a = DP.ActivityCard()
    a.set_value(3, 2)
    calls2 = []
    a.update = lambda: calls2.append(1)
    a.set_value(3, 2)
    check(not calls2, "unchanged ActivityCard value does not repaint")
    a.set_value(4, 2)
    check(bool(calls2), "changed ActivityCard value repaints")
    a.deleteLater(); s.deleteLater(); app.processEvents()


def test_dashboard_humidity_energy_skip_same_value_repaint():
    import dashboard_page as DP
    h = DP.HumidityCard()
    h.set_value(55, [{"name": "a", "hum": 55}])
    calls = []
    h.update = lambda: calls.append(1)
    h.set_value(55, [{"name": "a", "hum": 55}])
    check(not calls, "unchanged HumidityCard value/sensors do not repaint")
    h.set_value(56, [{"name": "a", "hum": 55}])
    check(bool(calls), "changed HumidityCard value repaints")
    e = DP.EnergyCard()
    top = [{"name": "灯", "watt": 12}]
    e.set_value(watt=12, energy=1.5, top=top)
    calls2 = []
    e.update = lambda: calls2.append(1)
    e.set_value(watt=12, energy=1.5, top=[{"name": "灯", "watt": 12}])
    check(not calls2, "unchanged EnergyCard water/energy/top do not repaint")
    e.set_value(watt=12, energy=1.5, top=[{"name": "灯", "watt": 13}])
    check(bool(calls2), "changed EnergyCard top repaints")
    t = DP.TempCard()
    t._no_anim = True
    t.set_value(25.0, [{"name": "a", "temp": 25.0}])
    t.update = lambda: calls2.append(1)
    n = len(calls2)
    t.set_value(25.0, [{"name": "a", "temp": 24.0}])
    check(len(calls2) == n + 1,
          "TempCard repaints sensor detail change even when average temperature is same")
    t.deleteLater()
    h.deleteLater(); e.deleteLater(); app.processEvents()


def test_grid_env_status_skips_same_text():
    import grid_ui as G
    p = G.GridPage("设备", "pageDevices")
    p.set_env_status("25.3°  ·  54%  ·  在线 80%")
    calls = []
    p._apply_header_density = lambda: calls.append(1)
    p.set_env_status("25.3°  ·  54%  ·  在线 80%")
    check(not calls, "unchanged env status text skips header density reflow")
    p.set_env_status("26.0°  ·  54%  ·  在线 80%")
    check(bool(calls), "changed env status text reflows header")
    calls.clear()
    p.set_room_label("卧室"); p.set_room_label("卧室")
    check(len(calls) == 1,
          "unchanged room filter label skips repeated header reflow")
    p.set_type_filter("灯")
    p.hint.setText("MARKER")
    p.set_type_filter("灯")
    check(p.hint.text() == "MARKER",
          "unchanged type filter label skips repeated hint update")
    p.set_type_filter("空调")
    check(p.hint.text() != "MARKER", "changed type filter label updates hint")
    p.set_type_filter("灯")
    p.set_room_label("卧室")
    p.set_type_filter("灯")
    check(p.hint.text().startswith("类型：灯"),
          "switching type->room->same type still restores the type hint")
    p.close(); p.deleteLater(); app.processEvents()


def test_frozen_autostart_command_has_no_script_path():
    import sys as _sys
    sentinel = object()
    old_frozen = getattr(_sys, "frozen", sentinel)
    old_exe = _sys.executable
    try:
        _sys.frozen = True
        _sys.executable = r"C:\Program Files\嘉米 智控\嘉米智控.exe"
        f = object.__new__(AG.App)
        cmd = AG.App._autostart_command(f)
        check(cmd == '"C:\\Program Files\\嘉米 智控\\嘉米智控.exe"',
              "frozen autostart command is only the quoted exe, no script path")
    finally:
        _sys.executable = old_exe
        if old_frozen is sentinel:
            del _sys.frozen
        else:
            _sys.frozen = old_frozen


def test_flowlight_smooth_time_based_sweep():
    from PySide6.QtTest import QTest
    import grid_ui as G
    orig = G.FlowLight.isActiveWindow
    G.FlowLight.isActiveWindow = lambda self: True
    try:
        fl = G.FlowLight(); fl.resize(800, 4); fl._on = True; fl.show()
        fl._duration_s = 0.35
        fl.pulse(); QTest.qWait(80)
        check(fl._timer.interval() == 16 and 0.1 < fl._phase < 0.5,
              "FlowLight sweeps at ~60fps by elapsed time, not 120ms jumps")
        QTest.qWait(400)
        check(not fl._timer.isActive() and fl._phase == 0.0,
              "FlowLight stops after exactly one smooth pass")
        fl.close()
    finally:
        G.FlowLight.isActiveWindow = orig
    app.processEvents()


def main():
    from grid_ui import FlowLight
    import types
    from PySide6.QtTest import QTest as _QTFlow

    class _ActiveWin:
        def isVisible(self): return True
        def isMinimized(self): return False
        def isActiveWindow(self): return True

    class _TestFlow(FlowLight):
        def window(self): return _ActiveWin()

    fl = _TestFlow(None)
    fl.resize(500, 4)
    fl._on = True
    fl.show()
    _QTFlow.qWait(20)
    fl.pulse()
    check(fl._timer.isActive() and fl._timer.interval() == 16,
          "FlowLight pulses at ~60fps after being enabled/switched")
    fl._phase = 0.99
    fl._last_tick = time.monotonic() - 1.0
    fl._tick()
    check(not fl._timer.isActive() and fl._phase == 0.0,
          "FlowLight stops its timer after one sweep instead of 20fps forever")
    fl.pulse()
    check(fl._timer.isActive(), "FlowLight can be re-armed by another page switch")
    fl.hide()
    _QTFlow.qWait(20)
    check(not fl._timer.isActive(), "hiding FlowLight stops its timer")
    fl.deleteLater()
    app.processEvents()

    # 回归测试只能操作内存/临时配置，绝不能改用户的真实配置。这里加一道保险：
    # 内容有变化就恢复并让测试失败（防止某次漏恢复 patched load_cfg 又写回空配置）。
    try:
        _cfg_before = A.CFG_PATH.read_bytes() if A.CFG_PATH.exists() else None
    except Exception:
        _cfg_before = None
    for fn in (test_widget_visibility, test_widget_hide_persists,
               test_widget_customization, test_widget_color_temp,
               test_drawer_scrolls_long_body, test_scheduler_target_sync,
               test_observation_enriched, test_page_crossfade,
               test_header_density, test_secondary_dialogs_construct,
               test_app_lock_buttons, test_tools_widget_status,
               test_zoom_persistence, test_zoom_config_roundtrip,
               test_device_float_config_roundtrip,
               test_personalization_keys_persist,
               test_empty_config_recovers_backup,
               test_about_entry_and_version,
               test_brand_icons_use_new_tile,
               test_widget_controls_wired,
               test_widget_tile_click_routes,
               test_widget_enum_brightness, test_widget_enum_rows,
               test_widget_details_more_button,
               test_widget_details_set_item_does_not_emit,
               test_widget_fan_command_handler,
               test_legacy_shiftq_hotkey_is_removed,
               test_widget_edge_bar_behavior,
               test_widget_refresh_keeps_count_and_vertical_footer,
               test_on_values_filters_all_recent_on_aliases,
               test_dashboard_motion_toggle_stops_tick,
               test_worker_devices_fingerprint_dedup,
               test_device_catalog_match_cache,
               test_room_mode_skips_unchanged_cards,
               test_startup_widget_waits_for_devices,
               test_widget_cursor_fallback_collapse,
               test_room_counts_skip_unchanged,
               test_view_devs_cache_and_filter_invalidation,
               test_expand_starts_from_first_page,
               test_click_during_expand_animation_settles_full_size_then_collapses,
               test_type_page_reuses_cards_when_counts_unchanged,
               test_tools_status_skips_same_signature,
               test_dashboard_event_cards_skip_unchanged_repaint,
               test_dashboard_stat_cards_skip_same_value_repaint,
               test_dashboard_humidity_energy_skip_same_value_repaint,
               test_grid_env_status_skips_same_text,
               test_frozen_autostart_command_has_no_script_path,
               test_flowlight_smooth_time_based_sweep):
        fn()
    try:
        _cfg_after = A.CFG_PATH.read_bytes() if A.CFG_PATH.exists() else None
    except Exception:
        _cfg_after = None
    if _cfg_after != _cfg_before:
        try:
            if _cfg_before is None:
                A.CFG_PATH.unlink(missing_ok=True)
            else:
                A.CFG_PATH.write_bytes(_cfg_before)
        finally:
            check(False, "regression tests must not modify real user config")
    print("ALL UI REGRESSION FIXTURES PASSED")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("FAIL", type(exc).__name__, exc)
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
