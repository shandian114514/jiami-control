# -*- coding: utf-8 -*-
"""设备属性的通用显示：不针对某一台温湿度计写死。

任何设备推上来的 props 都按同一张表翻译；表里没有的键也会显示成
人类可读的键名 + 值，所以新增设备型号不需要改挂件代码。
"""
from __future__ import annotations

import re

# key: (中文名, 单位)
PROPS = {
    "temp": ("温度", "°C"), "temperature": ("温度", "°C"),
    "cur_temp": ("当前温度", "°C"), "current_temp": ("当前温度", "°C"),
    "target_temp": ("目标温度", "°C"),
    "hum": ("湿度", "%"), "humidity": ("湿度", "%"),
    "watt": ("功率", " W"), "power": ("功率", " W"),
    "energy": ("耗电", " kWh"), "electric_power": ("功率", " W"),
    "voltage": ("电压", " V"), "current": ("电流", " A"),
    "position": ("开合度", "%"), "target_position": ("目标开合度", "%"),
    "battery": ("电量", "%"), "battery_level": ("电量", "%"),
    "pm25": ("PM2.5", " μg/m³"), "pm10": ("PM10", " μg/m³"),
    "co2": ("CO₂", " ppm"), "tvoc": ("TVOC", " mg/m³"),
    "illuminance": ("照度", " lx"), "lux": ("照度", " lx"),
    "volume": ("音量", "%"), "speed": ("转速", ""), "rpm": ("转速", " rpm"),
    "mode": ("模式", ""), "fan": ("风速", ""),
    "fan_speed": ("风速", ""), "fan_level": ("风速", ""),
    "target_temperature": ("目标温度", "°C"),
    "water_level": ("水量", "%"), "weight": ("重量", " kg"),
    "body_fat": ("体脂", "%"), "heart_rate": ("心率", " bpm"),
    "steps": ("步数", ""), "distance": ("距离", " km"),
    "air_quality": ("空气质量", ""), "filter_life": ("滤芯剩余", "%"),
    "remaining": ("剩余", ""), "used_time": ("已用", ""),
    "status": ("状态", ""), "on": ("状态", ""),
    "fault": ("故障", ""), "color_temp": ("色温", " K"),
    "lock_state": ("门锁状态", ""), "lock-state": ("门锁状态", ""),
    "door_state": ("门状态", ""), "door-state": ("门状态", ""),
    "brightness": ("亮度", "%"), "child_lock": ("童锁", ""),
    "door": ("门", ""), "lock": ("锁", ""), "smoke": ("烟雾", ""),
    "motion": ("移动", ""), "contact": ("开合", ""),
    "temperature_value": ("温度", "°C"),
}

_HIDDEN = {"did", "model", "spec_type", "name", "room", "online", "__on"}

def _human_key(k):
    s = re.sub(r"[_\-]+", " ", str(k)).strip()
    return s[:1].upper() + s[1:] if s else "属性"

def _clean(v):
    if isinstance(v, bool):
        return "开启" if v else "关闭"
    if isinstance(v, float):
        return ("%.1f" % v).rstrip("0").rstrip(".")
    if isinstance(v, (dict, list, tuple)):
        return ""
    return str(v)

def label_unit(k):
    return PROPS.get(str(k), (_human_key(k), ""))

def format_value(k, v):
    if k in ("on", "status") and isinstance(v, bool):
        return "开启" if v else "关闭"
    if k in ("lock_state", "lock-state") and isinstance(v, bool):
        return "已上锁" if v else "未上锁"
    if k in ("battery", "battery_level", "battery-level") and isinstance(v, bool):
        return ""
    txt = _clean(v)
    if not txt:
        return ""
    label, unit = label_unit(k)
    if unit and isinstance(v, (int, float)) and not isinstance(v, bool):
        return txt + unit
    return txt

def rows(props):
    """按重要度返回 [(中文名, 显示值)]；未知属性也保留。"""
    if not isinstance(props, dict):
        return []
    out = []
    seen = set()
    for k in PROPS:
        if k in (props or {}) and props.get(k) is not None:
            v = format_value(k, props[k])
            if v:
                out.append((label_unit(k)[0], v))
                seen.add(k)
    for k, v in (props or {}).items():
        if k in seen or k in _HIDDEN:
            continue
        if v is None or isinstance(v, (dict, list, tuple)):
            continue
        if isinstance(v, bool) and not v:
            continue
        s = _clean(v)
        if not s:
            continue
        label, unit = label_unit(k)
        out.append((label, s + (unit if unit and isinstance(v, (int, float)) and not isinstance(v, bool) else "")))
    return out[:12]

def summary(props, default="在线"):
    """一格挂件显示的短摘要。"""
    if not isinstance(props, dict):
        return default
    p = props or {}
    for k in ("temp", "temperature", "cur_temp", "current_temp", "hum", "humidity",
              "pm25", "co2", "watt", "power", "brightness", "color_temp", "position", "battery",
              "battery_level", "illuminance", "lux", "volume", "speed",
              "weight", "body_fat", "heart_rate", "steps", "distance",
              "filter_life", "water_level", "remaining",
              "lock_state", "lock-state"):
        if p.get(k) is not None:
            _v = format_value(k, p[k])
            if k in ("battery", "battery_level") and _v:
                return "电量 " + _v
            return _v
    return default
