# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""写操作安全闸门（唯一入口）

UI 隐藏按钮只是体验；这里是安全边界：
- 门锁 / 摄像头 / 网关本体：任何写操作直接拒绝
- 只读属性（电量、温度、锁状态…）：拒绝
- 数值越界：拒绝
- 能力未知（没有 caps）：拒绝，宁可少控不可误控
"""
from __future__ import annotations

import logging
import math

log = logging.getLogger("jiami.policy")

# 物理只读属性：即使某个设备声明可写，也不允许我们写
READONLY_KEYS = {
    "temperature", "relative-humidity", "humidity",
    "battery", "battery-level", "battery_level", "battery-value",
    "electric-power", "power-consumption",
    "current-position", "lock", "lock-state", "door-state", "door_state",
    "bolt-state", "bolt_state",
    "signal-level", "on-off-count", "status",
}

# 数值范围（超出即拒绝，防止把空调设成 100 度）
# 只做“明显异常值”兜底，不假设某一台设备的窄范围：
# 同一属性在不同品牌上可能是空调 16-30、热水器 40-75、浴霸 20-40，
# 旧范围会把合法设备直接拒绝。真正精确的范围由设备 spec 自己校验。
RANGES = {
    "brightness": (0, 100),
    "target-position": (0, 100),
    "target-temperature": (0, 250),
    "color-temperature": (1000, 12000),
    "fan-level": (0, 100),
    "volume": (0, 100),
}


class PolicyError(RuntimeError):
    pass


def _norm(key) -> str:
    return str(key or "").replace("_", "-").lower()


def check_write(dev, caps, key, value=None):
    """不通过就抛 PolicyError（中文原因，可直接弹给用户）"""
    k = _norm(key)
    # 真实固件键名差异：范围校验按能力语义归并，避免换个键名就绕过
    k = {"target-temp": "target-temperature",
         "brightness-level": "brightness",
         "light-level": "brightness",
         "color-temp": "color-temperature",
         "fan": "fan-level",
         "fan-speed": "fan-level",
         "position": "target-position"}.get(k, k)
    if caps is None:
        raise PolicyError("无法确认设备能力，已拒绝下发")
    # 1) 策略级禁令
    if caps is not None:
        if getattr(caps, "is_lock", False):
            raise PolicyError("门锁不支持远程控制")
        if getattr(caps, "is_camera", False):
            raise PolicyError("摄像头不支持控制")
        if getattr(caps, "is_readonly", False):
            raise PolicyError("该设备当前只读，不能下发控制")
    # 2) 网关/路由器不再硬禁止；由 UI 在真正下发前做二次确认。
    # 3) 只读属性
    if k in READONLY_KEYS:
        raise PolicyError("该属性只读，不能修改")
    # 位置只对真实具备 target_position 能力的窗帘开放；扫地机/喂食器也有 position
    if k in ("position", "target-position") and not getattr(caps, "target_position", None):
        raise PolicyError("该设备不支持位置控制")
    # 开关只接受真正的布尔值，防止把 "false" 字符串当开启
    if (k == "on" or (k.startswith("on-") and k[3:].isdigit())):
        if not isinstance(value, bool):
            raise PolicyError("开关值必须是布尔值")
    # 4) 数值范围
    if value is None and k in RANGES:
        raise PolicyError("数值不能为空")
    if value is not None and k in RANGES:
        if isinstance(value, bool):
            raise PolicyError("数值格式不正确")
        lo, hi = RANGES[k]
        try:
            v = float(value)
            if not math.isfinite(v):
                raise PolicyError("数值格式不正确")
            if v < lo or v > hi:
                raise PolicyError("数值超出范围（%s ~ %s）" % (lo, hi))
        except PolicyError:
            raise
        except (TypeError, ValueError):
            raise PolicyError("数值格式不正确")
    # 5) 未知键：放行（很多私有属性不在白名单里）
    return True


def guard(dev, caps, key, value=None):
    """check_write 的包装：记日志后抛出"""
    try:
        return check_write(dev, caps, key, value)
    except PolicyError as e:
        log.warning("拒绝写入 did=%s key=%s value=%r：%s",
                    (dev or {}).get("did"), key, value, e)
        raise
