# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 数据与安全层（JiaMi Control）

职责：keyring 凭据存取（禁止明文落盘）/ 日志脱敏 / 设备分类 / 热键配置读写。
不碰任何 UI，不写任何协议——底层全部交给 mijiaAPI。
"""
import json
import logging
import os
import re
import time
from pathlib import Path

import keyring
from mijiaAPI import mijiaAPI, mijiaDevice

SERVICE, ACCOUNT = "JiaMiControl", "mijia_auth"
APP_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "JiaMiControl"
CFG_PATH = APP_DIR / "config.json"
FINGERPRINT = "Created by Lightning - JiaMi Control"
_CFG_READ_FAILED = False
# 主配置读失败、但 .bak 可用时，本次会话允许“恢复写回”：
# 旧实现把 _CFG_READ_FAILED 永久置 True，导致用户之后改任何设置都静默丢失。
_CFG_RECOVERED_FROM_BAK = False
ANTI_RESALE = "本程序由闪电开源首发，严禁倒卖"

DEFAULT_HOTKEYS = {                      # 默认全部为空：绝不预置快捷键，用户自己设
    "all_on": "",
    "all_off": "",
    "scene": "",
}
# 历史默认值（已废弃）：读到这些值一律清掉，避免老配置残留导致误触发
LEGACY_HOTKEYS = {"ctrl+alt+l", "ctrl+alt+k", "ctrl+alt+m"}
ACTION_CN = {"all_on": "一键开灯", "all_off": "一键关灯", "scene": "一键离家（场景）"}


# ---------------- 日志脱敏 ----------------
TOKEN_PAT = re.compile(r'("?(?:serviceToken|passToken|pass_o|security|nonce|ssecurity|cUserId)"?\s*[:=]\s*"?)([^",;}\s]{6,})',
                       re.I)
LONG_PAT = re.compile(r"\b[A-Za-z0-9_\-]{24,}\b")


class SecretFilter(logging.Filter):
    """只放行行为日志：任何像 Token 的长串都打码"""

    def filter(self, record):
        try:
            msg = record.getMessage()
        except Exception:
            return True
        msg = TOKEN_PAT.sub(lambda m: m.group(1) + "***", msg)
        msg = LONG_PAT.sub("***", msg)
        record.msg, record.args = msg, ()
        return True


def setup_logging(level=logging.INFO):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(APP_DIR / "app.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    handler.addFilter(SecretFilter())
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(handler)
    root.addHandler(logging.StreamHandler())
    logging.getLogger("trace").addFilter(SecretFilter())
    logging.debug("Fingerprint: %s", FINGERPRINT)


# ---------------- 凭据：系统凭据管理器 ----------------
def save_auth(api):
    try:
        keyring.set_password(SERVICE, ACCOUNT, json.dumps(api.auth_data, ensure_ascii=False))
    except Exception:
        logging.getLogger("auth").exception("写入系统凭据失败")


def _keyring_save(self):                 # 替换 mijiaAPI 的明文落盘
    self.auth_data["saveTime"] = int(time.time() * 1000)
    save_auth(self)


mijiaAPI._save_auth_data = _keyring_save


import threading as _threading

API_LOCK = _threading.RLock()      # 所有网络调用串行：并发刷新 token 会互相作废


def make_api() -> mijiaAPI:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    api = mijiaAPI(str(APP_DIR / "auth.json"))      # 只作规格缓存锚点，不落明文
    # 串行化 _request：多线程同时刷新 token 会让服务端把旧 refresh_token 作废
    _orig = api._request

    def _serial(*a, **kw):
        with API_LOCK:
            return _orig(*a, **kw)

    api._request = _serial
    return api


def has_saved_auth() -> bool:
    """快速判断是否有可恢复凭据；无凭据时启动直接进二维码，不建主窗。"""
    try:
        if keyring.get_password(SERVICE, ACCOUNT):
            return True
    except Exception:
        logging.getLogger("auth").debug("读取系统凭据失败", exc_info=True)
    try:
        legacy = Path(os.path.expanduser("~")) / ".config" / "mijia-api" / "auth.json"
        return legacy.exists() and bool(legacy.read_text("utf-8").strip())
    except Exception:
        return False


def load_auth(api) -> bool:
    """从 keyring 恢复登录态；兼容迁移旧明文（只读不删别人的）"""
    blob = None
    try:
        blob = keyring.get_password(SERVICE, ACCOUNT)
    except Exception:
        logging.getLogger("auth").exception("读取系统凭据失败")
    if not blob:
        legacy = Path(os.path.expanduser("~")) / ".config" / "mijia-api" / "auth.json"
        if legacy.exists():
            try:
                data = json.loads(legacy.read_text("utf-8"))
                if data:
                    blob = json.dumps(data, ensure_ascii=False)
                    keyring.set_password(SERVICE, ACCOUNT, blob)
                    logging.getLogger("auth").info("已迁移旧明文凭据到系统凭据管理器")
            except Exception:
                logging.getLogger("auth").exception("迁移旧凭据失败")
    if not blob:
        return False
    try:
        api.auth_data = json.loads(blob)
        api._init_session()
        return True
    except Exception:
        logging.getLogger("auth").exception("加载系统凭据失败")
        return False


def set_gang(did, key):
    """记住：这张卡片跟踪设备的哪一路开关（多键开关用）"""
    cfg = load_cfg()
    gm = dict(cfg.get("gang_map") or {})
    if key:
        gm[str(did)] = str(key)
    else:
        gm.pop(str(did), None)
    cfg["gang_map"] = gm
    save_cfg(cfg)
    return gm


def clear_auth(api=None):
    """退出登录：清 keyring + 内存凭据 + **HTTP 会话 Cookie**。

    只清 auth_data 是不够的：mijiaAPI.session 里还带着 cUserId/serviceToken
    的 Cookie，下次二维码登录会直接"刷新Token成功"又登回去（实测踩过）。
    """
    try:
        keyring.delete_password(SERVICE, ACCOUNT)
    except Exception:
        logging.getLogger("auth").info("keyring 无凭据可清")
    if api is not None:
        try:
            api.auth_data = {}
            # 关键：换掉带 Cookie 的 session，否则退登后立刻又自动登录
            try:
                import requests as _rq
                api.session = _rq.Session()
            except Exception:
                logging.getLogger("auth").exception("重置 HTTP 会话失败")
            api._available_cache = None
        except Exception:
            logging.getLogger("auth").exception("清理内存凭据失败")


# ---------------- 设备分类（图标/配色/控件类型同源） ----------------
# [已废弃] 仅被遗留 main_window.py 使用，保留不删：
# BUCKET_CN = {"light": "灯", "switch": "开关/插座", "ac": "空调", "curtain": "窗帘",
#              "camera": "摄像机", "speaker": "音箱", "router": "路由器",
#              "sensor": "传感器", "watch": "手表", "scale": "体脂秤", "box": "设备"}
# EMOJI = {"light": "💡", "switch": "🔌", "ac": "❄️", "curtain": "🪟", "camera": "📷",
#          "speaker": "🔊", "router": "📶", "sensor": "🌡️", "watch": "⌚",
#          "scale": "⚖️", "box": "📦"}
# TINT = {"light": "#FEF3C7", "switch": "#DBEAFE", "ac": "#E0F2FE", "curtain": "#FCE7F3",
#         "camera": "#E5E7EB", "speaker": "#EDE9FE", "router": "#E2E8F0",
#         "sensor": "#DCFCE7", "watch": "#FFE4E6", "scale": "#FEF9C3", "box": "#F3F4F6"}



# 品类判定表：越靠前优先级越高。
# 注意「只按 model / spec_type 判断」，不看用户起的名字，
# 这样别人家的设备（命名千奇百怪）也能被正确归类。
BUCKET_RULES = (
    ("peephole", "peephole"), ("cat-eye", "peephole"),
    ("doorlock", "lock"), ("door-lock", "lock"), ("smartlock", "lock"),
    ("aircondition", "ac"), ("air-condition", "ac"), ("acpartner", "ac"),
    ("light", "light"), ("lamp", "light"), ("bulb", "light"),
    ("curtain", "curtain"), ("motor", "curtain"),
    ("camera", "camera"), ("wifispeaker", "speaker"), ("speaker", "speaker"),
    ("router", "router"), ("gateway", "router"), ("repeater", "router"),
    ("switch", "switch"), ("plug", "switch"), ("outlet", "switch"),
    ("socket", "switch"), ("remote", "switch"), ("button", "switch"),
    ("fan", "switch"), ("heater", "switch"), ("purifier", "switch"),
    ("humidifier", "switch"), ("dehumidifier", "switch"),
    ("vacuum", "switch"), ("sweeper", "switch"), ("dryer", "switch"),
    ("cooker", "switch"), ("kettle", "switch"), ("coffee", "switch"),
    ("smoke", "sensor"), ("motion", "sensor"), ("sensor", "sensor"),
    ("watch", "watch"), ("scale", "scale"),
)
# 这些品类允许出现「开关」控件（真正可控）
CONTROLLABLE_BUCKETS = ("light", "switch", "ac")


def bucket(d):
    if not isinstance(d, dict):
        return "box"
    s = (str(d.get("spec_type", "")) + " " + str(d.get("model", ""))).lower()
    for kw, b in BUCKET_RULES:
        if kw in s:
            return b
    return "box"


# 英文默认名 -> 中文（按长度优先匹配，只做展示层翻译，不改任何数据）
WORD_CN = {
    "body composition scale": "体脂秤", "smart air conditioner": "空调",
    "air conditioner": "空调", "computer monitor light bar": "显示器挂灯",
    "smart wireless switch": "无线开关", "wireless switch": "无线开关",
    "smart camera pan": "云台摄像机", "smart camera": "摄像机",
    "smart speaker": "智能音箱", "smart display": "智能屏",
    "smart clock": "智能时钟", "smart band": "手环",
    "smoke detector": "烟雾报警器", "motion sensor": "人体传感器",
    "door window sensor": "门窗传感器", "temperature humidity sensor": "温湿度传感器",
    "smart plug": "智能插座", "smart switch": "智能开关",
    "wireless switch (bluetooth)": "无线开关（蓝牙）",
    "kids smartwatch": "儿童手表", "smartwatch": "手表",
    "ab wheel": "健腹轮", "eye massager": "眼部按摩仪",
    "robot vacuum": "扫地机器人", "air purifier": "空气净化器",
    "electric heater": "电暖器", "smart humidifier": "加湿器",
    "mi smart": "小米智能", "mijia": "米家", "xiaomi": "小米", "mi ": "小米",
    "smart": "智能", "wireless": "无线", "switch": "开关", "plug": "插座",
    "camera": "摄像机", "speaker": "音箱", "light": "灯", "lamp": "灯",
    "sensor": "传感器", "watch": "手表", "scale": "秤", "router": "路由器",
    "curtain": "窗帘", "charger": "充电器", "display": "显示屏",
    "clock": "时钟", "smoke": "烟雾", "detector": "探测器",
    "temperature": "温度", "humidity": "湿度", "gang": "路",
    "xiao fang": "小方", "linptech": "领普", "cuktech": "酷态科", "gan": "氮化镓",
    "bluetooth version": "蓝牙版", "bluetooth": "蓝牙", "version": "版",
    "inch": "英寸", "2nd gen": "二代", "1st gen": "一代",
    "pro": "Pro", "ultra": "Ultra", "play": "Play",
}



def translate_en_name(n: str) -> str:
    """把英文备注名翻成中文：优先长词匹配，再逐词替换"""
    t = str(n or "").strip()
    if not t:
        return ""
    low = t.lower()
    # 1) 整串 / 长短语优先
    for en, cn in sorted(WORD_CN.items(), key=lambda kv: -len(kv[0])):
        if en in low:
            rest = low.replace(en, "").strip(" ()-—_")
            keep = ""
            for tag in ("2 gang", "3 gang", "2 switches", "bluetooth", "wifi",
                        "pro", "max", "s1", "s2", "s3"):
                if tag in rest:
                    keep = tag
            extra = {"2 gang": "（2路）", "3 gang": "（3路）",
                     "2 switches": "（2路）", "bluetooth": "（蓝牙）",
                     "wifi": "（WiFi）", "pro": " Pro", "max": " Max"}.get(keep, "")
            return cn + extra
    # 2) 逐词兜底
    out = low
    hit = False
    for en, cn in sorted(WORD_CN.items(), key=lambda kv: -len(kv[0])):
        if en in out:
            out = out.replace(en, cn)
            hit = True
    if not hit:
        for word, cn in (("switch", "开关"), ("light", "灯"), ("sensor", "传感器"),
                         ("camera", "摄像机"), ("speaker", "音箱"), ("plug", "插座"),
                         ("band", "手环"), ("clock", "时钟"), ("display", "显示屏"),
                         ("monitor", "显示器"), ("scale", "秤"), ("watch", "手表"),
                         ("vacuum", "扫地机"), ("purifier", "净化器"),
                         ("heater", "取暖器"), ("fan", "风扇"), ("lock", "门锁"),
                         ("router", "路由器"), ("gateway", "网关")):
            if word in out:
                out = out.replace(word, cn)
                hit = True
    return out if hit else ""


# 型号 -> 中文名（英文备注名兜底用）
MODEL_CN = {
    "xiaomi.wifispeaker.x08a": "小米智能屏 Pro 8英寸",
    "xiaomi.wifispeaker.l15a": "小米AI音箱（二代）",
    "xiaomi.wifispeaker.lx05": "小米AI音箱 Play",
    "xiaomi.wifispeaker.lx04": "小米智能时钟 4英寸",
    "xiaomi.wifispeaker.oh2": "小米智能音箱",
    "xiaomi.wifispeaker": "小米音箱",
    "xiaomi.watch.sw773": "米兔儿童手表 C7A",
    "xiaomi.abwheel.jfl001": "米家智能健腹轮",
    "xiaomi.remote.mcn002": "小米无线开关（2 路）",
    "xiaomi.sensor_ht.mini": "米家温湿度计",
    "xiaomi.aircondition": "小米空调",
    "isa.camera.panjd1": "小米智能摄像机（云台版）",
    "chuangmi.camera.ipc009": "小米摄像机",
    "chuangmi.camera": "小米摄像机",
    "linp.motion.hs1bb2": "领普人体传感器 3",
    "yunmai.scales.ms103": "米家体脂秤 S400",
    "yeelink.light.lamp22": "米家显示器挂灯 1S",
    "yeelink.light.lamp27": "米家台灯 1S",
    "yeelink.light": "米家灯",
    "shhf.light.slcwb3": "米家吸顶灯",
    "lumi.sensor_smoke.mcn02": "米家烟雾报警器",
    "lumi.remote.mcn001": "小米无线开关（蓝牙）",
    "lumi.curtain.hmcn02": "米家窗帘伴侣",
    "lumi.acpartner.mcn02": "米家空调伴侣",
    "lumi.acpartner": "米家空调伴侣",
    "090615.remote.btsw1": "PTX 无线开关（蓝牙版）",
    "njcuk.fitting.ad1204": "酷态科 10 号氮化镓充电器",
    "ybb.magic_touch.ms": "眼部按摩仪",
    "giot.plug.v6shsm": "智能插座",
    "giot.switch.v6oodm": "智能开关",
    "cuco.plug.v3": "米家智能插座",
    "cuco.plug": "米家智能插座",
    "iot.plug.socn1": "智能插排",
    "iot.plug": "智能插座",
    "zimi.switch.dhkg01": "米家开关",
    "xiaomi.switch.w1": "小米开关",
    "madv.cateye.miowl": "小米智能猫眼",
    "xiaomi.router": "小米路由器",
    "miaomiaoce.sensor_ht": "米家温湿度计",
    "xiaomi.sensor_ht": "米家温湿度计",
}


def zh_name(d) -> str:
    n = str(d.get("name") or "").strip()
    if n and any("\u4e00" <= ch <= "\u9fff" for ch in n):
        return n                      # 用户自己起的中文名，原样用
    m = str(d.get("model") or "").strip()
    if m in MODEL_CN:
        return MODEL_CN[m]
    for pre, cn in sorted(MODEL_CN.items(), key=lambda x: -len(x[0])):
        if m.startswith(pre):
            return cn
    cn2 = translate_en_name(n)        # 英文备注 → 中文
    if cn2:
        return cn2
    return n if n else m or "未知设备"

def is_online(d) -> bool:
    """严格判断：只有 True 才算在线，None/False/缺失=离线"""
    if not isinstance(d, dict):
        return False
    v = d.get("isOnline")
    if v is None:
        v = d.get("online")
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "online", "on")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v == 1
    return v is True

NEVER_CONTROL = ("router", "gateway", "repeater", "mesh", "光猫", "路由器", "网关")


def first_on_key(prop_list):
    """从属性表里挑「真正的开关」那个键。

    坑（实测）：多键开关里 on-2 可能只是「按键」状态（按键=人按了一下，不等于通电），
    真正的继电器是 on-10；还有 on-off-count 这种纯计数属性。
    直接按 siid 最小取会一直显示"开着"，所以必须看描述。
    """
    if not isinstance(prop_list, dict):
        return None
    try:
        real = on_keys(prop_list)
        if real:
            return real[0]
    except Exception:
        pass

    def siid(k):
        part = k.replace("_", "-").split("-")[1]
        return int(part) if part.isdigit() else 9999

    keys = [k for k in prop_list
            if k.replace("_", "-").startswith("on-") and siid(k) < 9000]
    if not keys:
        return None

    def is_real_switch(k):
        d = str(getattr(prop_list.get(k), "desc", "") or "")
        dl = d.lower()
        if any(w in dl for w in ("按键", "童锁", "指示灯", "倒计时", "开关次数",
                                 "锁定", "默认", "button", "key", "lock",
                                 "indicator", "count", "timer", "led", "default")):
            return False
        return ("开关" in d) or ("switch" in dl)

    pref = [k for k in keys if is_real_switch(k)]
    if pref:
        return min(pref, key=siid)
    _described = [k for k in keys
                  if str(getattr(prop_list.get(k), "desc", "") or "").strip()]
    pool = keys if not _described else [
        k for k in keys if not str(getattr(prop_list.get(k), "desc", "") or "").strip()]
    return min(pool, key=siid) if pool else None


def on_keys(prop_list):
    """列出所有「真正的开关」键（多键开关用），按 siid 升序"""
    if not isinstance(prop_list, dict):
        return []
    def siid(k):
        part = k.replace("_", "-").split("-")[1]
        return int(part) if part.isdigit() else 9999

    keys = [k for k in prop_list
            if k.replace("_", "-").startswith("on-") and siid(k) < 9000]
    def ok(k):
        d = str(getattr(prop_list.get(k), "desc", "") or "")
        dl = d.lower()
        if any(w in dl for w in ("按键", "童锁", "指示灯", "倒计时", "开关次数",
                                 "锁定", "默认", "button", "lock", "indicator",
                                 "count", "timer", "led", "default")):
            return False
        return ("开关" in d) or ("switch" in dl)
    real = [k for k in keys if ok(k)]
    # 有描述但描述全是童锁/次数等假按键时，不再回退到全部 on-N
    if real:
        pool = sorted(real, key=siid)
    else:
        _described = [k for k in keys
                      if str(getattr(prop_list.get(k), "desc", "") or "").strip()]
        pool = keys if not _described else sorted(
            [k for k in keys if not str(getattr(prop_list.get(k), "desc", "") or "").strip()],
            key=siid)
        if not pool:
            return []
    # 同一路会同时出现 on-2 / on_2，按 siid 去重（保留带横线的那个）
    seen, uniq = set(), []
    for k in pool:
        n = siid(k)
        if n in seen:
            continue
        seen.add(n)
        uniq.append(k)
    return uniq


_UNPROTECT = set()


def load_unprotect():
    """载入"用户明确解除保护"的设备（默认没有，安全优先）"""
    global _UNPROTECT
    try:
        _UNPROTECT = {str(x) for x in (load_cfg().get("unprotect") or [])}
    except Exception:
        _UNPROTECT = set()
    return _UNPROTECT


def add_unprotect(did):
    """用户手动解除某个设备的保护（需右键确认，默认不解除）"""
    cfg = load_cfg()
    lst = [str(x) for x in (cfg.get("unprotect") or [])]
    if str(did) not in lst:
        lst.append(str(did))
    cfg["unprotect"] = lst
    save_cfg(cfg)
    _UNPROTECT.add(str(did))
    return lst


def is_protected(d) -> bool:
    """真正的网关/路由器/中继本体：不提供控制（防止把全屋网络搞挂）。

    注意：用户自己的智能插座即使名字叫「路由器插座」，也只是插座，
    属于可控设备 —— 是否断电由用户自己决定，软件不做家长式管教。
    判定只看 model / spec_type，绝不因为名字里有"路由器"就禁控。
    """
    if not isinstance(d, dict):
        return True
    try:
        if str(d.get("did")) in _UNPROTECT:
            return False
    except Exception:
        pass

    import re as _re
    model_spec = (str(d.get("model", "")) + " " + str(d.get("spec_type", ""))).lower()
    segs = {x for x in _re.split(r"[.\s_\-/]+", model_spec) if x}
    if segs & {"gateway", "router", "repeater", "mesh"}:
        return True                      # 型号本身就是网络设备

    # 名字里带"网关/路由器"，但品类是插座/灯/开关 → 是用户设备，放行
    try:
        if bucket(d) in ("switch", "light", "ac", "curtain"):
            return False
    except Exception:
        pass
    cn = str(d.get("name", "")) + str(d.get("spec_type", ""))
    return any(k in cn for k in ("光猫", "网关", "中继", "路由"))


NON_CONTROL = (
    # 这些是「不可控」的器件类型关键词。
    # 注意：mesh / gateway 不能放这里！
    # 很多灯是 lemesh.light.*（LeMesh 是品牌），放 "mesh" 会把整屋灯全判成不可控。
    "wireless switch", "wireless-switch", "wireless_switch",
    "remote", "broadlink", "ir-remote", "infrared", "button", "motion",
    "sensor", "smoke",
    "scale", "watch", "doorbell", "thermometer", "hygrometer",
)


def is_controllable(d, props=None) -> bool:
    """是否真有可控开关。

    优先按已知品类；未知品类只有在**确实读到 on 属性**时才放行。
    这样新品牌/新品类不会被型号白名单误杀，同时传感器/锁/摄像头/
    网关仍然不会凭空获得开关。
    """
    if not isinstance(d, dict):
        return False
    b = bucket(d)
    s = (str(d.get("model", "")) + " " + str(d.get("spec_type", ""))).lower()
    if b in CONTROLLABLE_BUCKETS:
        return not any(k in s for k in NON_CONTROL)
    # 路由器/网关可以控制，但界面会要求二次确认；不再永久禁用。
    if b in ("router", "speaker") and props is not None:
        try:
            keys = props.keys() if isinstance(props, dict) else props
            norm = {str(k).replace("_", "-").lower() for k in keys}
            has_on = ("on" in norm or any(
                k.startswith("on-") and k[3:].isdigit() for k in norm))
            if has_on and not any(k in s for k in NON_CONTROL):
                return True
        except Exception:
            pass
    if b in ("other", "box") and props is not None:
        try:
            keys = props.keys() if isinstance(props, dict) else props
            norm = {str(k).replace("_", "-").lower() for k in keys}
            has_on = ("on" in norm or any(
                k.startswith("on-") and k[3:].isdigit() for k in norm))
            if has_on and not any(k in s for k in NON_CONTROL):
                return True
        except Exception:
            pass
    return False


def sort_devices(devs):
    def tier(d):
        if not is_online(d):
            return 3
        b = (str(d.get("spec_type","")) + " " + str(d.get("model",""))).lower()
        if any(k in b for k in ("switch","plug","light","aircondition","air-condition")):
            return 0
        if "camera" in b:
            return 1
        return 2
    return sorted(devs, key=lambda d: (tier(d), zh_name(d)))

def _load_cfg_raw() -> dict:
    """读配置：OSError 重试，解析失败回退 .bak；仍失败则禁写，绝不覆盖原文件。"""
    global _CFG_READ_FAILED, _CFG_RECOVERED_FROM_BAK
    _CFG_RECOVERED_FROM_BAK = False

    def _read_one(path):
        last = None
        for _ in range(3):
            try:
                return json.loads(path.read_text("utf-8")), None
            except OSError as e:
                last = e
                time.sleep(0.10)
            except Exception as e:
                return None, e
        return None, last

    data = None
    err = None
    _main_failed = False
    if CFG_PATH.exists():
        data, err = _read_one(CFG_PATH)
        if not isinstance(data, dict):
            _main_failed = True
    # 空对象也按损坏处理：正常保存不会把有内容的配置变成 {}，如果主文件
    # 突然成了 {} 且备份里还有用户设置，优先救回备份，避免一次误写把设备
    # 选择、窗口位置、账号状态等全部重置。
    if isinstance(data, dict) and not data and CFG_PATH.with_suffix(".json.bak").exists():
        _bak_empty, _berr_empty = _read_one(CFG_PATH.with_suffix(".json.bak"))
        if isinstance(_bak_empty, dict) and _bak_empty:
            data = _bak_empty
            _main_failed = True
            _CFG_RECOVERED_FROM_BAK = True
            logging.getLogger("cfg").warning(
                "主配置为空，已回退 config.json.bak；待下次保存时重建主配置")
    if not isinstance(data, dict) and CFG_PATH.with_suffix(".json.bak").exists():
        bak, berr = _read_one(CFG_PATH.with_suffix(".json.bak"))
        if isinstance(bak, dict):
            data = bak
            _main_failed = True
            _CFG_RECOVERED_FROM_BAK = True
            # 允许下一次 save_cfg 用“本次读到的备份内容”重建主配置；
            # 不能永久禁写，否则用户后续改设置全部静默丢失。
            _CFG_READ_FAILED = False
            logging.getLogger("cfg").warning(
                "主配置读取失败，已回退 config.json.bak；待下次保存时重建主配置")
            err = err or berr

    if not isinstance(data, dict):
        if not CFG_PATH.exists() and not CFG_PATH.with_suffix(".json.bak").exists():
            _CFG_READ_FAILED = False
            return _default_cfg()
        _CFG_READ_FAILED = True
        logging.getLogger("cfg").error("配置读取失败，使用默认；本次运行禁止回写")
        # 只在真正 JSON 解析错误时隔离；OSError/占用先保留原文件
        try:
            if isinstance(err, json.JSONDecodeError):
                import shutil
                bad = CFG_PATH.with_name(
                    "config.bad-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
                if CFG_PATH.exists():
                    shutil.copy2(CFG_PATH, bad)
                    logging.getLogger("cfg").warning("已隔离损坏配置：%s", bad)
        except Exception:
            pass
        return _default_cfg()

    _CFG_READ_FAILED = bool(_main_failed) and not _CFG_RECOVERED_FROM_BAK
    hot = dict(DEFAULT_HOTKEYS)
    for k, v in (data.get("hotkeys") or {}).items():
        if str(v or "").strip().lower() in LEGACY_HOTKEYS:
            v = ""
        hot[k] = v
    return {"hotkeys": hot, "streams": data.get("streams") or {},
            "theme": data.get("theme", "light"),
            "scene_hotkeys": data.get("scene_hotkeys") or {},
            "link_groups": data.get("link_groups") or [],
            "tray_hint_shown": bool(data.get("tray_hint_shown")),
            "gang_map": data.get("gang_map") or {},
            "bindings": data.get("bindings") or {},
            "local_scenes": data.get("local_scenes") or [],
            "widget_items": data.get("widget_items") or {},
            "widget_pos": data.get("widget_pos") or [],
            "schedules": data.get("schedules") or [],
            "command_hotkey": str(data.get("command_hotkey", "") or ""),
            "readonly_mode": bool(data.get("readonly_mode")),
            "app_lock": data.get("app_lock") or {},
            "sched_last": data.get("sched_last") or {},
            "voice_auto": bool(data.get("voice_auto", True)),
            "end_game_mode": str(data.get("end_game_mode") or ""),
            "room_icons": data.get("room_icons") or {},
            "float_widgets": data.get("float_widgets") or [],
            "desktop_floats": data.get("desktop_floats") or [],
            "device_float": data.get("device_float") or {},
            "win_geometry": data.get("win_geometry") or [],
            "win_maximized": bool(data.get("win_maximized")),
            "shortcuts_enabled": bool(data.get("shortcuts_enabled", False)),
            "confirm_toggle": data.get("confirm_toggle") or [],
            "unprotect": data.get("unprotect") or [],
            "personalization": data.get("personalization") or {},
            "dashboard_style": data.get("dashboard_style", "classic"),
            "device_card_width": data.get("device_card_width") or 0,
            "device_card_base": data.get("device_card_base") or 0,
            "device_card_pct": data.get("device_card_pct") or 100,
            "onboarding_version": int(data.get("onboarding_version") or 0)}




def _as_dict(v):
    return dict(v) if isinstance(v, dict) else {}


def _as_list(v):
    return list(v) if isinstance(v, (list, tuple)) else []


def _as_str(v, default=""):
    return v if isinstance(v, str) else default


def _default_cfg():
    return {
        "hotkeys": dict(DEFAULT_HOTKEYS), "streams": {}, "theme": "light",
        "scene_hotkeys": {}, "link_groups": [], "tray_hint_shown": False,
        "gang_map": {}, "bindings": {}, "unprotect": [],
        "local_scenes": [], "widget_items": {}, "widget_pos": [],
        "schedules": [], "command_hotkey": "", "readonly_mode": False,
        "app_lock": {}, "voice_auto": True, "end_game_mode": "",
        "sched_last": {}, "room_icons": {}, "float_widgets": [], "desktop_floats": [],
        "device_float": {},
        "win_geometry": [], "win_maximized": False, "shortcuts_enabled": False,
        "confirm_toggle": [], "onboarding_version": 0,
        "dashboard_style": "classic",
        "device_card_width": 0, "device_card_base": 0, "device_card_pct": 100,
        "personalization": {"glow": True, "glow_size": 180,
                            "glow_alpha": 100, "glow_interval": 24,
                            "glow_color": "blue", "glow_soft": 100,
                            "glow_breath": False, "glow_breath_speed": 2.0,
                            "glow_breath_depth": 22, "voice_chime": False,
                            "motion": True, "dots": False, "ambient": False,
                            "ambient_color": "blue", "ambient_alpha": 0,
                            "start_page": "dashboard", "auto_sync": True,
                            "sync_interval": 10, "flow": True, "game_hide": False,
                            "edge_snap": True, "edge_idle_sec": 5,
                            "detail_anim": True},
    }


def _normalize_cfg(raw):
    """任何历史版本/手改/损坏配置都收敛成 UI 能安全消费的类型"""
    base = _default_cfg()
    raw = raw if isinstance(raw, dict) else {}
    base.update({k: v for k, v in raw.items() if k in base})
    base["hotkeys"] = {str(k): _as_str(v) for k, v in _as_dict(base["hotkeys"]).items()}
    base["streams"] = _as_dict(base["streams"])
    base["theme"] = base["theme"] if base["theme"] in ("light", "dark") else "light"
    base["dashboard_style"] = (base["dashboard_style"]
                               if base["dashboard_style"] in ("promo", "classic")
                               else "classic")
    try:
        _zw = int(base.get("device_card_width") or 0)
        _zb = int(base.get("device_card_base") or 0)
        _zp = int(base.get("device_card_pct") or 100)
        if not (220 <= _zw <= 520 and 200 <= _zb <= 520 and 40 <= _zp <= 200):
            _zw, _zb, _zp = 0, 0, 100
    except Exception:
        _zw, _zb, _zp = 0, 0, 100
    base["device_card_width"], base["device_card_base"], base["device_card_pct"] = _zw, _zb, _zp
    base["scene_hotkeys"] = {str(k): _as_str(v) for k, v in _as_dict(base["scene_hotkeys"]).items()}
    base["gang_map"] = {str(k): _as_str(v) for k, v in _as_dict(base["gang_map"]).items()}
    base["bindings"] = {str(k): str(v) for k, v in _as_dict(base["bindings"]).items()}
    base["link_groups"] = [[str(x) for x in g] for g in _as_list(base["link_groups"])
                           if isinstance(g, (list, tuple)) and g]
    base["unprotect"] = [str(x) for x in _as_list(base["unprotect"])]
    base["local_scenes"] = [x for x in _as_list(base["local_scenes"]) if isinstance(x, dict)]
    base["schedules"] = [x for x in _as_list(base["schedules"]) if isinstance(x, dict)]
    _wp = _as_list(base["widget_pos"])
    try:
        base["widget_pos"] = ([int(_wp[0]), int(_wp[1])]
                              if len(_wp) >= 2 else [])
    except Exception:
        base["widget_pos"] = []
    _wg = _as_list(base["win_geometry"])
    base["win_geometry"] = [int(x) for x in _wg[:4]] if len(_wg) == 4 else []
    base["widget_items"] = _as_dict(base["widget_items"])
    base["sched_last"] = _as_dict(base["sched_last"])
    base["room_icons"] = {str(k): _as_str(v, "home") for k, v in _as_dict(base["room_icons"]).items()}
    base["float_widgets"] = [x for x in _as_list(base["float_widgets"]) if isinstance(x, dict)]
    _floats = []
    for _x in _as_list(base["desktop_floats"]):
        if not isinstance(_x, dict):
            continue
        try:
            _v = str(_x.get("variant") or "status")
            _v = {"clock": "digital"}.get(_v, _v)
            _floats.append({"variant": _v,
                            "x": int(_x.get("x", 100)),
                            "y": int(_x.get("y", 100))})
        except (TypeError, ValueError):
            continue
    base["desktop_floats"] = _floats
    # 单设备悬浮卡：只认 {did, x, y}；没有 did 或数据坏了就当作未设置。
    _df = _as_dict(base.get("device_float"))
    _df_did = _as_str(_df.get("did") or "").strip()
    if _df_did:
        try:
            _df_x = int(_df.get("x", 100))
            _df_y = int(_df.get("y", 100))
        except Exception:
            _df_x, _df_y = 100, 100
        base["device_float"] = {"did": _df_did, "x": _df_x, "y": _df_y}
    else:
        base["device_float"] = {}
    base["confirm_toggle"] = [str(x) for x in _as_list(base["confirm_toggle"])]
    base["command_hotkey"] = _as_str(base["command_hotkey"])
    # 旧的默认全局热键 Shift+Q 会吞掉正常输入的 Q（suppress=True），
    # 看起来像键盘失灵。1.2.2 起清空全局热键，命令台仍可从界面使用。
    if base["command_hotkey"].strip().lower().replace(" ", "") == "shift+q":
        base["command_hotkey"] = ""
    base["end_game_mode"] = base["end_game_mode"] if base["end_game_mode"] in ("float", "pin", "off") else ""
    base["readonly_mode"] = bool(base["readonly_mode"])
    base["voice_auto"] = bool(base["voice_auto"])
    base["tray_hint_shown"] = bool(base["tray_hint_shown"])
    base["app_lock"] = _as_dict(base["app_lock"])
    _p = _as_dict(base.get("personalization"))
    def _pi(k, d, lo, hi):
        try:
            return max(lo, min(hi, int(_p.get(k, d))))
        except Exception:
            return d
    _colors = ("blue", "mint", "violet", "amber", "rose")
    base["personalization"] = {
        "glow": bool(_p.get("glow", True)),
        "glow_size": _pi("glow_size", 180, 90, 280),
        "glow_alpha": _pi("glow_alpha", 100, 10, 100),
        "glow_interval": _pi("glow_interval", 24, 12, 60),
        "glow_color": _p.get("glow_color") if _p.get("glow_color") in _colors else "blue",
        "glow_soft": _pi("glow_soft", 100, 20, 100),
        "glow_breath": bool(_p.get("glow_breath", False)),
        "glow_breath_speed": max(0.4, min(4.0, _p.get("glow_breath_speed", 2.0) if isinstance(_p.get("glow_breath_speed"), (int, float)) else 2.0)),
        "glow_breath_depth": _pi("glow_breath_depth", 22, 0, 50),
        "voice_chime": bool(_p.get("voice_chime", False)),
        "motion": bool(_p.get("motion", True)),
        "dots": bool(_p.get("dots", False)),
        "ambient": bool(_p.get("ambient", False)),
        "ambient_color": _p.get("ambient_color") if _p.get("ambient_color") in _colors else "blue",
        "ambient_alpha": _pi("ambient_alpha", 0, 0, 100),
        "start_page": _p.get("start_page") if _p.get("start_page") in ("dashboard", "devices", "smart") else "dashboard",
        "auto_sync": bool(_p.get("auto_sync", True)),
        "sync_interval": _pi("sync_interval", 10, 10, 60),
        "flow": bool(_p.get("flow", True)),
        # 以下全是个性化面板里可改、app 也会读的字段。之前漏在白名单外，
        # 保存后下一次 load_cfg 就被丢掉（透明度、锁定、免打扰、全屏隐藏、
        # 点击外部关闭口令台全部会失效）。这里按面板的 DEFAULTS 补齐。
        "game_hide": bool(_p.get("game_hide", False)),
        "edge_snap": bool(_p.get("edge_snap", True)),
        "edge_idle_sec": _pi("edge_idle_sec", 5, 2, 30),
        "detail_anim": bool(_p.get("detail_anim", True)),
        "widget_opacity": _pi("widget_opacity", 100, 55, 100),
        "widget_lock": bool(_p.get("widget_lock", False)),
        "dnd_enabled": bool(_p.get("dnd_enabled", False)),
        "dnd_from": _pi("dnd_from", 22, 0, 23),
        "dnd_to": _pi("dnd_to", 7, 0, 23),
        "cmd_click_close": bool(_p.get("cmd_click_close", True)),
    }
    return base


def load_cfg() -> dict:
    return _normalize_cfg(_load_cfg_raw())


def save_cfg(cfg: dict):
    global _CFG_READ_FAILED, _CFG_RECOVERED_FROM_BAK
    if _CFG_READ_FAILED:
        logging.getLogger("cfg").warning("配置读取失败，跳过回写，避免覆盖原文件")
        return False
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        text = json.dumps(cfg, ensure_ascii=False, indent=2)
        tmp = CFG_PATH.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        if _CFG_RECOVERED_FROM_BAK:
            # 主配置当时读不出来，不能把它复制到 .bak 覆盖唯一的可用备份。
            # 只把原文件另存一份现场，再写新的主配置。
            try:
                if CFG_PATH.exists():
                    import shutil
                    bad = CFG_PATH.with_name(
                        "config.before-recover-%s.json" %
                        time.strftime("%Y%m%d-%H%M%S"))
                    shutil.copy2(CFG_PATH, bad)
                    logging.getLogger("cfg").warning(
                        "重建主配置前保留原文件：%s", bad)
            except Exception:
                pass
        else:
            try:
                if CFG_PATH.exists():
                    import shutil
                    shutil.copy2(CFG_PATH, CFG_PATH.with_suffix(".json.bak"))
            except Exception:
                pass
        os.replace(tmp, CFG_PATH)
        _CFG_RECOVERED_FROM_BAK = False
        return True
    except Exception:
        logging.getLogger("cfg").exception("保存配置失败")
        return False


# ---------------- 设备控制（供 UI 与热键共用） ----------------
def read_mode_map(ctrl, did):
    """从设备 spec 读 mode 的真实取值（不同型号编码不同）"""
    try:
        pl = ctrl.dev(did).prop_list
        key = next((k for k in ("mode", "operation-mode", "operation_mode")
                    if k in pl), None)
        prop = pl.get(key) if key else None
        vl = getattr(prop, "value_list", None) or []
        m = {}
        for it in vl:
            val = it.get("value")
            if val is None:
                continue
            desc = str(it.get("description") or "").lower()
            dzh = str(it.get("desc_zh_cn") or "")
            if "cool" in desc or "制冷" in dzh:
                m["cool"] = val
            elif "dry" in desc or "除湿" in dzh:
                m["dry"] = val
            elif "heat" in desc or "制热" in dzh:
                m["heat"] = val
            elif "fan" in desc or "送风" in dzh:
                m["fan"] = val
            elif "auto" in desc or "自动" in dzh:
                m["auto"] = val
        return m
    except Exception:
        return {}


class Controller:
    """薄薄一层：把 mijiaDevice 的异形接口收敛成 3 个方法，UI 侧只调这里。"""

    def __init__(self, api):
        self.api = api
        self.devs = {}
        self.props = {}
        self._write_locks = {}
        self._dev_rows = None
        import threading as _th
        self._write_guard = _th.Lock()

    def seed_devices(self, rows):
        """把本次设备列表快照交给 mijiaDevice 构造，避免每开一台设备都重拉列表。"""
        try:
            self._dev_rows = [d for d in (rows or []) if isinstance(d, dict)]
        except Exception:
            self._dev_rows = None

    def _write_lock(self, did):
        # 同一台设备的写命令串行执行，避免总览/面板/场景同时下发时乱序。
        import threading
        key = str(did)
        with self._write_guard:
            lock = self._write_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._write_locks[key] = lock
            return lock

    def dev(self, did):
        if did not in self.devs:
            api = self.api
            rows = getattr(self, "_dev_rows", None)
            if rows:
                class _SnapAPI:
                    def __init__(self, real):
                        self._real = real
                    def get_devices_list(self):
                        return rows
                    def __getattr__(self, name):
                        return getattr(self._real, name)
                api = _SnapAPI(self.api)
            try:
                self.devs[did] = mijiaDevice(api, did=did)
            except Exception:
                if api is not self.api:
                    self.devs[did] = mijiaDevice(self.api, did=did)
                else:
                    raise
        return self.devs[did]

    def all_on_keys(self, did):
        """该设备所有真正的开关路（多键开关按 siid 升序）"""
        try:
            pl = self.dev(did).prop_list
        except Exception:
            return []
        if "on" in pl:
            return ["on"]
        try:
            return on_keys(pl)
        except Exception:
            return []

    def on_key(self, did) -> str | None:
        """卡片跟踪的那一路：优先用用户手动指定的（gang_map），否则自动挑"""
        try:
            pl = self.dev(did).prop_list or {}
            if "on" in pl:
                return "on"
            try:
                m = (load_cfg().get("gang_map") or {}).get(str(did))
            except Exception:
                m = None
            if m and m in pl:
                try:
                    _real = set(on_keys(pl))
                except Exception:
                    _real = set()
                if m in _real or m == "on":
                    return m
            return first_on_key(pl)
        except Exception:
            return None

    def resolve_prop(self, did, prop):
        """把 UI 的短键/旧配置键映射到设备真实属性键。"""
        try:
            pl = self.dev(did).prop_list or {}
            p = str(prop or "")
            if p in pl:
                return p
            norm = {str(k).replace("_", "-").lower(): k for k in pl}
            def _bucket():
                _dv = self.dev(did)
                return bucket({"did": did,
                               "model": str(getattr(_dv, "model", "") or ""),
                               "spec_type": str(getattr(_dv, "spec_type", "") or "")})
            hit = norm.get(p.replace("_", "-").lower())
            if hit:
                return hit
            if p.replace("_", "-").lower() == "on":
                k = self.on_key(did)
                if k:
                    return k
            # 能力短键 → 跨品牌真实属性键；否则场景/旧配置传 brightness /
            # target-temp 时会在 Controller 属性校验处被误判“设备没有该属性”。
            _aliases = {
                "brightness": ("brightness", "brightness-level", "light-level"),
                "brightness-level": ("brightness", "brightness-level", "light-level"),
                "light-level": ("brightness", "brightness-level", "light-level"),
                "color-temperature": ("color-temperature", "color-temperature_",
                                      "color-temp", "color_temperature"),
                "color-temp": ("color-temperature", "color-temp", "color_temperature"),
                "target-temperature": ("target-temperature", "target-temp",
                                       "target_temperature", "target_temp"),
                "target-temp": ("target-temperature", "target-temp",
                                "target_temperature", "target_temp"),
                "mode": ("mode", "operation-mode", "operation_mode"),
                "fan-level": ("fan-level", "fan", "fan-speed", "fan_speed"),
                "fan": ("fan-level", "fan", "fan-speed", "fan_speed"),
                "fan-speed": ("fan-level", "fan", "fan-speed", "fan_speed"),
            }
            for _a in _aliases.get(p.replace("_", "-").lower(), ()):
                if _a in pl:
                    return _a
            # 开合类 position 互相映射；扫地机 position 是地图坐标，排除
            try:
                _p = p.replace("_", "-").lower()
                _dv0 = self.dev(did)
                _sig0 = (str(getattr(_dv0, "model", "") or "") + " "
                         + str(getattr(_dv0, "spec_type", "") or "")).lower()
                if not any(_k in _sig0 for _k in ("vacuum", "sweeper", "robot")):
                    if _p == "target-position" and "position" in pl:
                        return "position"
                    if _p == "position" and "target-position" in pl:
                        return "target-position"
            except Exception:
                pass
            # 空调缓存里可能只有短 temp；只对空调桶做这个兜底
            try:
                if p.replace("_", "-").lower() == "temp" and _bucket() == "ac":
                    for _a in ("target-temperature", "target-temp",
                               "target_temperature", "target_temp"):
                        if _a in pl:
                            return _a
            except Exception:
                pass
        except Exception:
            pass
        return str(prop or "")

    def switch(self, did, value: bool) -> bool:
        key = self.on_key(did)
        if not key:
            raise ValueError("该设备没有开关属性")
        # 走统一 set 入口，确保 policy 对旧 UI 的开关同样生效
        self.set(did, key, bool(value))
        return True

    def read(self, did, prop: str):
        pl = self.dev(did).prop_list
        actual = self.resolve_prop(did, prop)
        if actual not in pl:
            return None
        return self.dev(did).get(actual)

    def read_batch(self, did, props):
        """批量读多个属性：一次网络请求拿全部，避免 N 次往返。

        UI/worker 传来的可能是短标签或下划线写法，这里先映射回
        prop_list 的真实键，避免跨品牌设备“属性存在但永远读不到”。
        """
        pl = self.dev(did).prop_list
        _norm = {str(k).replace("_", "-").lower(): k for k in pl}
        params, keys = [], []
        for p in props:
            try:
                actual = p if p in pl else self.resolve_prop(did, p)
            except Exception:
                actual = p if p in pl else _norm.get(
                    str(p or "").replace("_", "-").lower())
            _m = getattr(pl.get(actual), "method", None) if actual else None
            if actual and isinstance(_m, dict) and "siid" in _m and "piid" in _m:
                params.append({"did": did, "siid": _m["siid"],
                               "piid": _m["piid"]})
                keys.append(p)
        if not params:
            return {}
        try:
            res = self.api.get_devices_prop(params)
        except Exception:
            logging.getLogger("api").exception("批量读失败")
            return {}
        idx = {}
        for item in (res or []):
            if isinstance(item, dict) and item.get("code", 0) == 0:
                idx[(item.get("siid"), item.get("piid"))] = item.get("value")
        out = {}
        for p, param in zip(keys, params):
            if (param["siid"], param["piid"]) in idx:
                out[p] = idx[(param["siid"], param["piid"])]
        return out

    # 这些错误码代表「网关已接收但无法确认」或「设备响应慢」，不是真失败
    SOFT_CODES = (-704083036, -704010000, -704220043, -704042011)

    def set(self, did, prop: str, value, strict=False):
        import os as _os
        if _os.environ.get("JIAMI_READONLY") == "1":
            logging.getLogger("api").warning("只读模式：拦截下发 %s=%r", prop, value)
            return True
        if _os.environ.get("JIAMI_AGENT_READONLY") == "1":
            logging.getLogger("api").warning("代理只读：拦截下发 %s=%r", prop, value)
            return True
        try:
            prop = self.resolve_prop(did, prop)
        except Exception:
            pass
        # 解析后仍可能落到 "on"（设备没有开关属性）：不要写一个不存在的假开关。
        # 属性表拿不到时也拒绝：宁可少控，不可把未知属性发给未知设备。
        from policy import PolicyError as _PE
        try:
            _pn = str(prop).replace("_", "-").lower()
            _pl0 = getattr(self.dev(did), "prop_list", {}) or {}
            if not _pl0:
                raise _PE("无法确认设备属性，已拒绝下发")
            if _pn == "on" and "on" not in _pl0 and not on_keys(_pl0):
                raise _PE("该设备没有开关属性")
            if (_pn.startswith("on-") and _pn[3:].isdigit()
                    and str(prop) not in _pl0):
                raise _PE("该设备没有这一路开关")
            if str(prop) not in _pl0:
                raise _PE("设备没有该属性")
            # 开关值归一：旧场景/旧配置可能存 "on"/"off"/"1"，设备要的是 bool
            if _pn == "on" or (_pn.startswith("on-") and _pn[3:].isdigit()):
                if isinstance(value, str):
                    _sv = value.strip().lower()
                    if _sv in ("1", "true", "on", "yes", "online",
                               "open", "opened", "locked"):
                        value = True
                    elif _sv in ("0", "false", "off", "no", "offline",
                                 "close", "closed", "unlock", "unlocked"):
                        value = False
                    else:
                        raise _PE("开关值无效")
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    value = value != 0
                elif not isinstance(value, bool):
                    raise _PE("开关值无效")
            # 旧配置里的数字字符串：能转就转成设备要的数值类型
            if isinstance(value, str):
                try:
                    _fv = float(value.strip())
                except Exception:
                    _fv = None
                if _fv is not None:
                    value = (_fv if ("temp" in _pn or "temperature" in _pn)
                             else int(_fv))
            if _pn in ("position", "target-position"):
                _dv0 = self.dev(did)
                _sig0 = (str(getattr(_dv0, "model", "") or "") + " "
                         + str(getattr(_dv0, "spec_type", "") or "")).lower()
                # 位置含义因品类而异：窗帘/晾衣架是开合高度，扫地机是地图坐标；
                # 只排除扫地机器人，不再只认 curtain。
                if any(_k in _sig0 for _k in ("vacuum", "sweeper", "robot")):
                    raise _PE("该设备不支持位置控制")
            # 设备自带 range 优先于全局保守范围；不同品牌同一属性范围不同。
            if not isinstance(value, bool) and value is not None:
                _rng = getattr(_pl0.get(str(prop)), "range", None)
                if isinstance(_rng, (list, tuple)) and len(_rng) >= 2:
                    try:
                        _v = float(value)
                        if not __import__("math").isfinite(_v):
                            raise _PE("数值无效")
                        _lo, _hi = float(_rng[0]), float(_rng[1])
                        if not (_lo <= _v <= _hi):
                            if _pn in ("position", "target-position"):
                                # 开合类 0/100 是常用值；设备范围 1–100 时夹到边界
                                value = _lo if _v < _lo else _hi
                                _v = float(value)
                            else:
                                raise _PE("数值超出设备范围")
                        if len(_rng) >= 3:
                            _step = float(_rng[2])
                            if _step > 0 and _pn in (
                                    "position", "target-position",
                                    "brightness", "brightness-level",
                                    "light-level", "color-temperature"):
                                # 滑块按更细的粒度走，设备步长更粗时就近吸附
                                _snap = _lo + round((_v - _lo) / _step) * _step
                                value = max(_lo, min(_hi, _snap))
                                _v = float(value)
                            elif _step > 0:
                                _q = (_v - _lo) / _step
                                if abs(_q - round(_q)) > 1e-6:
                                    raise _PE("数值不符合设备步长")
                    except _PE:
                        raise
                    except Exception:
                        pass
            if _pn in ("mode", "operation-mode", "operation_mode"):
                _vl = getattr(_pl0.get(str(prop)), "value_list", None)
                if (isinstance(_vl, (list, tuple)) and _vl
                        and all(isinstance(x, (int, float, str)) and
                                not isinstance(x, bool) for x in _vl)):
                    _ok = str(value) in {str(x) for x in _vl}
                    if not _ok:
                        try:
                            _fv = float(value)
                            _ok = any(abs(_fv - float(x)) < 1e-9 for x in _vl)
                        except Exception:
                            _ok = False
                    if not _ok:
                        raise _PE("模式不在设备支持范围")
            if _pn.startswith("on-") and _pn[3:].isdigit():
                _desc = str(getattr(_pl0.get(str(prop)), "desc", "") or "").lower()
                if any(w in _desc for w in ("童锁", "指示灯", "倒计时",
                                            "开关次数", "锁定", "默认",
                                            "button", "lock", "indicator",
                                            "count", "timer", "led", "default")):
                    raise _PE("该属性是设备状态，不是可控制开关")
        except _PE:
            raise
        except Exception as _e:
            from policy import PolicyError as _PE2
            raise _PE2("设备属性校验失败，已拒绝下发") from _e
        # 统一安全闸门：所有 UI/滑块/面板/场景最终都走这里，
        # 不允许某个入口绕过 policy 直接写锁/摄像头/网关/只读属性。
        _dev = {"did": str(did), "model": "", "spec_type": "", "name": ""}
        _caps = None
        _policy = None
        try:
            import policy as _policy, device_spec as _spec
            _dev_obj = self.dev(did)
            _dev = {"did": str(did),
                    "model": str(getattr(_dev_obj, "model", "") or ""),
                    "spec_type": str(getattr(_dev_obj, "spec_type", "") or ""),
                    "name": str(getattr(_dev_obj, "name", "") or "")}
            try:
                _pl = getattr(_dev_obj, "prop_list", {}) or {}
                # 传完整 prop 对象，保留 desc/range；只传 keys 会丢描述，
                # 可能让伪 on-N 在策略层看起来像真实开关。
                _caps = _spec.safe_parse(_dev, _pl or None)
            except Exception:
                # 属性表拿不到也必须保留 model 层的网关/门锁判断
                _caps = _spec.safe_parse(_dev, None)
        except Exception:
            logging.getLogger("api").debug("构建设备策略上下文失败", exc_info=True)
        if _policy is None:
            from policy import PolicyError as _PE3
            raise _PE3("策略模块不可用，已拒绝下发")
        try:
            _policy.check_write(_dev, _caps, prop, value)
        except Exception as _e:
            if _e.__class__.__name__ == "PolicyError":
                raise
            # 策略异常不能当成放行：未知能力/策略内部错误一律 fail closed
            logging.getLogger("api").exception("策略检查异常，拒绝写入")
            from policy import PolicyError as _PE4
            raise _PE4("策略检查异常，已拒绝下发") from _e
        # 写入审计：谁在什么时候对哪台设备下发了什么
        try:
            _nm = ""
            _ds = getattr(self, "devices", None)
            if callable(_ds):
                _ds = _ds()
            for _d in (_ds or []):
                if isinstance(_d, dict) and str(_d.get("did")) == str(did):
                    _nm = str(_d.get("name") or "")
                    break
            logging.getLogger("write").info(
                "设备写入 did=%s name=%s prop=%s value=%r", did, _nm, prop, value)
        except Exception:
            pass
        """下发指令。

        strict=False（默认）：超时/无法确认 视为「已发送」，不抛异常，
        避免网关子设备正常工作时被误报成失败。
        """
        try:
            with self._write_lock(did):
                _dev = self.dev(did)
                # 有些设备的 brightness 实际是枚举（0/1/2 自动/中/高），
                # 直接发 55 会让 mijiaAPI 抛“无效值”。先收敛到最近合法值。
                try:
                    _p = (getattr(_dev, "prop_list", {}) or {}).get(prop)
                    _vl = getattr(_p, "value_list", None)
                    if _vl is None and isinstance(_p, dict):
                        _vl = _p.get("value_list")
                    _nums = []
                    for _it in (_vl or []):
                        _v = _it.get("value") if isinstance(_it, dict) else _it
                        try:
                            _nums.append(float(_v))
                        except Exception:
                            pass
                    if _nums and isinstance(value, (int, float)):
                        if float(value) not in _nums:
                            _new = min(_nums, key=lambda x: abs(x - float(value)))
                            logging.getLogger("api").warning(
                                "属性 %s 不接受 %r，收敛到最近合法值 %r",
                                prop, value, _new)
                            value = int(_new) if _new.is_integer() else _new
                except Exception:
                    logging.getLogger("api").debug(
                        "属性值域检查失败", exc_info=True)
                _dev.set(prop, value)
            return True
        except Exception as e:
            code = getattr(e, "code", None)
            msg = str(e)
            soft = (code in self.SOFT_CODES) or ("超时" in msg) or ("无法判断" in msg)
            if soft and not strict:
                logging.getLogger("api").warning(
                    "指令已发送但未确认: %s %s=%r (%s)", did[-6:], prop, value, msg)
                return True          # 当作成功，UI 不回滚、不报错
            raise

    def run_scene(self, scene: dict) -> bool:
        import os as _os
        if _os.environ.get("JIAMI_READONLY") == "1":
            logging.getLogger("api").warning("只读模式：拦截执行场景 %s", scene.get("name"))
            return True
        return bool(self.api.run_scene(scene.get("scene_id"), scene.get("home_id")))
