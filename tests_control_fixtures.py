# -*- coding: utf-8 -*-
"""嘉米智控控制层回归夹具（不访问真实设备）。

运行：
    python tests_control_fixtures.py
"""
import contextlib
import sys

import api
import device_spec as S
import policy


class Prop:
    def __init__(self, desc="", values=None, rng=None):
        self.desc = desc
        self.value_list = list(values or [])
        self.range = rng


class Device:
    def __init__(self, props, model="unknown.x"):
        self.prop_list = props
        self.model = model
        self.name = "fixture"
        self.spec_type = ""
        self.calls = []

    def set(self, prop, value):
        self.calls.append((prop, value))


class FakeController(api.Controller):
    def __init__(self, dev):
        self._dev = dev
        self._write_locks = {}
        self.devices = []

    def dev(self, did):
        return self._dev

    def _write_lock(self, did):
        return contextlib.nullcontext()



def check(cond, name):
    if not cond:
        raise AssertionError(name)
    print("PASS", name)


def main():
    check(S.as_bool({}) is False and S.as_bool([]) is False
          and S.as_bool([1]) is False, "container booleans false")

    check(S.valid_temp(True) is None and S.valid_hum(False) is None
          and S.valid_power(True) is None, "bool telemetry rejected")
    check(S.valid_pct(float("inf")) is None
          and S.valid_temp(float("-inf")) is None
          and S.valid_hum(float("nan")) is None,
          "non-finite telemetry rejected")

    # 1. 未知设备：没有真实属性 -> 只读
    c = S.safe_parse({"did": "a", "model": "unknown.a", "name": "a"}, None)
    check(c.is_readonly and not c.has_power, "unknown/no-props readonly")

    # 2. 未知设备 + 真实 on -> 可控
    c = S.safe_parse({"did": "b", "model": "unknown.b", "name": "b"},
                     {"on": Prop()})
    check(c.has_power and c.power_keys == ["on"], "unknown/real-on controllable")

    # 3. 伪 on-N：童锁/指示灯 -> 只读
    for desc in ("童锁", "指示灯", "倒计时", "开关次数"):
        c = S.safe_parse({"did": "c", "model": "unknown.c", "name": "c"},
                         {"on-2": Prop(desc)})
        check(not c.has_power and c.is_readonly, "fake on-2 %s readonly" % desc)

    # 4. 真实 on-N -> 可控
    c = S.safe_parse({"did": "d", "model": "unknown.d", "name": "d"},
                     {"on-4": Prop("左键开关")})
    check(c.has_power and c.power_keys == ["on-4"], "real on-4 controllable")

    # 5. Controller 短键 -> 真实属性
    cases = (
        ("xiaomi.light.x", {"brightness-level": Prop()}, "brightness", 50,
         "brightness-level"),
        ("lumi.acpartner.mcn02", {"target_temperature": Prop()}, "target-temp", 26,
         "target_temperature"),
        ("xiaomi.curtain.x", {"position": Prop()}, "target-position", 40,
         "position"),
        ("xiaomi.light.x", {"color_temperature": Prop()}, "color-temperature", 5000,
         "color_temperature"),
        ("xiaomi.light.x", {"light-level": Prop()}, "brightness-level", 40,
         "light-level"),
        ("xiaomi.light.x", {"color_temperature": Prop()}, "color-temp", 4000,
         "color_temperature"),
        ("xiaomi.fan.x", {"on": Prop(), "fan_speed": Prop()}, "fan", 3,
         "fan_speed"),
        ("xiaomi.aircondition.m4", {"on": Prop(), "operation_mode": Prop()},
         "mode", 1, "operation_mode"),
    )
    for model, props, key, value, actual in cases:
        dev = Device(props, model)
        FakeController(dev).set("x", key, value)
        check(dev.calls == [(actual, value)], "%s %s -> %s" % (model, key, actual))

    # 6. 非窗帘 position 必须拒绝
    dev = Device({"position": Prop(), "on": Prop()}, "roborock.vacuum.x")
    try:
        FakeController(dev).set("x", "position", 40)
    except policy.PolicyError:
        check(dev.calls == [], "vacuum position rejected")
    else:
        raise AssertionError("vacuum position should be rejected")

    # 6b. 晾衣架 target-position 允许（bucket=switch，不是窗帘）
    dev = Device({"on": Prop(), "target-position": Prop()}, "mijia.dryer.v1")
    FakeController(dev).set("x", "target-position", 40)
    check(dev.calls == [("target-position", 40)], "dryer position allowed")

    # 6c. 晾衣架只暴露 position 也能控
    dev = Device({"position": Prop()}, "mijia.dryer.v1")
    FakeController(dev).set("x", "position", 40)
    check(dev.calls == [("position", 40)], "dryer bare position allowed")

    # 6d. 晾衣架场景里的旧键 position -> 真实 target-position
    dev = Device({"target-position": Prop()}, "mijia.dryer.v1")
    FakeController(dev).set("x", "position", 40)
    check(dev.calls == [("target-position", 40)], "dryer position alias")

    # 6e. 扫地机不参与 position 别名
    dev = Device({"position": Prop()}, "roborock.vacuum.x")
    try:
        FakeController(dev).set("x", "target-position", 40)
    except policy.PolicyError:
        check(dev.calls == [], "vacuum position alias rejected")
    else:
        raise AssertionError("vacuum alias should be rejected")

    # 6f. 旧场景 "on"/"off" 字符串归一成 bool
    dev = Device({"on": Prop()}, "xiaomi.light.x")
    FakeController(dev).set("x", "on", "on")
    check(dev.calls == [("on", True)], "string on -> bool")
    dev = Device({"on": Prop()}, "xiaomi.light.x")
    FakeController(dev).set("x", "on", "off")
    check(dev.calls == [("on", False)], "string off -> bool")
    dev = Device({"on": Prop()}, "xiaomi.light.x")
    try:
        FakeController(dev).set("x", "on", "banana")
    except policy.PolicyError:
        check(dev.calls == [], "invalid on value rejected")
    else:
        raise AssertionError("invalid on value should be rejected")

    # 6g. 数字字符串归一
    dev = Device({"brightness": Prop()}, "xiaomi.light.x")
    FakeController(dev).set("x", "brightness", "50")
    check(dev.calls == [("brightness", 50)], "string brightness -> int")
    dev = Device({"target-temperature": Prop()}, "xiaomi.aircondition.m4")
    FakeController(dev).set("x", "target-temperature", "23.5")
    check(dev.calls == [("target-temperature", 23.5)], "string temp -> float")

    # 6h. mode 必须落在设备 value_list 内
    dev = Device({"on": Prop(), "operation_mode": Prop(values=[0, 1, 2])},
                 "xiaomi.aircondition.m4")
    FakeController(dev).set("x", "mode", 1)
    check(dev.calls == [("operation_mode", 1)], "valid mode allowed")
    dev = Device({"on": Prop(), "operation_mode": Prop(values=[0, 1, 2])},
                 "xiaomi.aircondition.m4")
    try:
        FakeController(dev).set("x", "mode", 9)
    except policy.PolicyError:
        check(dev.calls == [], "invalid mode rejected")
    else:
        raise AssertionError("invalid mode should be rejected")

    # 6i. 开合类 0 夹到设备下限
    dev = Device({"on": Prop(), "position": Prop(rng=(1, 100))},
                 "mijia.dryer.v1")
    FakeController(dev).set("x", "position", 0)
    check(dev.calls == [("position", 1)], "position clamped to min")
    dev = Device({"on": Prop(), "position": Prop(rng=(1, 100, 10))},
                 "mijia.dryer.v1")
    FakeController(dev).set("x", "position", 0)
    check(dev.calls == [("position", 1)], "position clamped before step check")

    # 6j. value_list 是 1.0/2.0 时，int 1 也要能匹配
    dev = Device({"on": Prop(), "operation_mode": Prop(values=[1.0, 2.0])},
                 "xiaomi.aircondition.m4")
    FakeController(dev).set("x", "mode", 1)
    check(dev.calls == [("operation_mode", 1)],
          "float mode list accepts int")

    # 6k. NaN 位置必须拒绝，不能被夹到上限
    dev = Device({"on": Prop(), "position": Prop(rng=(0, 100))},
                 "mijia.dryer.v1")
    try:
        FakeController(dev).set("x", "position", float("nan"))
    except policy.PolicyError:
        check(dev.calls == [], "nan position rejected")
    else:
        raise AssertionError("nan position should be rejected")

    # 6l. 开合步长 10% 时 37 就近吸附到 40
    dev = Device({"on": Prop(), "position": Prop(rng=(0, 100, 10))},
                 "mijia.dryer.v1")
    FakeController(dev).set("x", "position", 37)
    check(dev.calls == [("position", 40)], "position snapped to step")

    # 6m. 亮度步长 10% 时同样就近吸附
    dev = Device({"on": Prop(), "brightness": Prop(rng=(0, 100, 10))},
                 "xiaomi.light.x")
    FakeController(dev).set("x", "brightness", 37)
    check(dev.calls == [("brightness", 40)], "brightness snapped to step")

    # 6n. 温度 0.5 步长 / 色温 100K 步长吸附
    dev = Device({"on": Prop(),
                  "target_temperature": Prop(rng=(16, 30, 0.5))},
                 "xiaomi.aircondition.m4")
    FakeController(dev).set("x", "target-temperature", 23.5)
    check(dev.calls == [("target_temperature", 23.5)],
          "temperature half step accepted")
    try:
        FakeController(dev).set("x", "target-temperature", 23.3)
    except policy.PolicyError:
        check(dev.calls == [("target_temperature", 23.5)],
              "temperature off-step rejected")
    else:
        raise AssertionError("temperature off-step should be rejected")
    dev = Device({"on": Prop(),
                  "color_temperature": Prop(rng=(2700, 6500, 100))},
                 "xiaomi.light.x")
    FakeController(dev).set("x", "color-temperature", 3755)
    check(dev.calls == [("color_temperature", 3800)],
          "color temperature snapped to 100K")

    # 7. read_batch 短键 -> 真实属性
    class _Prop:
        def __init__(self, siid, piid):
            self.method = {"siid": siid, "piid": piid}
            self.desc = ""
            self.value_list = []
    class _ReadDev(Device):
        def get(self, prop):
            return {"brightness-level": 50, "color_temperature": 4000}.get(prop)
    class _ReadAPI:
        def get_devices_prop(self, params):
            return [{"siid": p["siid"], "piid": p["piid"], "code": 0, "value": 50}
                    for p in params]
    rd = _ReadDev({"brightness-level": _Prop(2, 1),
                   "color_temperature": _Prop(2, 2)})
    fc = FakeController(rd)
    fc.api = _ReadAPI()
    got = fc.read_batch("x", ["brightness", "color-temperature"])
    check(got == {"brightness": 50, "color-temperature": 50},
          "read_batch short aliases")

    # 8. Controller 直接写 fake on-2 必须拒绝；真实 on-2 仍可写
    dev = Device({"on-2": Prop("童锁")})
    try:
        FakeController(dev).set("x", "on-2", True)
    except policy.PolicyError:
        check(dev.calls == [], "controller fake on-2 rejected")
    else:
        raise AssertionError("fake on-2 should be rejected")
    dev = Device({"on-2": Prop("开关")})
    FakeController(dev).set("x", "on-2", True)
    check(dev.calls == [("on-2", True)], "controller real on-2 allowed")

    # 9. NaN/Inf 不能绕过范围检查
    _caps = S.safe_parse({"did": "e", "model": "xiaomi.light.x", "name": "e"},
                         {"brightness": Prop()})
    for _bad in (float("nan"), float("inf"), float("-inf")):
        try:
            policy.check_write({}, _caps, "brightness", _bad)
        except policy.PolicyError:
            pass
        else:
            raise AssertionError("non-finite brightness should be rejected")
    check(True, "non-finite brightness rejected")

    # 10. 数值属性不能传 None
    _caps0 = S.safe_parse({"did": "e2", "model": "xiaomi.light.x", "name": "e2"},
                          {"brightness": Prop()})
    try:
        policy.check_write({}, _caps0, "brightness", None)
    except policy.PolicyError:
        check(True, "none numeric rejected")
    else:
        raise AssertionError("brightness None should be rejected")

    # 11. 布尔值不能冒充亮度/温度数值
    _caps2 = S.safe_parse({"did": "f", "model": "xiaomi.light.x", "name": "f"},
                          {"brightness": Prop()})
    for _bad in (True, False):
        try:
            policy.check_write({}, _caps2, "brightness", _bad)
        except policy.PolicyError:
            pass
        else:
            raise AssertionError("bool brightness should be rejected")
    check(True, "bool numeric rejected")

    # 12. Controller.dev 设备列表快照不重复拉列表
    import api as _api
    class _RealAPI:
        def __init__(self): self.calls = 0
        def get_devices_list(self):
            self.calls += 1
            return [{"did": "seed", "model": "unknown.x"}]
    class _SeedDev:
        def __init__(self, real_api, did=None):
            self.did = did
            real_api.get_devices_list()
    _old_dev = _api.mijiaDevice
    _api.mijiaDevice = _SeedDev
    try:
        _real = _RealAPI()
        _ctrl = _api.Controller(_real)
        _ctrl.seed_devices([{"did": "seed", "model": "unknown.x"}])
        _ctrl.dev("seed")
        check(_real.calls == 0, "controller dev list snapshot")
    finally:
        _api.mijiaDevice = _old_dev

    # 13. Worker 快照同样避免重复列表请求
    import worker as _worker
    import mijiaAPI as _mijia
    class _WorkerReal:
        def __init__(self): self.calls = 0
        def get_devices_list(self):
            self.calls += 1
            return [{"did": "wseed", "model": "unknown.x"}]
    class _WorkerDev:
        def __init__(self, real_api, did=None):
            self.did = did
            self.model = "unknown.x"
            self.prop_list = {}
            real_api.get_devices_list()
    _old_factory = _mijia.mijiaDevice
    _mijia.mijiaDevice = _WorkerDev
    try:
        _wr = _WorkerReal()
        _ds = _worker.DataService.__new__(_worker.DataService)
        _ds.DEVS = {}
        _ds.api = _wr
        _ds._dev_list_snapshot = [{"did": "wseed", "model": "unknown.x"}]
        _ds._dev("wseed")
        check(_wr.calls == 0, "worker dev list snapshot")
    finally:
        _mijia.mijiaDevice = _old_factory

    # 14. 真实设备 range 优先
    dev = Device({"on": Prop(rng=[0, 1]),
                  "target_temperature": Prop(rng=[16, 30])},
                 "xiaomi.aircondition.m4")
    for _v, _ok in ((15, False), (16, True), (26, True), (30, True), (31, False)):
        dev.calls = []
        try:
            FakeController(dev).set("x", "target-temperature", _v)
            _passed = True
        except policy.PolicyError:
            _passed = False
        check(_passed == _ok and (not _ok or dev.calls == [("target_temperature", _v)]),
              "device range %s" % _v)

    # 15. 设备步长
    dev = Device({"on": Prop(rng=[0, 1]),
                  "target_temperature": Prop(rng=[16, 30, 2])},
                 "xiaomi.aircondition.m4")
    for _v, _ok in ((17, False), (18, True)):
        dev.calls = []
        try:
            FakeController(dev).set("x", "target-temperature", _v)
            _passed = True
        except policy.PolicyError:
            _passed = False
        check(_passed == _ok, "device step %s" % _v)

    # 16. 热水器/烤箱类目标温度允许到 250，但设备自身范围仍优先
    _tcaps = S.safe_parse({"did": "t", "model": "lumi.acpartner.mcn02", "name": "t"},
                          {"target_temperature": Prop()})
    check(policy.check_write({}, _tcaps, "target-temp", 150) is True,
          "target temp 150 allowed")
    try:
        policy.check_write({}, _tcaps, "target-temp", 251)
    except policy.PolicyError:
        check(True, "target temp 251 rejected")
    else:
        raise AssertionError("target temp 251 should be rejected")

    # 17. 策略数值范围
    try:
        policy.check_write({}, S.safe_parse(
            {"did": "e", "model": "xiaomi.light.x", "name": "e"},
            {"brightness": Prop()}), "brightness", 101)
    except policy.PolicyError:
        print("PASS brightness range rejected")
    else:
        raise AssertionError("brightness 101 should be rejected")

    # 18. 挂件位置必须是 [x, y]，不能被归一化过滤成 []
    pos = api._normalize_cfg({"widget_pos": [123, 456]})["widget_pos"]
    if pos != [123, 456]:
        raise AssertionError("widget_pos [x, y] was filtered")
    bad = api._normalize_cfg({"widget_pos": [{"x": 1}]})["widget_pos"]
    if bad != []:
        raise AssertionError("malformed widget_pos should be empty")
    print("PASS widget position survives config normalize")

    # 19. 悬浮小部件记录要清洗坏坐标，不能一条坏记录拖垮整组恢复
    _fl = api._normalize_cfg({"desktop_floats": [
        {"variant": "clock", "x": "10", "y": 20},
        {"variant": "bad", "x": "oops", "y": 2},
        {"x": None},
    ]})["desktop_floats"]
    if _fl != [{"variant": "digital", "x": 10, "y": 20}]:
        raise AssertionError("bad desktop_floats not normalized: %r" % (_fl,))
    print("PASS desktop floats normalize")

    print("ALL CONTROL FIXTURES PASSED")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("FAIL", type(exc).__name__, exc)
        sys.exit(1)
