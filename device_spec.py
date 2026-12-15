# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 设备安全解析层（Spec Parser）

唯一职责：把「米家返回的乱七八糟的 dict」翻译成「UI 敢直接用的能力对象」。

三条铁律：
1. 链式安全：只走 _get(...)，绝不 d["a"]["b"]，坏数据一律降级不抛异常。
2. 中文优先：name 为空就用型号映射/词表翻译，绝不把英文 model 甩给用户。
3. 数值校验：温度/湿度/百分比超范围或缺失 → None，UI 显示 "--"。

本模块不碰网络、不碰 Qt，纯数据。
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

log = logging.getLogger("spec")

# ---------------- 兜底字典 ----------------
EMPTY_NAMES = {"", "none", "null", "undefined", "unknown", "设备", "device"}

# 型号关键词 -> (中文品类名, FluentIcon 名)
KIND_TABLE = (
    ("peephole", "猫眼", "VIEW"),
    ("cat-eye", "猫眼", "VIEW"),
    ("doorlock", "智能门锁", "CERTIFICATE"),
    ("door-lock", "智能门锁", "CERTIFICATE"),
    ("smartlock", "智能门锁", "CERTIFICATE"),
    ("aircondition", "空调", "FRIGID"),
    ("air-condition", "空调", "FRIGID"),
    ("acpartner", "空调伴侣", "FRIGID"),
    ("light", "灯", "BRIGHTNESS"),
    ("lamp", "灯", "BRIGHTNESS"),
    ("bulb", "灯", "BRIGHTNESS"),
    ("curtain", "窗帘", "ALIGNMENT"),
    ("motor", "窗帘电机", "ALIGNMENT"),
    ("camera", "摄像机", "CAMERA"),
    ("wifispeaker", "音箱", "SPEAKERS"),
    ("speaker", "音箱", "SPEAKERS"),
    ("router", "路由器", "WIFI"),
    ("gateway", "网关", "WIFI"),
    ("repeater", "中继器", "WIFI"),
    ("switch", "开关", "IOT"),
    ("plug", "插座", "IOT"),
    ("outlet", "插座", "IOT"),
    ("socket", "插座", "IOT"),
    ("remote", "遥控器", "IOT"),
    ("button", "无线开关", "FINGERPRINT"),
    ("fan", "风扇", "SPEED_HIGH"),
    ("heater", "取暖器", "CALORIES"),
    ("purifier", "净化器", "LEAF"),
    ("humidifier", "加湿器", "CLOUD"),
    ("dehumidifier", "除湿机", "CLOUD"),
    ("vacuum", "扫地机", "ROBOT"),
    ("sweeper", "扫地机", "ROBOT"),
    ("dryer", "晾衣架", "ALIGNMENT"),
    ("cooker", "电饭煲", "CAFE"),
    ("kettle", "电水壶", "CAFE"),
    ("coffee", "咖啡机", "CAFE"),
    ("smoke", "烟雾传感器", "HEART"),
    ("motion", "人体传感器", "PEOPLE"),
    ("sensor", "传感器", "HEART"),
    ("watch", "手表", "STOP_WATCH"),
    ("scale", "体脂秤", "UNIT"),
)


def _has_cjk(s) -> bool:
    """是否含中文字符（用来判断名字是不是"真中文"）"""
    try:
        return any("\u4e00" <= ch <= "\u9fff" for ch in str(s))
    except Exception:
        return False


def clean_name(raw) -> str:
    """设备名清洗：空 / 纯英文（Xiaomi、Smart 之类）一律不给用户看"""
    try:
        name = str(raw or "").strip()
    except Exception:
        name = ""
    if name and _has_cjk(name):
        return name                      # 已经是中文名，原样保留
    if name and not name.isascii():
        return name                      # 其它语言（日文等）也保留
    return ""                            # 交给上层翻译


def gang_label(dev_name: str, index: int) -> str:
    """多键名称：设备中文名 + 按键序号（绝不硬编码"第N路"）"""
    base = clean_name(dev_name) or "开关"
    return f"{base} - 按键{index}"


ONOFF_CN = {True: "开", False: "关", 1: "开", 0: "关",
            "on": "开", "off": "关", "true": "开", "false": "关",
            "open": "开", "close": "关", "opened": "开", "closed": "关"}

MODE_CN = {"cool": "制冷", "heat": "制热", "auto": "自动", "dry": "除湿",
           "fan": "送风", "wind": "送风", "dehumidify": "除湿",
           "cooling": "制冷", "heating": "制热", "ventilate": "送风"}


def as_bool(v) -> bool:
    """跨品牌 on 值归一：字符串 "false"/"off"/"0" 不能当成 True。"""
    try:
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "on", "yes",
                                         "online", "open", "opened", "locked")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return v != 0
        if isinstance(v, (dict, list, tuple, set)):
            return False
        return bool(v)
    except Exception:
        return False


def tr_onoff(v) -> str:
    """on/off → 开/关；未知一律给中文兜底"""
    try:
        key = v.lower() if isinstance(v, str) else v
        return ONOFF_CN.get(key, "开" if v else "关")
    except Exception:
        return "关"


def tr_mode(v) -> str:
    """cool/heat/auto → 制冷/制热/自动；绝不显示英文"""
    try:
        s = str(v or "").strip().lower()
        if s in MODE_CN:
            return MODE_CN[s]
        if s.isdigit():
            return {"1": "制冷", "2": "除湿", "3": "制热", "4": "送风",
                    "5": "制热"}.get(s, "自动")
        return "自动"
    except Exception:
        return "自动"


def tr_online(v) -> str:
    return "在线" if v else "离线"


def _get(d, *path, default=None):
    """链式安全取值：任何一层不是 dict / 缺 key / 抛异常，都返回 default"""
    try:
        cur = d
        for key in path:
            if not isinstance(cur, dict):
                return default
            cur = cur.get(key, default)
            if cur is None:
                return default
        return cur
    except Exception:
        return default


def _as_float(v):
    try:
        f = float(v)
        if not math.isfinite(f):  # NaN / Inf
            return None
        return f
    except (TypeError, ValueError):
        return None


# ---------------- 数值校验 ----------------
def valid_temp(v):
    """温度合理区间：-50 ~ 250℃；覆盖冷冻/热水/烤箱等，越界/空 → None"""
    if isinstance(v, bool):
        return None
    f = _as_float(v)
    if f is None or not (-50.0 <= f <= 250.0):
        return None
    return f


def valid_hum(v):
    """湿度：0 ~ 100%"""
    if isinstance(v, bool):
        return None
    f = _as_float(v)
    if f is None or not (0.0 <= f <= 100.0):
        return None
    return f


def valid_pct(v):
    """百分比：0 ~ 100"""
    if isinstance(v, bool):
        return None
    f = _as_float(v)
    if f is None:
        return None
    return max(0.0, min(100.0, f))


def valid_power(v):
    """功率/电量：非负，超大值当无效"""
    if isinstance(v, bool):
        return None
    f = _as_float(v)
    if f is None or f < 0 or f > 1e6:
        return None
    return f


def valid_brightness(v):
    """亮度：0 ~ 100"""
    return valid_pct(v)


# ---------------- 中文名 ----------------
def zh_name_of(d) -> str:
    """设备显示名：绝不给英文。顺序：中文名 → 型号映射 → 品类名 → 未知设备"""
    try:
        name = clean_name(_get(d, "name", default=""))
        # 只接受含中文的原始名；纯英文名走型号映射/品类兜底
        if name and any("一" <= ch <= "鿿" for ch in name):
            return name
    except Exception:
        pass
    # 型号/英文名 → 中文词表
    try:
        import api as A
        cn = clean_name(A.zh_name(d))
        if cn:
            return cn
    except Exception:
        pass
    # 品类兜底（"插座"、"灯" 这种也是中文）
    try:
        kind_cn, _icon = kind_of(d)
        if kind_cn and kind_cn not in ("设备", ""):
            return kind_cn
    except Exception:
        pass
    return "未知设备"


# ---------------- 品类 / 图标 ----------------
def kind_of(d):
    """返回 (桶名, FluentIcon 名)。分类目录见 device_catalog.py"""
    try:
        import device_catalog as C
        cat, bucket, icon = C.match(_get(d, "model", default=""),
                                    _get(d, "spec_type", default=""))
        return C.bucket_label(bucket), icon
    except Exception:
        return "其他", "QUESTION"


def category_of(d):
    """细分分类（吸顶灯/台灯…），元组 (分类, 桶, 图标)"""
    try:
        import device_catalog as C
        return C.match(_get(d, "model", default=""),
                       _get(d, "spec_type", default=""))
    except Exception:
        return ("其他", "other", "QUESTION")


# ---------------- 属性键归一 ----------------
def norm_key(k) -> str:
    return str(k or "").replace("_", "-").lower()


def find_key(keys, *cands):
    """在属性键集合里找第一个匹配（支持 on-2 / on_2 写法）"""
    try:
        normalized = {norm_key(k): k for k in keys}
        for c in cands:
            k = normalized.get(c)
            if k:
                return k
        return None
    except Exception:
        return None


def all_on_keys(keys):
    """所有真正的开关路（排除 on-off-count / 按键）"""
    try:
        import api as A
        return A.on_keys(keys)
    except Exception:
        out = []
        for k in keys:
            nk = norm_key(k)
            if nk.startswith("on-"):
                tail = nk[3:]
                if tail.isdigit():
                    out.append(k)
        return out


# ---------------- 能力对象 ----------------
@dataclass
class Caps:
    kind: str = "设备"          # 桶名（灯/插座/传感器…），兼容旧逻辑
    category: str = "其他"      # 细分分类（吸顶灯/台灯/灯带…）
    bucket: str = "other"       # 英文桶 key
    icon: str = "QUESTION"
    # 开关
    power_keys: list = field(default_factory=list)   # 多键开关的每一路
    # 数值
    brightness: str | None = None
    color_temp: str | None = None
    target_temp: str | None = None
    target_position: str | None = None
    fan: str | None = None
    electric_power: str | None = None
    temperature: str | None = None
    humidity: str | None = None
    battery: str | None = None
    # 标记
    is_lock: bool = False
    is_camera: bool = False
    is_readonly: bool = False        # 只读：门锁/传感器/未知
    is_complex: bool = False         # 复杂家电：只展示状态
    is_network: bool = False         # 路由器/网关：可控制但必须二次确认
    extra_outlets: list = field(default_factory=list)   # 插排分路（抽屉里展示）
    online: bool = False
    power_guess: bool = False        # True=没有 spec 依据，按"可尝试控制"给的开关

    # ---- 派生 ----
    @property
    def has_power(self) -> bool:
        return bool(self.power_keys)

    @property
    def multi_gang(self) -> bool:
        return len(self.power_keys) > 1

    @property
    def has_slider(self) -> bool:
        return bool(self.brightness or self.target_position
                    or (self.fan and self.has_power))

    @property
    def needs_drawer(self) -> bool:
        """哪些设备点卡片要弹抽屉：有温度/亮度/窗帘/空调/灯"""
        # 有连续可调属性、或带电量统计的插座，都值得点开看
        return bool(self.target_temp or self.brightness or self.color_temp
                    or self.target_position or (self.fan and self.has_power)
                    or self.electric_power or self.multi_gang)

    @property
    def click_action(self) -> str:
        """卡片空白区点击的四种分流"""
        if self.is_lock or self.is_camera or self.is_complex:
            return "info"          # 只读设备：InfoBar 提示
        if getattr(self, "is_network", False):
            return "info"          # 路由器/网关：只从卡片开关，二次确认
        if not self.has_power and not self.has_slider and not self.needs_drawer:
            return "info"          # 纯传感器/未知：仅查看
        if getattr(self, "bucket", "") in ("ac", "fan", "heater",
                                           "humidifier", "purifier",
                                           "curtain", "light"):
            return "drawer"        # 空调/风扇/窗帘等有档位，点卡片必须能进面板
        if self.needs_drawer:
            return "drawer"        # 有多属性：弹抽屉
        if self.multi_gang:
            return "drawer"        # 多键设备：其余按键在抽屉里竖向完整展示
        if self.has_power and not self.has_slider:
            return "drawer"        # 纯开关也允许打开详情/多键
        return "info"


# ---- 插座/插排：只认总控，其余布尔量一律不渲染成按键 ----
FAKE_KEY_WORDS = ("童锁", "指示灯", "次数", "倒计时", "默认", "按键", "锁定",
                  "button", "count", "duration", "lock", "indicator",
                  "default", "timer", "led")


def _siid_of(k):
    nk = norm_key(k)
    if not nk.startswith("on-"):
        return None
    tail = nk[3:]
    return int(tail) if tail.isdigit() else None


def pick_master_key(keys, desc_of=None, prefer_siid=2):
    """插座的唯一总控：siid=2/piid=1（MIoT 标准主开关）。

    绝不把 童锁(siid=7) / 开关次数(siid=12) / 倒计时(siid=8) 当按键。
    """
    cands = []
    for k in keys:
        n = _siid_of(k)
        if n is None:
            continue
        desc = ""
        try:
            desc = str(desc_of(k) or "") if desc_of else ""
        except Exception:
            desc = ""
        low = desc.lower()
        if any(w in low for w in FAKE_KEY_WORDS):
            continue
        cands.append((n, k))
    if not cands:
        return None
    for n, k in cands:
        if n == prefer_siid:
            return k
    return min(cands)[1]


def outlet_extra_keys(keys, master, desc_of=None):
    """插排的分路插孔（排除总控、排除倒计时/童锁等假按键）"""
    out = []
    for k in keys:
        if k == master:
            continue
        n = _siid_of(k)
        if n is None:
            continue
        desc = ""
        try:
            desc = str(desc_of(k) or "") if desc_of else ""
        except Exception:
            desc = ""
        if any(w in desc.lower() for w in FAKE_KEY_WORDS):
            continue
        out.append((n, k))
    out.sort(key=lambda x: x[0])
    seen, uniq = set(), []
    for n, k in out:
        if n in seen:
            continue
        seen.add(n)
        uniq.append(k)
    return uniq


_CTRL = None       # 由 App 注入的 Controller（延迟取 prop_list，带缓存）
_PROP_CACHE = {}
_DEV_CACHE = {}       # did -> ctrl.dev(did)，避免反复建对象
_MODEL_PROPS = {}      # model -> keys，同型号共享


def bind_controller(ctrl):
    """App 启动/重建时注入控制器；解析层用它取属性表（失败不影响渲染）"""
    global _CTRL
    _CTRL = ctrl
    _PROP_CACHE.clear()


def seed_props(did, keys, model=None):
    """worker 把已抓到的属性键填进缓存，UI 解析时不再发网络"""
    try:
        did = str(did)
        ks = list(keys or [])
        if ks:
            _PROP_CACHE[did] = ks
            if model:
                _MODEL_PROPS[str(model)] = ks
    except Exception:
        pass


def props_of(did):
    """安全取属性键列表；拿不到就返回空列表（卡片会退化为按品类渲染）"""
    did = str(did)
    if did in _PROP_CACHE:
        return _PROP_CACHE[did]
    # 同型号已取过 → 直接用，省一次网络往返
    try:
        if _CTRL is not None:
            model = str(getattr(_CTRL.dev(did), "model", "") or "")
            if model and model in _MODEL_PROPS:
                _PROP_CACHE[did] = _MODEL_PROPS[model]
                return _MODEL_PROPS[model]
    except Exception:
        pass
    keys = []
    try:
        if _CTRL is not None:
            dev = _DEV_CACHE.get(did)
            if dev is None:
                dev = _CTRL.dev(did)
                _DEV_CACHE[did] = dev
            pl = dev.prop_list
            keys = list(pl.keys())
    except Exception:
        log.debug("取属性表失败 %s", did[-6:])
    _PROP_CACHE[did] = keys
    # 同型号共享一份（米家同型号 spec 完全一致，省掉大量网络请求）
    try:
        model = ""
        if _CTRL is not None:
            model = str(getattr(_CTRL.dev(did), "model", "") or "")
        if model:
            _MODEL_PROPS[model] = keys
    except Exception:
        pass
    return keys


def parse(d, props=None) -> Caps:
    """核心：把设备 dict（+ 可选属性表）解析成 Caps。任何异常都返回可用兜底"""
    caps = Caps()
    try:
        category, bucket, icon = category_of(d)
        import device_catalog as _C
        kind_cn = _C.bucket_label(bucket)
        caps.category, caps.bucket = category, bucket
        caps.kind, caps.icon = kind_cn, icon
        # 即使后续 A.is_protected 异常，路由/网关仍不能误走控制面板
        if bucket == "router":
            caps.is_network = True
        try:
            import api as A
            caps.online = bool(A.is_online(d))
        except Exception:
            caps.online = bool(as_bool(_get(d, "isOnline", default=False))
                               or as_bool(_get(d, "online", default=False)))
        model = (str(_get(d, "model", default="")) + " "
                 + str(_get(d, "spec_type", default=""))).lower()

        # 保护类设备：按分隔后的型号段判断，避免 clock/block 被误判成 lock
        _segs = {x for x in __import__("re").split(r"[.\s_\-/]+", model) if x}
        caps.is_lock = bool(_segs & {"lock", "doorlock", "smartlock", "door-lock"})
        caps.is_camera = "camera" in _segs or "camera" in model
        caps.is_complex = any(k in model for k in ("microwave", "oven", "stove",
                                                   "dishwasher", "washer"))
        try:
            import api as A
            protected = A.is_protected(d)
            caps.is_network = bool(protected)
            controllable = A.is_controllable(d, props)
        except Exception:
            protected, controllable = False, caps.kind in ("灯", "开关", "插座", "空调")

        did = str(_get(d, "did", default=""))
        model = str(_get(d, "model", default=""))
        cached_keys = list(_PROP_CACHE.get(did) or _MODEL_PROPS.get(model) or [])
        if props:
            # 短标签 values 与真实规格键合并，避免把 on 当成真实 on-N
            keys = cached_keys + list(props)
        else:
            keys = cached_keys
        # worker 预填的是短标签（temp/brightness/color_temp…），这里映射回规范键
        _alias = {
            "brightness": "brightness",
            "color_temp": "color-temperature",
            "mode": "mode",
            "fan": "fan-level",
            "cur_temp": "temperature",
            "watt": "electric-power",
            "energy": "power-consumption",
            "hum": "relative-humidity",
        }
        if caps.bucket == "curtain":
            _alias["position"] = "target-position"
        # 以真实属性为准，不按品类名决定 temp 指向：
        # 空调、热水器、浴霸都可能有 target-temperature。
        _target_key = find_key(keys, "target-temperature")
        if _target_key:
            _alias["temp"] = _target_key
        elif caps.bucket == "ac":
            # 兼容只缓存短标签 temp 的空调（老 spec_cache）
            _alias["temp"] = "target-temperature"
        else:
            _alias["temp"] = "temperature"
        keys = [_alias.get(str(k), str(k)) for k in keys]
        norm = [norm_key(k) for k in keys]

        # 插座/插排：只认总控（siid=2/piid=1），分路单独记，假按键一律黑名单
        caps.extra_outlets = []
        if caps.kind in ("插座",) and controllable and not caps.is_complex:
            def _desc(k):
                try:
                    return str(getattr(
                        _CTRL.dev(str(_get(d, "did", default=""))).prop_list.get(k),
                        "desc", "") or "")
                except Exception:
                    pass
                try:
                    if isinstance(props, dict):
                        return str(getattr(props.get(k), "desc", "") or "")
                except Exception:
                    pass
                return ""

            master = pick_master_key(keys, _desc)
            if master:
                # 只认总控（siid=2/piid=1）。其余 on-4/8/9/13 是米家共享 spec 的幽灵键，
                # 一渲染就是"假开关"（点了没反应），宁可少给也不能给假的。
                caps.power_keys = [master]
                caps.extra_outlets = []
            caps.electric_power = find_key(keys, "electric-power", "power-consumption")

        # 开关路：按 siid 去重 + 排除「按键」伪属性（按键=人按过，不代表通电）
        _has_on_any = ("on" in norm or any(
            n.startswith("on-") and n[3:].isdigit() for n in norm))
        if (not caps.power_keys and not caps.is_lock and not caps.is_camera
                and not caps.is_complex
                and (controllable or (caps.bucket == "other" and _has_on_any))):
            seen, powers = set(), []
            for k in keys:
                nk = norm_key(k)
                if not nk.startswith("on-"):
                    continue
                tail = nk[3:]
                if not tail.isdigit():
                    continue                      # on-off-count 之类
                n = int(tail)
                if n in seen:
                    continue
                desc = ""
                try:
                    if _CTRL is not None:
                        desc = str(_CTRL.dev(str(_get(d, "did", default=""))).prop_list[k].desc)
                except Exception:
                    desc = ""
                if not desc:
                    try:
                        if isinstance(props, dict):
                            desc = str(getattr(props.get(k), "desc", "") or "")
                    except Exception:
                        desc = ""
                _dl = desc.lower()
                _fake = ("按键", "童锁", "指示灯", "倒计时", "开关次数",
                         "锁定", "默认", "button", "lock", "indicator",
                         "count", "timer", "led", "default")
                if any(w in _dl for w in _fake):
                    continue
                seen.add(n)
                powers.append((n, k))
            powers.sort(key=lambda x: x[0])
            # 开关/插座以及未知品类（bucket=other）保留全部 on-N；
            # 灯/空调/传感器等已知单主控品类仍只保留一个主开关。
            if caps.kind not in ("开关", "插座") and caps.bucket != "other":
                powers = powers[:1]
            caps.power_keys = [k for _, k in powers]
            # 兜底：只有“确实读到 on 属性”才给开关。
            # 严禁在拿不到 spec 时凭空造 "on" —— 未知设备必须是只读，
            # 否则会给门锁/传感器/陌生设备生成一个点了没反应的假开关。
            # 未知品牌/品类但确实读到了 on/on-N 属性：允许一个主开关。
            # 这不是凭空造 on；仍排除传感器、锁、摄像头、网关。
            _has_on = "on" in norm
            _non_control = ("remote", "broadlink", "ir-remote", "infrared",
                            "button", "motion", "sensor", "smoke",
                            "scale", "watch", "doorbell", "thermometer",
                            "hygrometer", "wireless switch", "wireless-switch")
            if (not caps.power_keys and not caps.is_complex
                    and not caps.is_lock and not caps.is_camera
                    and _has_on
                    and not any(k in model for k in _non_control)
                    and (controllable or caps.bucket in ("other", "speaker"))):
                caps.power_keys = ["on"]
            # 没有读到真实 on/on-N 属性时，绝不按品类凭空造开关。
            # 未知型号、属性表未就绪、私有协议设备一律先只读；
            # 等 worker 注入真实属性后，能力解析会自动解除只读。
            # power_guess 保留字段做兼容，但不再用于下发。
            caps.power_guess = False

        # ---- 数值能力：只看 Spec 里有没有这个属性，不看名字/品类 ---- #
        # 用户设备千奇百怪：浴霸有 target-temperature、晾衣架有 target-position，
        # 所以这里一律按属性键判断（kind 只决定图标和文案）。
        caps.brightness = find_key(keys, "brightness", "brightness-level",
                                   "light-level")
        caps.color_temp = find_key(keys, "color-temperature", "color-temp")
        caps.target_temp = find_key(keys, "target-temperature", "target-temp")
        caps.target_position = find_key(keys, "target-position")
        # 扫地机的 position 是地图坐标，不是开合滑条；不暴露给用户控制
        if (caps.target_position
                and any(_k in model for _k in ("vacuum", "sweeper", "robot"))):
            caps.target_position = None
        if (not caps.target_position
                and caps.bucket in ("curtain", "washer", "dryer")):
            # 有些窗帘/晾衣架只暴露 position，按开合能力接受它
            caps.target_position = find_key(keys, "position")
        caps.fan = find_key(keys, "fan-level", "fan", "fan-speed", "fan_speed")
        # 只有属性表里真实存在 target-position 时才给开合控制；
        # 不再对“没读到 spec 的窗帘”凭空补一个属性，避免点下去才报错。
        caps.electric_power = find_key(keys, "electric-power", "power-consumption")
        caps.temperature = find_key(keys, "temperature", "temperature-value",
                                    "temperature_value")
        caps.humidity = find_key(keys, "relative-humidity", "humidity")
        caps.battery = find_key(keys, "battery-level", "battery_level",
                                "battery-value", "battery_value", "battery")

        # 门锁/摄像头：属性也能证明（有些锁的 model 里没有 lock 字样）
        if not caps.is_lock and any(n in norm for n in
                                   ("lock-state", "door-state", "lock-action")):
            caps.is_lock = True
        if not caps.is_camera and any(n.startswith("stream") or n.startswith("camera")
                                      for n in norm):
            caps.is_camera = True

        # 只读判定：只要能控（开关/亮度/色温/温度/开合）就绝不是只读
        controllable_caps = bool(caps.has_power or caps.brightness or caps.color_temp
                                 or caps.target_temp or caps.target_position
                                 or caps.power_guess)
        caps.is_readonly = bool(
            caps.is_lock or caps.is_camera or caps.is_complex
            or not controllable_caps
        )
        # 门锁/摄像头绝不出现开关
        if caps.is_lock or caps.is_camera:
            caps.power_keys = []
    except Exception:
        log.exception("解析设备失败，使用兜底")
    return caps


def format_numbers(caps: Caps, values: dict) -> str:
    """把状态数值格式化成一行字（带校验，失败给 --）"""
    parts = []
    try:
        v = values or {}

        def pick(key, *aliases):
            """按真实属性键取值，兼容数据层的短键（temp/hum/watt/energy）"""
            for k in (key,) + aliases:
                if k and k in v and v[k] is not None:
                    return v[k]
            return None

        if caps.temperature:
            t = valid_temp(pick(caps.temperature, "temp", "temperature", "cur_temp"))
            if t is not None:
                parts.append(f"{t:.1f}°C")
        if caps.humidity:
            h = valid_hum(pick(caps.humidity, "hum", "humidity",
                               "relative-humidity"))
            if h is not None:
                parts.append(f"{h:.0f}%")
        if caps.target_position:
            pct = valid_pct(pick(caps.target_position, "position",
                                 "target-position", "target_position"))
            if pct is not None:
                parts.append(f"{pct:.0f}%")
        if caps.brightness:
            b = valid_pct(pick(caps.brightness, "brightness"))
            if b is not None:
                parts.append(f"亮度 {b:.0f}%")
        if caps.battery:
            b = valid_pct(pick(caps.battery, "battery", "battery-level",
                               "battery_level", "battery-value"))
            if b is not None:
                parts.append(f"电量 {b:.0f}%")
        if caps.electric_power and not parts:
            p = valid_power(pick(caps.electric_power, "watt", "electric-power"))
            if p is not None:
                parts.append(f"{p:.1f}W" if p < 1000 else f"{p/1000:.2f}kW")
    except Exception:
        return ""
    # 用单个分隔符拼接，绝不出现 "··" 或末尾 "--"
    return " · ".join(x for x in parts if x)


def safe_parse(d, props=None) -> Caps:
    """绝对不抛异常的入口：任何畸形数据都退化成"只读、有事说事"的卡片"""
    if not isinstance(d, dict):
        c = Caps()
        c.kind, c.icon = "设备", "QUESTION"
        c.is_readonly = True
        return c
    try:
        return parse(d, props)
    except Exception:
        log.debug("解析设备失败，使用兜底 Caps", exc_info=True)
        c = Caps()
        try:
            c.kind, c.icon = "设备", "QUESTION"
            c.online = bool(as_bool(_get(d, "isOnline", default=False))
                            or as_bool(_get(d, "online", default=False)))
            c.is_readonly = True
        except Exception:
            pass
        return c


def route_of(caps) -> str:
    """点击分流（唯一真相）：
    info   → 只读详情（门锁/摄像头/传感器/未知）
    drawer → 有连续可调属性（温度/亮度/色温/开合）
    none   → 只有开关：卡片上直接开关，不弹窗
    """
    try:
        if caps is None:
            return "info"
        if caps.is_lock or caps.is_camera or caps.is_complex:
            return "info"
        if caps.needs_drawer:
            return "drawer"
        if caps.has_power:
            return "none"
        return "info"
    except Exception:
        return "info"


def sort_devices(devs):
    """排序：可控设备在前、在线优先；只读设备字典里的字段，绝不解析属性（会走网络卡 UI）"""
    from device_catalog import match as _match
    CONTROL_BUCKETS = {"light", "ac", "switch", "plug", "curtain", "fan",
                       "heater", "humidifier", "purifier", "vacuum"}

    def rank(d):
        try:
            _cat, bucket, _icon = _match(_get(d, "model", default=""),
                                         _get(d, "spec_type", default=""))
            controllable = 0 if bucket in CONTROL_BUCKETS else 1
            online = 0 if as_bool(d.get("isOnline")) else 1
            return (controllable, online)
        except Exception:
            return (1, 1)
    try:
        return sorted(devs, key=rank)
    except Exception:
        return devs
