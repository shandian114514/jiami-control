# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 后台任务与数据服务（防崩/防卡死版 v2）

修复要点：单例信号总线（信号对象挂在服务上、进程级强引用），任务只带回 job id，
          彻底避免 QRunnable 被线程池回收导致 "Signal source has been deleted"。
其余不变：网络全在 QThreadPool；结果经 Signal 回主线程；串行锁；is_refreshing 防堆积。
"""
import logging
import json
import threading
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

log = logging.getLogger("worker")

# 断网/账号服务器不可达时，10 秒一次的轮询会把同一份 traceback 写爆日志
# （实测 45k 行）。同类网络错误 60 秒只完整记一次，其余降为 debug。
_NET_LOG_LOCK = threading.Lock()
_NET_LOG_LAST = [0.0]
_NET_ERR_NAMES = (
    "ConnectionError", "MaxRetryError", "NameResolutionError",
    "ProtocolError", "NewConnectionError", "RemoteDisconnected",
)


def _is_network_error(exc):
    for cls in type(exc).__mro__:
        if cls.__name__ in _NET_ERR_NAMES:
            return True
    return False


def _log_job_error(jid, exc):
    if not _is_network_error(exc):
        log.exception("后台任务失败 jid=%s", jid)
        return
    now = time.monotonic()
    with _NET_LOG_LOCK:
        quiet = (now - _NET_LOG_LAST[0]) < 60.0
        if not quiet:
            _NET_LOG_LAST[0] = now
    if quiet:
        log.debug("后台任务失败（网络不可用，同类错误已抑制）jid=%s: %s", jid, exc)
    else:
        log.warning("后台任务失败（网络不可用，后续 60 秒同类错误不再重复）jid=%s: %s",
                    jid, exc)


# 真实属性表 -> 统一展示标签。只缓存“用户看得懂”的属性，避免把所有内部字段都拉回来。
_DISPLAY_MAP = {
    "temperature": "temp", "temperature-value": "temp", "temperature_value": "temp",
    "relative-humidity": "hum", "relative_humidity": "hum", "humidity": "hum",
    "battery": "battery", "battery-level": "battery", "battery_level": "battery",
    "battery-value": "battery", "battery_value": "battery",
    "brightness": "brightness", "color-temperature": "color_temp",
    "color_temperature": "color_temp", "target-position": "position",
    "target_position": "position", "electric-power": "watt",
    "electric_power": "watt", "power-consumption": "energy",
    "power_consumption": "energy", "volume": "volume", "mode": "mode",
    "fan-level": "fan", "fan_level": "fan", "fan-speed": "fan",
    "fan_speed": "fan", "target-temperature": "target_temp",
    "target_temperature": "target_temp", "filter-life": "filter_life",
    "filter_life": "filter_life", "water-level": "water_level",
    "water_level": "water_level", "remaining": "remaining",
    "used-time": "used_time", "used_time": "used_time",
    "weight": "weight", "heart-rate": "heart_rate", "heart_rate": "heart_rate",
    "steps": "steps", "distance": "distance", "body-fat": "body_fat",
    "body_fat": "body_fat", "heart-rate": "heart_rate",
    "heart_rate": "heart_rate", "pm25": "pm25", "pm10": "pm10",
    "co2": "co2", "tvoc": "tvoc", "illuminance": "illuminance", "lux": "lux",
    "lock": "lock_state", "lock-state": "lock_state", "lock_state": "lock_state",
    "door-state": "lock_state", "door_state": "lock_state",
}


class _Signals(QObject):
    """唯一信号源：payload = (job_id, ok, result_or_error)"""
    done = Signal(object)


class Job(QRunnable):
    def __init__(self, fn, sig, jid, deadline=None):
        super().__init__()
        self.fn = fn
        self.sig = sig
        self.jid = jid
        self.deadline = deadline
        self.setAutoDelete(False)

    def run(self):
        # 排队期间已经超时的控制任务不要再执行，避免“界面超时但命令晚到”。
        if self.deadline is not None and time.monotonic() > self.deadline:
            try:
                self.sig.done.emit((self.jid, False, "任务排队超时，已取消执行"))
            except RuntimeError:
                pass
            return
        try:
            result = self.fn()
        except Exception as e:
            _log_job_error(self.jid, e)
            try:
                self.sig.done.emit((self.jid, False, str(e)))
            except RuntimeError:
                pass
        else:
            try:
                self.sig.done.emit((self.jid, True, result))
            except RuntimeError:
                pass


class DataService(QObject):
    devicesReady = Signal(list)
    specsReady = Signal()
    valuesReady = Signal(dict)
    busyChanged = Signal(bool)
    error = Signal(str)
    actionDone = Signal(str, str, str)      # (did, name, text)
    actionFailed = Signal(str, str, str)    # (did, name, msg)

    def __init__(self, api, ctrl, parent=None):
        super().__init__(parent)
        self.api = api
        self.ctrl = ctrl
        self.pool = QThreadPool.globalInstance()
        self.lock = threading.Lock()
        self.is_refreshing = False
        self.PROPS = {}
        self.PROPS_MODEL = {}      # model -> props 映射（同型号共享，省网络）
        self.SPEC_CACHE = self._load_spec_cache()   # model -> {唯一键:[siid,piid]}
        self._RAW = {}                             # did -> 原始 spec {key:[siid,piid]}
        self.DEVS = {}
        self._devices_fp = None
        self._prop_fail = {}
        self._jobs = {}
        self._jid = 0
        self._sig = _Signals(self)          # 与 DataService 同生命周期
        self._sig.done.connect(self._dispatch)

    def _emit(self, sig, *args):
        """安全发射：对象已销毁时静默丢弃，避免 Signal source has been deleted"""
        try:
            sig.emit(*args)
            return True
        except RuntimeError:
            return False

    # ---------- 调度 ----------
    def _submit(self, fn, on_ok, on_err, timeout=0.0):
        self._jid += 1
        jid = self._jid
        self._jobs[jid] = (on_ok, on_err)
        _deadline = time.monotonic() + float(timeout) if timeout and timeout > 0 else None
        self.pool.start(Job(fn, self._sig, jid, _deadline))
        if timeout and timeout > 0:
            QTimer.singleShot(int(timeout * 1000), lambda j=jid: self._timeout_job(j))

    def _timeout_job(self, jid):
        pair = self._jobs.pop(jid, None)
        if pair is not None:
            try:
                pair[1]("操作超时，请稍后刷新确认")
            except Exception:
                log.exception("处理控制超时回调失败")

    def _dispatch(self, payload):
        jid, ok, data = payload
        pair = self._jobs.pop(jid, None)
        if pair is None:
            return
        on_ok, on_err = pair
        try:
            (on_ok if ok else on_err)(data)
        except Exception:
            log.exception("回调执行失败 jid=%s", jid)

    # ---------- 设备属性 ----------
    def _dev(self, did):
        from mijiaAPI import mijiaDevice
        dev = self.DEVS.get(did)
        if dev is None:
            # 刷新期间已经有完整设备列表快照；mijiaDevice 构造会再调一次
            # get_devices_list，39 台设备就是 39 次多余网络往返。
            api = self.api
            snap = getattr(self, "_dev_list_snapshot", None)
            if snap:
                class _SnapAPI:
                    def __init__(self, real):
                        self._real = real
                    def get_devices_list(self):
                        return snap
                    def __getattr__(self, name):
                        return getattr(self._real, name)
                api = _SnapAPI(self.api)
            try:
                dev = mijiaDevice(api, did=did)
            except Exception:
                if api is not self.api:
                    dev = mijiaDevice(self.api, did=did)
                else:
                    raise
            self.DEVS[did] = dev
        return dev

    def _spec_path(self):
        import os
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "JiaMiControl", "spec_cache.json")

    def _load_spec_cache(self):
        """同型号 spec 落盘：第二次启动不再逐台建 device（首屏更快）"""
        import json
        try:
            with open(self._spec_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return {str(k): v for k, v in data.items() if isinstance(v, dict)}
        except Exception:
            pass
        return {}

    def _save_spec_cache(self):
        import json, os
        try:
            os.makedirs(os.path.dirname(self._spec_path()), exist_ok=True)
            with open(self._spec_path(), "w", encoding="utf-8") as f:
                json.dump(self.SPEC_CACHE, f, ensure_ascii=False)
        except Exception:
            log.debug("spec 缓存写入失败")

    def _props_from_cache(self, model, did):
        """把磁盘缓存转成运行时映射（补上 did）"""
        try:
            raw = self.SPEC_CACHE.get(model)
            if not raw:
                return None
            out = {}
            for tag, v in raw.items():
                if isinstance(v, (list, tuple)) and len(v) == 2:
                    out[tag] = {"did": did, "siid": v[0], "piid": v[1]}
                elif isinstance(v, dict) and "siid" in v and "piid" in v:
                    out[tag] = {"did": did, "siid": v["siid"], "piid": v["piid"]}
            return out or None
        except Exception:
            return None

    def _props(self, d):
        import api as A
        did = d["did"]
        if self._prop_fail.get(did, 0) > time.time():
            return None
        try:
            dev = self._dev(did)
        except Exception:
            log.warning("规格获取失败: %s", d.get("name"))
            self._prop_fail[did] = time.time() + 600
            return None
        pl = dev.prop_list
        if not isinstance(pl, dict):
            log.warning("规格属性表格式异常: %s", d.get("name"))
            return {}
        raw = {}
        try:
            for _k, _v in pl.items():
                _m = getattr(_v, "method", None) or {}
                if "siid" in _m and "piid" in _m:
                    raw[_k] = [_m["siid"], _m["piid"]]
            self._RAW[dev.did] = raw
        except Exception:
            pass
        m = {}

        def put(tag, key):
            # 不同品牌/固件的 prop_list 结构并不完全一致；
            # 单个属性缺 method 不能让整台设备的能力表读取崩掉。
            try:
                p = pl.get(key)
                if p is None:
                    # 属性名分隔符不一致（color_temperature / color-temperature）
                    _kn = str(key).replace("_", "-").lower()
                    for _pk, _pv in pl.items():
                        if str(_pk).replace("_", "-").lower() == _kn:
                            p = _pv
                            break
                method = getattr(p, "method", None) or {}
                if isinstance(method, dict) and "siid" in method and "piid" in method:
                    m[tag] = {"did": dev.did, "siid": method["siid"],
                              "piid": method["piid"]}
            except Exception:
                log.debug("属性 %s 无有效 method，跳过", key, exc_info=True)

        try:
            b = A.bucket(d)
        except Exception:
            b = ""
        try:
            _controllable = A.is_controllable(d, pl)
        except Exception:
            _controllable = False
        if _controllable:
            put("on", "on")
            if "on" not in m:
                try:
                    k = A.first_on_key(pl)
                except Exception:
                    k = None
                if k:
                    put("on", k)
            # 多路开关每个按键都要有独立读数，否则面板里的分键永远是未知
            try:
                for _k in A.on_keys(pl):
                    if str(_k) != "on":
                        put(str(_k), str(_k))
            except Exception:
                pass
        if b == "ac":
            put("temp", "target-temperature")
            put("temp", "target_temperature")
            put("mode", "mode")                      # 完整缓存：模式
            put("fan", "fan-level")                  # 完整缓存：风速
            put("fan", "fan-speed")
            put("fan", "fan_speed")
            put("cur_temp", "temperature")           # 完整缓存：室内温度
        elif b == "light":
            put("brightness", "brightness")          # 完整缓存：亮度
            put("color_temp", "color-temperature")   # 完整缓存：色温
        elif b == "sensor":
            put("temp", "temperature")
            put("hum", "relative-humidity")
            if "hum" not in m:
                put("hum", "relative_humidity")
        elif b == "lock":
            # 门锁只读，但状态/电量仍需要读出来显示
            put("lock_state", "lock-state")
            put("lock_state", "lock_state")
            put("battery", "battery")
        elif b == "switch":
            put("watt", "electric-power")
            put("energy", "power-consumption")
        elif b == "curtain":
            put("position", "target-position")
            put("on", "on")
        # 任何未知品类：只要属性表里真的存在，就缓存对应能力，
        # 让挂件/总览/卡片显示真实的亮度、色温、开合、功率。
        for _tag, _key in (("temp", "temperature"),
                           ("temp", "temperature-value"),
                           ("temp", "temperature_value"),
                           ("hum", "relative-humidity"),
                           ("hum", "relative_humidity"),
                           ("hum", "humidity"),
                           ("brightness", "brightness"),
                           ("brightness", "brightness-level"),
                           ("brightness", "light-level"),
                           ("fan", "fan-level"),
                           ("fan", "fan-speed"),
                           ("fan", "fan_speed"),
                           ("target_temp", "target-temperature"),
                           ("target_temp", "target-temp"),
                           ("color_temp", "color-temperature"),
                           ("color_temp", "color-temp"),
                           ("color_temp", "color_temperature"),
                           ("position", "target-position"),
                           ("position", "target_position"),
                           ("position", "position"),
                           ("watt", "electric-power"),
                           ("watt", "electric_power"),
                           ("energy", "power-consumption"),
                           ("energy", "power_consumption")):
            if _tag not in m:
                put(_tag, _key)
        # 电量优先用百分比字段，避免 battery 本身是“电量充足”布尔值
        for _pref in ("battery-level", "battery_level", "battery-value",
                      "battery_value"):
            if _pref in pl:
                put("battery", _pref)
                break
        # 覆盖电量、档位、滤芯、水量等常见但非所有品类都有的展示属性。
        for _pk in pl:
            _tag = _DISPLAY_MAP.get(str(_pk).replace("_", "-").lower())
            if _tag and _tag not in m and _tag != "on":
                put(_tag, _pk)
        return m

    @staticmethod
    def _need_props(d):
        import api as A
        # 未知品类也要拉属性表，否则永远发现不了它的 on/亮度/开合能力。
        return A.bucket(d) in ("light", "switch", "sensor", "ac", "curtain",
                               "router", "speaker", "lock", "watch", "scale",
                               "other", "box")

    # ---------- 刷新 ----------
    def refresh(self):
        # 没令牌就别发请求：退登后残留的刷新会拿空凭据去调 API（KeyError: ssecurity）
        try:
            auth = getattr(self.api, "auth_data", {}) or {}
            if not str(auth.get("serviceToken") or "").strip():
                log.info("未登录，跳过本次刷新")
                return
        except Exception:
            pass
        if self.is_refreshing:
            return
        self.is_refreshing = True
        self._emit(self.busyChanged, True)
        self._submit(self._fetch, self._on_fetched, self._on_failed)

    def _device_list_changed(self, devs):
        """只在设备列表/在线状态等真的变化时返回 True。

        devicesReady 的重处理链在 App 主线程很重：排序、重载联动组、
        apply_view、总览、卡片交互……而多数 10 秒轮询的设备列表完全没变。
        """
        try:
            # 云端每次返回的设备顺序不固定；按 did 排序后再比，顺序变化不算变化。
            fp = json.dumps(sorted(devs, key=lambda d: str(d.get("did"))),
                            sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            fp = repr(devs)
        if fp == self._devices_fp:
            return False
        self._devices_fp = fp
        return True

    def _fetch(self):
        import time as _t
        _t0 = _t.time()
        _ta = _t.time()
        # 上一轮异常退出时不要把旧快照留给后续 _dev() 使用
        self._dev_list_snapshot = None
        with self.lock:
            devs = self.api.get_devices_list()
        # 异常/半成品条目不应拖垮整轮刷新
        devs = [d for d in (devs or [])
                if isinstance(d, dict) and str(d.get("did") or "").strip()]
        # 统一在线字段：不同接口用 isOnline / online，后续 UI 只认 isOnline
        for _d in devs:
            _v = _d.get("isOnline")
            if _v is None:
                _v = _d.get("online")
            if isinstance(_v, str):
                _v = _v.strip().lower() in ("1", "true", "yes", "online", "on")
            elif isinstance(_v, (int, float)) and not isinstance(_v, bool):
                _v = (_v == 1)
            _d["isOnline"] = bool(_v)
        log.debug("阶段 设备列表 %dms（%d 台）", int((_t.time()-_ta)*1000), len(devs))
        if self._device_list_changed(devs):
            self._emit(self.devicesReady, devs)
        self._dev_list_snapshot = devs

        keys, batch = [], []
        # 关键：锁只包住单次网络调用，绝不整段持有 —— 否则开关命令要等 39 台拉完
        for d in devs:
            if not self._need_props(d):
                continue
            m = self.PROPS.get(d["did"])
            if m is None:
                model = str(d.get("model") or "")
                m = None
                if model:
                    _base = self.PROPS_MODEL.get(model)
                    if _base:
                        # 型号缓存里的 did 是"首个设备"的，复用时要改回当前设备
                        m = {tag: dict(pm, did=d["did"])
                             for tag, pm in _base.items()
                             if isinstance(pm, dict) and "siid" in pm}
                        self.PROPS[d["did"]] = m
                if m is None and model and model in self.SPEC_CACHE:
                    # 磁盘缓存：模型 -> {tag: [siid, piid]}，这里补 did
                    rawmap = self.SPEC_CACHE.get(model) or {}
                    m = {tag: {"did": d["did"], "siid": v[0], "piid": v[1]}
                         for tag, v in rawmap.items()
                         if isinstance(v, (list, tuple)) and len(v) == 2}
                    self.PROPS_MODEL[model] = m
                if m is None:
                    with self.lock:             # 只锁这一次建 device 的网络
                        try:
                            m = self._props(d)
                        except Exception:
                            log.warning("读取属性表异常: %s", d.get("name"), exc_info=True)
                            m = None
                    if model:
                        # 无论有没有可用 tag 都写缓存：下次直接跳过网络
                        self.PROPS_MODEL[model] = m or {}
                        self.SPEC_CACHE[model] = {
                            tag: [p["siid"], p["piid"]]
                            for tag, p in (m or {}).items()
                            if isinstance(p, dict) and "siid" in p and "piid" in p}
                        log.debug("型号规格写入缓存 %s -> %d 项", model, len(m or {}))
                    if not m:
                        continue
                self.PROPS[d["did"]] = m

            for tag, param in m.items():
                keys.append((d["did"], tag, param["siid"], param["piid"]))
                batch.append(param)
        self._dev_list_snapshot = None
        log.debug("阶段 规格映射 %dms（%d 个属性）", int((_t.time()-_ta)*1000), len(batch))
        _tb = _t.time()
        with self.lock:                         # 批量读值只锁一次
            vals = self.api.get_devices_prop(batch) if batch else []
        log.debug("阶段 读值 %dms（%d 条返回）", int((_t.time()-_tb)*1000), len(vals or []))

        index = {}
        for item in (vals or []):
            if isinstance(item, dict) and item.get("code", 0) == 0:
                index[(item.get("did"), item.get("siid"), item.get("piid"))] = item.get("value")
        out = {}
        for did, tag, siid, piid in keys:
            if (did, siid, piid) not in index:
                continue
            v = index[(did, siid, piid)]
            _nt = str(tag).replace("_", "-")
            if tag == "on" or (_nt.startswith("on-") and _nt[3:].isdigit()):
                if not isinstance(v, (bool, int, float, str)):
                    continue
                if isinstance(v, str):
                    v = v.strip().lower() in ("1", "true", "on", "yes")
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    v = (v == 1)
                if v is None:
                    continue
            if tag in ("temp", "hum"):
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    continue
                try:
                    import device_spec as _S
                    if tag == "temp" and _S.valid_temp(v) is None:
                        continue
                    if tag == "hum" and _S.valid_hum(v) is None:
                        continue
                except Exception:
                    # 校验器异常时保守丢弃，避免把畸形值写进缓存
                    continue
            out.setdefault(did, {})[tag] = v
        try:
            self._save_spec_cache()
        except Exception:
            pass
        log.info("刷新完成：设备 %d，耗时 %dms", len(devs), int((_t.time() - _t0) * 1000))
        return out

    def _on_fetched(self, values):
        self.is_refreshing = False
        self._emit(self.busyChanged, False)
        self._emit(self.valuesReady, values or {})

    def _on_failed(self, msg):
        self.is_refreshing = False
        self._emit(self.busyChanged, False)
        self._emit(self.error, msg)

    # ---------- 指令 ----------
    def toggle(self, did, name, key, value, label=""):
        # 安全闸门：拒绝门锁/摄像头/网关/只读/越界。
        # 策略异常不能当成放行；本地先拦，Controller 还有第二道 fail-closed。
        try:
            import policy, device_spec as S
            dev = self.DEVS.get(str(did)) or {}
            caps = S.safe_parse(dev, S.props_of(str(did)))
            policy.check_write(dev, caps, key, value)
        except Exception as e:
            if e.__class__.__name__ == "PolicyError":
                self._emit(self.actionFailed, str(did), str(name), str(e))
            else:
                log.warning("策略检查异常，拒绝下发：%s", e)
                self._emit(self.actionFailed, str(did), str(name),
                           "策略检查异常，已拒绝下发")
            return

        def work():
            with self.lock:
                self.ctrl.set(did, key, value)
            # 不在这里立即回读：设备有 1~3 秒延迟，回读到的是旧值
            return bool(value)

        self._submit(work,
                     lambda ok: self._emit(self.actionDone, did, name,
                                           label or ("已开" if value else "已关")),
                     lambda msg: self._emit(self.actionFailed, did, name, msg),
                     timeout=10.0)

    def run_scene(self, scene):
        def work():
            with self.lock:
                return self.ctrl.run_scene(scene)

        sid = str(scene.get("id") or scene.get("scene_id") or scene.get("name"))
        sname = str(scene.get("name", "场景"))
        self._submit(work,
                     lambda _r: self._emit(self.actionDone, sid, sname, "场景已执行"),
                     lambda msg: self._emit(self.actionFailed, sid, sname, msg),
                     timeout=20.0)
