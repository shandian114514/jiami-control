# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""设备分类目录：分类（90+）× 图标桶（24）

- 分类：给类型页分组、给卡片显示中文名（吸顶灯 / 台灯 / 灯带 分开）
- 桶：只决定图标外观（上面三个都归 light 桶，用 BRIGHTNESS 图标）
- 认不出的 → 其他（QUESTION），只读但可尝试控制

匹配顺序：**先精确后模糊**，靠顺序解决关键词冲突。
"""
from __future__ import annotations

import logging

log = logging.getLogger("jiami.catalog")

# ---------------- 图标桶：bucket -> (中文桶名, FluentIcon 名) ----------------
BUCKETS = {
    "light":      ("灯",     "X:LIGHT"),
    "switch":     ("开关",   "X:SWITCH"),
    "plug":       ("插座",   "X:PLUG"),
    "curtain":    ("窗帘",   "X:CURTAIN"),
    "airer":      ("晾衣架", "ALIGNMENT"),
    "ac":         ("空调",   "X:AC"),
    "fan":        ("风扇",   "SPEED_HIGH"),
    "heater":     ("取暖",   "FRIGID"),
    "humidifier": ("加湿",   "LEAF"),
    "purifier":   ("净化",   "LEAF"),
    "cleaner":    ("清洁",   "ROBOT"),
    "vacuum":     ("吸尘",   "BROOM"),
    "washer":     ("洗护",   "ROTATE"),
    "fridge":     ("冰箱",   "UNIT"),
    "tv":         ("影音",   "VIDEO"),
    "speaker":    ("音箱",   "SPEAKERS"),
    "router":     ("路由",   "WIFI"),
    "camera":     ("摄像头", "CAMERA"),
    "lock":       ("门锁",   "CERTIFICATE"),
    "doorbell":   ("门铃",   "RINGER"),
    "sensor":     ("传感器", "HEART"),
    "health":     ("健康",   "CALORIES"),
    "kitchen":    ("厨房",   "CAFE"),
    "pet":        ("宠物",   "SHOPPING_CART"),
    "other":      ("其他",   "QUESTION"),
}

OTHER = ("其他", "other", "QUESTION")

# 分类级图标覆盖（同桶但想用更贴切的图标）
ICON_OVERRIDE = {
    "体脂秤": "X:SCALE",
    "按摩仪": "HEART",
    "健身器材": "CALORIES",
    "充电器": "UNIT",
    "猫眼": "VIEW",
    "手表/手环": "STOP_WATCH",
    "温湿度传感器": "X:THERMO",
    "人体传感器": "PEOPLE",
    "烟雾报警器": "MEGAPHONE",
    "燃气报警器": "MEGAPHONE",
    "水浸传感器": "X:WATER",
    "门窗传感器": "HOME",
    "光照传感器": "BRIGHTNESS",
    "投影仪": "PROJECTOR",
    "回音壁": "SPEAKERS",
    "显示器": "VIDEO",
    "电视": "VIDEO",
}

# ---------------- 分类表：顺序 = 优先级（先精确后模糊） ----------------
# 每条：(关键词元组, 分类中文, 桶)
CATEGORIES = [
    # ---- 灯 ----
    (("ceiling",), "吸顶灯", "light"),
    (("light.desk", "desk.lamp", "desklamp", "table.lamp", "deskmate"), "台灯", "light"),
    (("light.strip", "lightstrip", "led.strip"), "灯带", "light"),
    (("ambient", "color.light", "color.bulb", "rgb"), "氛围灯", "light"),
    (("night.light", "nightlight"), "夜灯", "light"),
    (("spotlight", "downlight", "track.light"), "筒射灯", "light"),
    (("plant.light", "grow.light"), "植物灯", "light"),
    (("pendant", "chandelier"), "吊灯", "light"),
    (("mirror.light",), "镜前灯", "light"),
    (("bulb",), "灯泡", "light"),
    # ---- 开关 / 遥控 ----
    (("wireless.switch", "button", "scene.switch"), "无线开关", "switch"),
    (("scene.panel", "scene.switch.panel"), "场景面板", "switch"),
    (("switch.module", "relay"), "开关模块", "switch"),
    (("remote", "controller"), "遥控器", "switch"),
    (("wall.switch", "switch"), "墙壁开关", "switch"),
    # ---- 插座 ----
    (("plug.meter", "meter.plug", "socket.meter"), "计量插座", "plug"),
    (("power.strip", "powerstrip", "strip.socket"), "插排", "plug"),
    (("wall.socket", "wall.outlet"), "墙壁插座", "plug"),
    (("plug", "socket", "outlet"), "智能插座", "plug"),
    (("charger", "fitting", "gan", "power.adapter"), "充电器", "plug"),
    # ---- 遮阳 / 晾晒 ----
    (("curtain.companion", "curtain.companion"), "窗帘伴侣", "curtain"),
    (("curtain", "motorized.curtain"), "窗帘电机", "curtain"),
    (("blind",), "百叶帘", "curtain"),
    (("roller",), "卷帘", "curtain"),
    (("airer", "clothes.rack", "dryer.rack"), "电动晾衣架", "airer"),
    (("desk.lift", "standing.desk"), "升降桌", "airer"),
    # ---- 环境 ----
    (("acpartner", "ac.partner"), "空调伴侣", "ac"),
    (("hvac", "thermostat", "central.ac"), "中央空调面板", "ac"),
    (("aircondition", "air.condition", "aircon"), "空调", "ac"),
    (("circulator", "circulation.fan"), "循环扇", "fan"),
    (("tower.fan",), "塔扇", "fan"),
    (("fan",), "风扇", "fan"),
    (("bath.heater", "bathroom.heater"), "浴霸", "heater"),
    (("heater", "warmer", "footbath"), "暖风机", "heater"),
    (("baseboard",), "踢脚线取暖", "heater"),
    (("heat.blanket", "electric.blanket"), "电热毯", "heater"),
    (("humidifier",), "加湿器", "humidifier"),
    (("aroma", "diffuser"), "香薰机", "humidifier"),
    (("purifier", "air.purifier"), "空气净化器", "purifier"),
    (("fresh.air", "ventilator"), "新风机", "purifier"),
    (("dehumidifier",), "除湿机", "purifier"),
    # ---- 清洁 ----
    (("robot.vacuum", "vacuum.robot", "sweeper"), "扫地机器人", "cleaner"),
    (("window.clean", "window.robot"), "擦窗机器人", "cleaner"),
    (("floor.washer", "wet.dry"), "洗地机", "vacuum"),
    (("mite", "mite.remover"), "除螨仪", "vacuum"),
    (("vacuum",), "吸尘器", "vacuum"),
    # ---- 洗护 ----
    (("washer.dryer", "wash.dry"), "洗烘一体", "washer"),
    (("dryer",), "烘干机", "washer"),
    (("washer", "washing.machine"), "洗衣机", "washer"),
    # ---- 厨房 ----
    (("rice.cooker", "cooker"), "电饭煲", "kitchen"),
    (("microwave",), "微波炉", "kitchen"),
    (("steamer",), "蒸箱", "kitchen"),
    (("oven",), "烤箱", "kitchen"),
    (("induction", "cooktop"), "电磁炉", "kitchen"),
    (("kettle",), "热水壶", "kitchen"),
    (("coffee",), "咖啡机", "kitchen"),
    (("dishwasher",), "洗碗机", "kitchen"),
    (("water.purifier", "purifier.water"), "净水器", "kitchen"),
    (("water.heater", "waterheater"), "热水器", "kitchen"),
    (("range.hood", "hood"), "抽油烟机", "kitchen"),
    (("gas.stove", "stove"), "燃气灶", "kitchen"),
    (("fridge", "refrigerator"), "冰箱", "fridge"),
    (("freezer",), "冷柜", "fridge"),
    # ---- 影音 ----
    (("projector",), "投影仪", "tv"),
    (("monitor",), "显示器", "tv"),
    (("television", " tv", "tv."), "电视", "tv"),
    (("soundbar",), "回音壁", "speaker"),
    (("wifispeaker", "speaker", "audio"), "音箱", "speaker"),
    # ---- 网络 ----
    (("repeater",), "中继器", "router"),
    (("mesh",), "Mesh", "router"),
    (("gateway",), "网关", "router"),
    (("router",), "路由器", "router"),
    # ---- 安防 ----
    (("peephole", "cat.eye", "cateye"), "猫眼", "camera"),
    (("camera", "ipc"), "摄像头", "camera"),
    (("doorbell", "bell"), "门铃", "doorbell"),
    (("kitchen", "cooker", "oven", "microwave", "dishwasher", "induction"), "厨房电器", "kitchen"),
    (("pet.", "pet.feeder", "pet.fountain", "litter", "cat.feeder", "dog.feeder"), "宠物设备", "pet"),
    (("safe", "cabinet.lock"), "保险箱", "lock"),
    (("doorlock", "door.lock", "lock"), "智能门锁", "lock"),
    (("smoke",), "烟雾报警器", "sensor"),
    (("gas.leak", "gas.sensor", "combustible"), "燃气报警器", "sensor"),
    (("water.leak", "leak"), "水浸传感器", "sensor"),
    (("magnet", "door.sensor", "window.sensor"), "门窗传感器", "sensor"),
    (("motion", "occupancy", "human"), "人体传感器", "sensor"),
    (("illumination", "light.sensor"), "光照传感器", "sensor"),
    (("temperature", "humidity", "thermo"), "温湿度传感器", "sensor"),
    # ---- 健康 ----
    (("blood.pressure", "sphygmo"), "血压计", "health"),
    (("thermometer",), "体温计", "health"),
    (("toothbrush",), "电动牙刷", "health"),
    (("shaver", "trimmer"), "剃须刀", "health"),
    (("watch", "band", "bracelet"), "手表/手环", "health"),
    (("massager", "massage"), "按摩仪", "health"),
    (("ab.wheel", "abwheel", "fitness"), "健身器材", "health"),
    (("scale", "body.fat", "weight"), "体脂秤", "health"),
    # ---- 宠物 ----
    (("feeder",), "喂食器", "pet"),
    (("fountain", "pet.water"), "宠物饮水机", "pet"),
    (("litter",), "猫砂盆", "pet"),
    # ---- 通用兜底（必须放最后，避免抢具体分类）----
    (("lamp",), "灯", "light"),
    (("light",), "灯", "light"),
    (("sensor",), "传感器", "sensor"),
    (("switch", "channel"), "开关", "switch"),
]

# 品牌/系列前缀，先剥掉避免误伤（不影响匹配，只做归一化）
_PREFIXES = ("mijia.", "cuco.", "lumi.", "yeelink.", "qmi.", "chuangmi.",
             "xiaomi.", "roidmi.", "isleep.", "viomi.", "hj.", "dmaker.")


def normalize(text) -> str:
    try:
        s = str(text or "").lower()
        for p in _PREFIXES:
            s = s.replace(p, "")
        return s
    except Exception:
        return ""


_MATCH_CACHE = {}


def match(*texts):
    """返回 (分类中文, 桶, 图标)。任何异常/认不出 → 其他。

    分类只由 model/spec_type 决定，每次 10 秒刷新都会被反复调用
    （parse/apply_view/类型页/仪表盘/挂件目录），因此缓存重复匹配结果。
    """
    key = None
    try:
        key = tuple(str(t or "") for t in texts)
        hit = _MATCH_CACHE.get(key)
        if hit is not None:
            return hit
    except Exception:
        key = None
    res = OTHER
    try:
        blob = " " + " ".join(normalize(t) for t in texts if t) + " "
        for keywords, category, bucket in CATEGORIES:
            for kw in keywords:
                if kw in blob:
                    res = (category, bucket, ICON_OVERRIDE.get(
                        category, BUCKETS[bucket][1]))
                    break
            if res is not OTHER:
                break
    except Exception:
        log.debug("分类匹配失败", exc_info=True)
        res = OTHER
    if key is not None:
        try:
            if len(_MATCH_CACHE) > 512:
                _MATCH_CACHE.clear()
            _MATCH_CACHE[key] = res
        except Exception:
            pass
    return res


def bucket_label(bucket) -> str:
    try:
        return BUCKETS.get(bucket, BUCKETS["other"])[0]
    except Exception:
        return "其他"


def icon_of(bucket, category=None) -> str:
    try:
        if category and category in ICON_OVERRIDE:
            return ICON_OVERRIDE[category]
        return BUCKETS.get(bucket, BUCKETS["other"])[1]
    except Exception:
        return "QUESTION"


def category_of(device) -> str:
    """给设备 dict 用：返回分类中文（未知 → 其他）"""
    try:
        if not isinstance(device, dict):
            return "其他"
        return match(device.get("model"), device.get("spec_type"))[0]
    except Exception:
        return "其他"


def bucket_of(device) -> str:
    try:
        if not isinstance(device, dict):
            return "other"
        return match(device.get("model"), device.get("spec_type"))[1]
    except Exception:
        return "other"


def all_categories():
    """类型页展示顺序：按桶分组，桶内按出现顺序；其他最后"""
    seen, out = set(), []
    for _, category, bucket in CATEGORIES:
        if category not in seen:
            seen.add(category)
            out.append((category, bucket))
    out.append(("其他", "other"))
    return out
