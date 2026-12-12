# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""真实控制组件：全部从「已缓存状态」秒渲染，控件直接下发 mijiaAPI

- AcBody    ：大号温度数字 + 加减 + 模式 + 风速 + 电源（真实）
- LightBody ：电源 + 真实亮度 / 真实色温滑块
- SimpleBody：插座/窗帘；门锁只读
- 通用：sliderPressed 期间标记占用，后台刷新跳过该设备；失败回滚 + InfoBar
"""
import functools
import logging
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QSlider, QVBoxLayout,
                               QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, PushButton, SwitchButton,
                            isDarkTheme)

import policy as _policy
from policy import PolicyError as _PolicyError

log = logging.getLogger("ctrl2")
FONT = "Microsoft YaHei UI"

T_MIN, T_MAX = 16, 30


def _to_bool(v):
    """不同固件可能把 on 返回成 "false"/"off"/0；不能直接 bool()。"""
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "on", "yes", "open", "opened")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v != 0
    if isinstance(v, (dict, list, tuple, set)):
        return False
    return bool(v)


def C():
    if isDarkTheme():
        return {"text": "#E5E7EB", "sub": "#9CA3AF", "track": "#3F444C",
                "card": "#2A2D33", "chip": "#343941", "chip_on": "#2563EB"}
    return {"text": "#1F2937", "sub": "#6B7280", "track": "#E9EDF2",
            "card": "#FFFFFF", "chip": "#F1F4F8", "chip_on": "#3B82F6"}


def F(size=13, bold=False):
    from PySide6.QtGui import QFont
    f = QFont(FONT)
    f.setPixelSize(size)
    f.setBold(bold)
    return f


class SafeSwitch(SwitchButton):
    """事件拦截版开关：鼠标事件就地 accept，绝不让父卡片收到（PySide6 没有 stopPropagation）"""

    def mousePressEvent(self, event):
        event.accept()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        event.accept()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        event.accept()


class _Bridge(QObject):
    ok = Signal(str, object)
    err = Signal(str, str)


def _safe_apply_state(fn):
    """任何设备状态字段异常都不能让 Qt 槽/面板崩溃。"""
    @functools.wraps(fn)
    def _wrapped(self, st):
        try:
            return fn(self, st)
        except Exception:
            log.debug("应用设备状态失败", exc_info=True)
            return None
    return _wrapped


class BaseBody(QWidget):
    warmup = False          # 预热时不做任何后台读
    """共用：异步下发 + 乐观更新 + 失败回滚 + 拖动占用标记"""

    def __init__(self, parent, card, ctrl, cache=None, lock=None, on_changed=None):
        super().__init__(parent)
        self.card = card
        self.ctrl = ctrl
        self.lock = lock or threading.Lock()
        self.on_changed = on_changed or (lambda: None)
        self.cache = dict(cache or {})
        self._bridge = _Bridge(self)
        self._bridge.ok.connect(self._on_ok)
        self._bridge.err.connect(self._on_err)
        self._dragging = 0
        self._last = {}
        # 真实开关属性名直接用卡片已解析的缓存，绝不在构造里同步请求规格
        self._on_key = getattr(card, "_on_key", None) or "on"
        self.setStyleSheet("background:transparent;")

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        fn = cls.__dict__.get("apply_state")
        if fn is not None:
            setattr(cls, "apply_state", _safe_apply_state(fn))

    def _drag(self, delta):
        self._dragging = max(0, self._dragging + int(delta))

    def is_occupied(self):
        return self._dragging > 0

    def _guard(self):
        return self.is_occupied()

    # ---------- 下发 ----------
    def push(self, prop, value, optimistic=None, widget=None):
        # 安全闸门：门锁/摄像头/网关/只读属性/越界值一律拦在本地
        try:
            _policy.check_write(getattr(self.card, "d", {}) or {},
                                getattr(self.card, "caps", None), prop, value)
        except _PolicyError as e:
            self._on_err(prop, str(e))
            return
        except Exception as e:
            # 策略异常不能当成放行；先本地拦下，Controller 还有第二道 fail-closed
            log.warning("面板策略检查异常，拒绝下发：%s", e)
            self._on_err(prop, "策略检查异常，已拒绝下发")
            return
        if getattr(self, "_inflight", False):
            self.toast("正在处理上一条指令，请稍后再试")
            return
        self._inflight = True
        if optimistic:
            optimistic()
        # 面板控制成功前先锁住背后的卡片，防止旧轮询值立刻把它刷回去
        try:
            self.card.lock(20.0, value if prop == self._on_key else None)
        except Exception:
            pass
        self._last[prop] = self.cache.get("on" if prop == self._on_key else prop)
        if widget is not None:
            widget.setEnabled(False)

        def work():
            with self.lock:
                self.ctrl.set(self.card.did, prop, value)
            return value

        from async_task import run
        def _ok(v):
            self._inflight = False
            try:
                self._bridge.ok.emit(prop, v)
            except RuntimeError:
                pass

        def _err(e):
            self._inflight = False
            try:
                self._bridge.err.emit(prop, e)
            except RuntimeError:
                pass

        try:
            run(work, on_ok=_ok, on_err=_err, timeout=8.0)
        except Exception as e:
            self._inflight = False
            try:
                self.card.lock(0.0)
            except Exception:
                pass
            if widget is not None:
                widget.setEnabled(True)
            log.warning("面板控制启动失败：%s", e)
            self.toast("设置失败：%s" % str(e)[:80])
            return
        if widget is not None:
            QTimer.singleShot(2500, lambda: widget.setEnabled(True))

    def _emit_ok(self, prop, value):
        try:
            self._bridge.ok.emit(prop, value)
        except RuntimeError:
            pass                 # 面板已销毁

    def _on_ok(self, prop, value):
        if isinstance(value, (int, float, bool)):
            self.cache["on" if prop == self._on_key else prop] = value
        self.on_changed()

    def _on_err(self, prop, msg):
        # 多键开关：缓存里没有该路的旧值，直接回读设备真实状态（最稳）
        if prop in (getattr(self, "_gang_sw", None) or {}):
            try:
                self.refresh()
            except Exception:
                log.debug("多键回读失败 %s", prop)
            self.toast(f"设置失败：{msg}")
            return
        try:
            self.card.lock(0.0)
        except Exception:
            pass
        prev = self._last.get(prop)
        if prev is not None:
            # 回滚时把真实 key 还原成 UI 认识的名字
            ui_prop = "on" if prop == self._on_key else prop
            self.apply_state({ui_prop: prev})
        self.toast(f"设置失败：{msg}")

    def toast(self, msg):
        try:
            from qfluentwidgets import InfoBar, InfoBarPosition
            InfoBar.error("嘉米智控", msg, duration=2400,
                          position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        except Exception:
            log.warning(msg)

    def apply_state(self, state):
        raise NotImplementedError


# ============================================================
# 空调
# ============================================================
    def _enable(self, on):
        """基类兜底：没有亮度/色温控件的设备也不会因缺方法崩溃"""
        for name in ("br", "ct"):
            if hasattr(self, name):
                getattr(self, name).setEnabled(_to_bool(on))


class AcBody(BaseBody):
    # _enable 由 BaseBody 统一提供；AcBody 的温控/模式/风速由 apply_state 控制
    def __init__(self, parent, card, ctrl, cache=None, lock=None, on_changed=None):
        super().__init__(parent, card, ctrl, cache, lock, on_changed)
        from api import read_mode_map
        self.mode_map = read_mode_map(ctrl, card.did)
        self.value_mode = {v: k for k, v in self.mode_map.items()}
        self._fan_key, self._fan_levels = self._read_fan_meta()
        _caps = getattr(card, "caps", None)
        self._temp_key = getattr(_caps, "target_temp", None) or "target-temperature"
        self._has_target_temp = self._supports(self._temp_key)
        self._temp_step = 1.0
        self._temp_min, self._temp_max, self._temp_levels = self._read_temp_range()
        self._build()
        self.apply_state(self.cache)
        if not BaseBody.warmup:
            QTimer.singleShot(0, self.refresh)

    def _supports(self, key):
        try:
            pl = self.ctrl.dev(self.card.did).prop_list or {}
            if key in pl:
                return True
            try:
                actual = self.ctrl.resolve_prop(self.card.did, key)
                return actual in pl
            except Exception:
                return False
        except Exception:
            return False

    def _fmt_temp(self, v):
        try:
            v = float(v)
        except Exception:
            return str(v)
        return str(int(round(v))) if abs(v - round(v)) < 1e-6 else "%.1f" % v

    def _read_temp_range(self):
        """温度范围来自真实 spec，不把 16–30 写死到所有品牌。"""
        try:
            _pl = self.ctrl.dev(self.card.did).prop_list or {}
            _want = getattr(self, "_temp_key", "target-temperature")
            try:
                _want = self.ctrl.resolve_prop(self.card.did, _want)
            except Exception:
                pass
            prop = _pl.get(_want) or _pl.get(
                getattr(self, "_temp_key", "target-temperature"))
            vals = []
            for item in (getattr(prop, "value_list", None) or []):
                if isinstance(item, dict) and item.get("value") is not None:
                    try:
                        vals.append(float(item["value"]))
                    except (TypeError, ValueError, OverflowError):
                        pass
            if vals:
                vals = sorted(set(vals))
                step = min((b - a for a, b in zip(vals, vals[1:])),
                           default=1.0) or 1.0
                self._temp_step = float(step)
                return min(vals), max(vals), vals
            rng = getattr(prop, "range", None)
            if isinstance(rng, (list, tuple)) and len(rng) >= 2:
                lo, hi = float(rng[0]), float(rng[1])
                step = float(rng[2]) if len(rng) > 2 else 1.0
                if step <= 0:
                    step = 1.0
                self._temp_step = step
                levels = []
                v = lo
                while v <= hi + 1e-9 and len(levels) < 400:
                    levels.append(round(v, 4))
                    v += step
                return lo, hi, levels
        except Exception:
            pass
        # 只有空调才默认 16~30；热水器/浴霸等目标温度没有 range 时不能用空调窄区间
        try:
            if str(getattr(self.card.caps, "bucket", "")) == "ac":
                self._temp_step = 1.0
                return T_MIN, T_MAX, []
        except Exception:
            pass
        self._temp_step = 1.0
        return 0.0, 100.0, []

    def _read_fan_meta(self):
        """按设备 spec 的真实风速属性/档位生成控件，不假设只有 3 档。"""
        fallback = (0, "自动"), (1, "一档"), (2, "二档"), (3, "三档")
        try:
            pl = self.ctrl.dev(self.card.did).prop_list or {}
        except Exception:
            return None, []
        key = next((k for k in ("fan-level", "fan", "fan-speed", "fan_speed")
                    if k in pl), None)
        if not key:
            return None, []
        prop = pl.get(key)
        levels = []
        try:
            for item in (getattr(prop, "value_list", None) or []):
                if not isinstance(item, dict):
                    continue
                v = int(item.get("value"))
                lab = str(item.get("desc_zh_cn") or item.get("description") or "").strip()
                low = lab.lower()
                if not lab or low == "null":
                    lab = "自动" if v == 0 else ("%d 档" % v)
                elif low == "auto":
                    lab = "自动"
                elif low in ("low", "medium", "high"):
                    lab = {"low": "低档", "medium": "中档", "high": "高档"}[low]
                elif low.startswith("level") or low.startswith("lever"):
                    tail = lab[5:].strip() if low.startswith("level") else lab[5:].strip()
                    lab = ("自动" if v == 0 else (tail + " 档" if tail else "%d 档" % v))
                levels.append((v, lab))
        except Exception:
            levels = []
        if not levels:
            try:
                rng = getattr(prop, "range", None)
                if isinstance(rng, (list, tuple)) and len(rng) >= 2:
                    lo, hi = int(rng[0]), int(rng[1])
                    step = max(1, int(rng[2])) if len(rng) > 2 else 1
                    levels = [(v, "自动" if v == 0 else ("%d 档" % v))
                              for v in range(lo, hi + 1, step)]
            except Exception:
                levels = []
        if not levels:
            # 没有真实档位元数据就不渲染风速条：宁可少一个控件，不给假档位
            return key, []
        # 去重并按数值排列；有些 spec 的 value-list 顺序是乱的
        uniq = {}
        for v, lab in levels:
            uniq[int(v)] = str(lab)
        return key, sorted(uniq.items())
    def _build(self):
        c = C()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 4, 24, 18)
        lay.setSpacing(14)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        row = QHBoxLayout()
        lb = BodyLabel("电源", self)
        lb.setFont(F(13))
        lb.setStyleSheet(f"background:transparent;color:{c['text']};")
        row.addWidget(lb, 1)
        self.power = SafeSwitch(self)
        for _set in ("setOnText", "setOffText", "setText"):
            try:
                getattr(self.power, _set)("")
            except Exception:
                pass
        self.power.checkedChanged.connect(self._on_power)
        row.addWidget(self.power)
        lay.addLayout(row)
        # 没有真实 on 属性（例如某些常电热水器/浴霸）不要摆一个点了就失败的电源开关
        if not self._supports(self._on_key):
            self.power.hide(); lb.hide()

        trow = QHBoxLayout()
        trow.setSpacing(10)
        self.minus = PushButton("－", self)
        self.plus = PushButton("＋", self)
        for b in (self.minus, self.plus):
            b.setFixedSize(52, 52)
            b.setFont(F(22, True))
            b.setStyleSheet(
                f"PushButton{{border-radius:26px;background:{c['chip']};"
                f"color:{c['text']};border:none;}}"
                f"PushButton:hover{{background:{c['track']};}}"
                f"PushButton:disabled{{color:{c['sub']};}}")
        self.minus.clicked.connect(lambda: self._step(-1))
        self.plus.clicked.connect(lambda: self._step(+1))
        if not getattr(self, "_has_target_temp", False):
            self.minus.setEnabled(False); self.plus.setEnabled(False)

        mid = QVBoxLayout()
        mid.setSpacing(0)
        self.temp_lbl = QLabel("—", self)
        self.temp_lbl.setFont(F(56, True))
        self.temp_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.temp_lbl.setStyleSheet(f"background:transparent;color:{c['text']};")
        if not getattr(self, "_has_target_temp", False):
            self.temp_lbl.setText("—")
        self.unit = CaptionLabel("°C", self)
        self.unit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.unit.setStyleSheet(f"background:transparent;color:{c['sub']};")
        mid.addWidget(self.temp_lbl)
        mid.addWidget(self.unit)
        trow.addWidget(self.minus)
        trow.addLayout(mid, 1)
        trow.addWidget(self.plus)
        lay.addLayout(trow)

        self.cur = CaptionLabel("", self)
        self.cur.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cur.setStyleSheet(f"background:transparent;color:{c['sub']};")
        lay.addWidget(self.cur)

        mrow = QHBoxLayout()
        mrow.setSpacing(10)
        self.mode_btns = {}
        if self.mode_map:
            for key, label in (("cool", "制冷"), ("heat", "制热"),
                               ("dry", "除湿"), ("fan", "送风"),
                               ("auto", "自动")):
                if key not in self.mode_map:
                    continue
                b = PushButton(label, self)
                b.setFixedHeight(38)
                b.setFont(F(13))
                b.clicked.connect(lambda _=False, k=key: self._set_mode(k))
                self.mode_btns[key] = b
                mrow.addWidget(b, 1)
        if self.mode_btns:
            lay.addLayout(mrow)
            # 首帧必须先把模式按钮刷成定制样式，不能停在 qfluent 默认按钮
            try:
                _cur = self.value_mode.get(self.cache.get("mode"))
                if _cur not in self.mode_btns:
                    _cur = next(iter(self.mode_btns))
                self._paint_mode(_cur)
            except Exception:
                log.debug("初始化模式样式失败", exc_info=True)

        self.fan = None
        self.fan_lbl = None
        if self._fan_levels:
            frow = QHBoxLayout()
            _fan_n = max(0, len(self._fan_levels) - 1)
            flb = CaptionLabel("风速 · %d 档" % _fan_n if _fan_n else "风速", self)
            flb.setStyleSheet(f"background:transparent;color:{c['sub']};")
            frow.addWidget(flb, 1)
            self.fan_lbl = CaptionLabel("—", self)
            self.fan_lbl.setStyleSheet(f"background:transparent;color:{c['text']};")
            frow.addWidget(self.fan_lbl)
            lay.addLayout(frow)
            self.fan = QSlider(Qt.Orientation.Horizontal, self)
            self.fan.setRange(0, max(0, len(self._fan_levels) - 1))
            self.fan.setSingleStep(1)
            self.fan.setPageStep(1)
            self.fan.setTickPosition(QSlider.TickPosition.TicksBelow)
            self.fan.setTickInterval(1)
            self.fan.setValue(0)
            self.fan.setMinimumHeight(26)
            self.fan.setStyleSheet(self._slider_qss(c, "#38BDF8"))
            self.fan.sliderPressed.connect(lambda: self._drag(+1))
            self.fan.sliderReleased.connect(lambda: self._drag(-1))
            self.fan.sliderReleased.connect(self._commit_fan)
            self.fan.valueChanged.connect(self._on_fan)
            lay.addWidget(self.fan)

    def _slider_qss(self, c, color):
        return f"""
QSlider::groove:horizontal {{height:6px;background:{c['track']};border-radius:3px;}}
QSlider::sub-page:horizontal {{background:{color};border-radius:3px;}}
QSlider::handle:horizontal {{width:18px;height:18px;margin:-6px 0;background:{color};border-radius:9px;}}
QSlider::handle:horizontal:disabled {{background:{c['sub']};}}
"""

    def _drag(self, delta):
        self._dragging = max(0, self._dragging + delta)

    def apply_state(self, st):
        if not st:
            return
        on = st.get("on")
        if on is not None:
            self.power.blockSignals(True)
            self.power.setChecked(_to_bool(on))
            self.power.blockSignals(False)
            # 关机时温度/模式/风速不该能点
            for w in (getattr(self, "minus", None), getattr(self, "plus", None)):
                if w is not None:
                    w.setEnabled(_to_bool(on) and self._has_target_temp)
            if getattr(self, "fan", None) is not None:
                self.fan.setEnabled(_to_bool(on))
            for b in (getattr(self, "mode_btns", None) or {}).values():
                b.setEnabled(_to_bool(on))
        gangs = st.get("gangs") or {}
        if gangs and getattr(self, "_gang_sw", None):
            for k, v in gangs.items():
                sw = self._gang_sw.get(k)
                if sw is not None and v is not None:
                    sw.blockSignals(True)
                    sw.setChecked(_to_bool(v))
                    sw.blockSignals(False)
            for w in (self.minus, self.plus):
                w.setEnabled(_to_bool(on))
            if self.fan is not None:
                self.fan.setEnabled(_to_bool(on))
            for b in self.mode_btns.values():
                b.setEnabled(_to_bool(on))
        t = st.get("temp")
        if (isinstance(t, (int, float)) and not isinstance(t, bool)
                and self._has_target_temp):
            t = max(self._temp_min, min(self._temp_max, float(t)))
            self.temp_lbl.setText(self._fmt_temp(t))
            self.cache["temp"] = t
        mode = st.get("mode")
        if isinstance(mode, (int, float)) and int(mode) in self.value_mode:
            self._paint_mode(self.value_mode[int(mode)])
        cur = st.get("cur_temp")
        if (isinstance(cur, (int, float)) and not isinstance(cur, bool)
                and -50 <= float(cur) <= 250):
            self.cur.setText(f"室内 {cur:.1f}°C")
        fan = st.get("fan")
        if not isinstance(fan, (int, float)):
            fan = st.get(self._fan_key)
        if isinstance(fan, (int, float)) and self.fan is not None:
            idx = next((i for i, (v, _lab) in enumerate(self._fan_levels)
                        if int(v) == int(fan)), 0)
            self.fan.blockSignals(True)
            self.fan.setValue(idx)
            self.fan.blockSignals(False)
            self.fan_lbl.setText(self._fan_levels[idx][1])

    def _paint_mode(self, mode):
        c = C()
        for k, b in self.mode_btns.items():
            if k == mode:
                b.setStyleSheet(
                    f"PushButton{{border-radius:10px;border:none;font-weight:600;"
                    f"background:{c['chip_on']};color:#FFFFFF;}}")
            else:
                b.setStyleSheet(
                    f"PushButton{{border-radius:10px;border:none;"
                    f"background:{c['chip']};color:{c['text']};}}"
                    f"PushButton:hover{{background:{c['track']};}}")
        self.cache["mode"] = mode

    def _needs_power_confirm(self):
        try:
            import api as A
            want = {str(x) for x in (A.load_cfg().get("confirm_toggle") or [])}
            return str(self.card.did) in want
        except Exception:
            return True

    def _confirm_power(self, on):
        if not self._needs_power_confirm():
            return True
        try:
            from confirm_dialog import ToggleConfirmDialog
            dlg = ToggleConfirmDialog(str(getattr(self.card, "name", "空调")),
                                       _to_bool(on), self.window())
            return dlg.exec() == 1
        except Exception:
            log.debug("空调电源确认框失败，按原设置继续", exc_info=True)
            return False

    def _on_power(self, on):
        if not self._confirm_power(on):
            self.apply_state({"on": not _to_bool(on)})
            self._enable(not _to_bool(on))
            return
        self.apply_state({"on": _to_bool(on)})
        self._enable(_to_bool(on))
        self.push(self._on_key, _to_bool(on))

    def _step(self, d):
        if not self._has_target_temp:
            return
        _raw_t = self.cache.get("temp")
        t = float(_raw_t) if _raw_t is not None else 24.0
        if self._temp_levels:
            idx = min(range(len(self._temp_levels)),
                      key=lambda i: abs(self._temp_levels[i] - t))
            idx = max(0, min(len(self._temp_levels) - 1, idx + d))
            t = self._temp_levels[idx]
        else:
            t = max(self._temp_min,
                    min(self._temp_max, t + d * getattr(self, "_temp_step", 1.0)))
        self.temp_lbl.setText(self._fmt_temp(t))
        self.cache["temp"] = t
        self.push(self._temp_key, t)

    def _set_mode(self, key):
        val = self.mode_map.get(key)
        if val is None:
            return
        self._paint_mode(key)
        self.push("mode", val)

    def _fan_value(self):
        try:
            if self.fan is None or not self._fan_levels:
                return None, ""
            idx = max(0, min(len(self._fan_levels) - 1, int(self.fan.value())))
            return int(self._fan_levels[idx][0]), self._fan_levels[idx][1]
        except Exception:
            return None, ""

    def _on_fan(self, idx):
        _v, lab = self._fan_value()
        self.fan_lbl.setText(lab)
        if self._dragging:
            return
        self.push(self._fan_key, _v)

    def _commit_fan(self):
        """松手才真正下发风速（拖动过程中只更新界面）"""
        try:
            _v, _lab = self._fan_value()
            if _v is None or not self._fan_key:
                return
            self.push(self._fan_key, _v)
        except Exception:
            log.debug("风速下发失败")

    def refresh(self):
        if BaseBody.warmup:
            return
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        if self._guard():
            return
        try:
            key = self.ctrl.on_key(self.card.did) or "on"
            with self.lock:
                _keys = [key, self._temp_key, "mode", "temperature"]
                if self._fan_key:
                    _keys.append(self._fan_key)
                vals = self.ctrl.read_batch(self.card.did, _keys)
            self._emit_ok("__state__", {
                "on": vals.get(key), "temp": vals.get(self._temp_key),
                "mode": vals.get("mode"), "fan": vals.get(self._fan_key),
                "cur_temp": vals.get("temperature")})
        except Exception:
            log.exception("读空调状态失败")

    def _on_ok(self, prop, value):
        if prop == "__state__" and isinstance(value, dict):
            self.apply_state(value)
            return
        super()._on_ok(prop, value)


# ============================================================
# 灯
# ============================================================
class LightBody(BaseBody):
    def __init__(self, parent, card, ctrl, cache=None, lock=None, on_changed=None):
        super().__init__(parent, card, ctrl, cache, lock, on_changed)
        self._support = self._detect_support()
        _caps = getattr(self.card, "caps", None)
        self._br_key = getattr(_caps, "brightness", None) or "brightness"
        self._ct_key = getattr(_caps, "color_temp", None) or "color-temperature"
        self._build()
        self.apply_state(self.cache)
        if not BaseBody.warmup:
            QTimer.singleShot(0, self.refresh)

    def _detect_support(self):
        # 用设备卡已解析的能力，避免首次打开抽屉时同步拉规格导致卡死
        caps = getattr(self.card, "caps", None)
        support = {"brightness": bool(getattr(caps, "brightness", None)),
                   "color_temp": bool(getattr(caps, "color_temp", None)),
                   "watt": bool(getattr(caps, "electric_power", None)),
                   "energy": bool(getattr(caps, "electric_power", None))}
        self._ct_lo, self._ct_hi, self._ct_default = 2700, 6500, 4000
        self._ct_levels = []
        self._br_lo, self._br_hi, self._br_default = 0, 100, 60
        if support["brightness"]:
            try:
                _pl = self.ctrl.dev(self.card.did).prop_list or {}
                _want = getattr(caps, "brightness", "brightness")
                try:
                    _want = self.ctrl.resolve_prop(self.card.did, _want)
                except Exception:
                    pass
                _p = _pl.get(_want) or _pl.get(getattr(caps, "brightness", "brightness"))
                _vals = []
                for _it in (getattr(_p, "value_list", None) or []):
                    if isinstance(_it, dict) and _it.get("value") is not None:
                        try:
                            _vals.append(int(_it["value"]))
                        except (TypeError, ValueError, OverflowError):
                            pass
                if _vals:
                    self._br_lo, self._br_hi = max(0, min(_vals)), min(100, max(_vals))
                    self._br_default = self._br_lo + (self._br_hi - self._br_lo) // 2
                else:
                    _rng = getattr(_p, "range", None)
                    if isinstance(_rng, (list, tuple)) and len(_rng) >= 2:
                        self._br_lo, self._br_hi = int(_rng[0]), int(_rng[1])
                        self._br_default = (self._br_lo + self._br_hi) // 2
            except Exception:
                pass
        if support["color_temp"]:
            try:
                _pl = self.ctrl.dev(self.card.did).prop_list or {}
                _want = getattr(caps, "color_temp", "color-temperature")
                try:
                    _want = self.ctrl.resolve_prop(self.card.did, _want)
                except Exception:
                    pass
                prop = _pl.get(_want) or _pl.get(
                    getattr(caps, "color_temp", "color-temperature"))
                vals = []
                for item in (getattr(prop, "value_list", None) or []):
                    if isinstance(item, dict) and item.get("value") is not None:
                        try:
                            vals.append(int(item["value"]))
                        except (TypeError, ValueError, OverflowError):
                            pass
                if vals:
                    self._ct_levels = sorted(set(vals))
                    self._ct_lo, self._ct_hi = min(vals), max(vals)
                    self._ct_default = self._ct_levels[len(self._ct_levels) // 2]
                else:
                    rng = getattr(prop, "range", None)
                    if isinstance(rng, (list, tuple)) and len(rng) >= 2:
                        self._ct_lo, self._ct_hi = int(rng[0]), int(rng[1])
                        self._ct_default = (self._ct_lo + self._ct_hi) // 2
            except Exception:
                pass
        return support

    def _build(self):
        c = C()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 4, 24, 18)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        row = QHBoxLayout()
        lb = BodyLabel("电源", self)
        lb.setFont(F(13))
        lb.setStyleSheet(f"background:transparent;color:{c['text']};")
        row.addWidget(lb, 1)
        self.power = SafeSwitch(self)
        for _set in ("setOnText", "setOffText", "setText"):
            try:
                getattr(self.power, _set)("")
            except Exception:
                pass
        self.power.checkedChanged.connect(self._on_power)
        row.addWidget(self.power)
        lay.addLayout(row)
        try:
            _pl = self.ctrl.dev(self.card.did).prop_list or {}
            if self._on_key not in _pl:
                self.power.hide(); lb.hide()
        except Exception:
            pass

        if self._support["brightness"]:
            self.br = self._make_slider(c, self._br_lo, self._br_hi,
                                         self._br_default, "#3B82F6")
            self.br_lbl = self._val(c, "—")
            self.br.valueChanged.connect(self._on_br)
            self.br.sliderReleased.connect(self._commit_br)
            lay.addLayout(self._row("亮度", self.br, self.br_lbl, c))

        if self._support["color_temp"]:
            self.ct = self._make_slider(c, self._ct_lo, self._ct_hi,
                                        self._ct_default, "#F59E0B")
            self.ct_lbl = self._val(c, "—")
            self.ct.valueChanged.connect(self._on_ct)
            self.ct.sliderReleased.connect(self._commit_ct)
            lay.addLayout(self._row("色温", self.ct, self.ct_lbl, c))

        if self._support["watt"] or self._support["energy"]:
            self.stat = CaptionLabel("功率 —", self)
            self.stat.setStyleSheet(f"background:transparent;color:{c['sub']};")
            lay.addWidget(self.stat)

    def _make_slider(self, c, lo, hi, v, color):
        s = QSlider(Qt.Orientation.Horizontal, self)
        s.setRange(lo, hi)
        s.setValue(v)
        s.setMinimumHeight(28)
        s.setStyleSheet(f"""
QSlider::groove:horizontal {{height:6px;background:{c['track']};border-radius:3px;}}
QSlider::sub-page:horizontal {{background:{color};border-radius:3px;}}
QSlider::handle:horizontal {{width:18px;height:18px;margin:-6px 0;background:{color};border-radius:9px;}}
QSlider::handle:horizontal:disabled {{background:{c['sub']};}}
""")
        s.sliderPressed.connect(lambda: self._drag(+1))
        s.sliderReleased.connect(lambda: self._drag(-1))
        return s

    def _val(self, c, text):
        lb = CaptionLabel(text, self)
        lb.setMinimumWidth(52)
        lb.setStyleSheet(f"background:transparent;color:{c['text']};")
        return lb

    def _row(self, label, slider, val, c):
        box = QVBoxLayout()
        box.setSpacing(2)
        lb = CaptionLabel(label, self)
        lb.setStyleSheet(f"background:transparent;color:{c['sub']};")
        box.addWidget(lb)
        h = QHBoxLayout()
        h.addWidget(slider, 1)
        h.addWidget(val)
        box.addLayout(h)
        return box

    def _drag(self, delta):
        self._dragging = max(0, self._dragging + delta)

    def apply_state(self, st):
        if not st:
            return
        on = st.get("on")
        if on is not None:
            self.power.blockSignals(True)
            self.power.setChecked(_to_bool(on))
            self.power.blockSignals(False)
            self._enable(_to_bool(on))
        gangs = st.get("gangs") or {}
        if gangs and getattr(self, "_gang_sw", None):
            for k, v in gangs.items():
                sw = self._gang_sw.get(k)
                if sw is not None and v is not None:
                    sw.blockSignals(True)
                    sw.setChecked(_to_bool(v))
                    sw.blockSignals(False)
            self._enable(_to_bool(on))
        if (hasattr(self, "br") and isinstance(st.get("brightness"), (int, float))
                and not isinstance(st.get("brightness"), bool)):
            br = max(self._br_lo, min(self._br_hi, int(st["brightness"])))
            if not self._dragging:
                self.br.blockSignals(True)
                self.br.setValue(br)
                self.br.blockSignals(False)
            self.br_lbl.setText(f"{br}%")
            self.cache["brightness"] = br
        if (hasattr(self, "ct") and isinstance(st.get("color_temp"), (int, float))
                and not isinstance(st.get("color_temp"), bool)):
            ct = max(self._ct_lo, min(self._ct_hi, int(st["color_temp"])))
            if not self._dragging:
                self.ct.blockSignals(True)
                self.ct.setValue(ct)
                self.ct.blockSignals(False)
            self.ct_lbl.setText(f"{ct}K")
            self.cache["color_temp"] = ct
        if hasattr(self, "stat"):
            w, e = st.get("watt"), st.get("energy")
            parts = []
            if isinstance(w, (int, float)) and not isinstance(w, bool):
                parts.append(f"功率 {w}W")
            if isinstance(e, (int, float)) and not isinstance(e, bool):
                parts.append(f"电量 {e}kWh")
            self.stat.setText(" · ".join(parts) if parts else "功率 —")

    def _enable(self, on):
        for name in ("br", "ct"):
            if hasattr(self, name):
                getattr(self, name).setEnabled(on)

    def _needs_power_confirm(self):
        try:
            import api as A
            want = {str(x) for x in (A.load_cfg().get("confirm_toggle") or [])}
            return str(self.card.did) in want
        except Exception:
            return True

    def _confirm_power(self, on):
        if not self._needs_power_confirm():
            return True
        try:
            from confirm_dialog import ToggleConfirmDialog
            dlg = ToggleConfirmDialog(str(getattr(self.card, "name", "设备")),
                                       _to_bool(on), self.window())
            return dlg.exec() == 1
        except Exception:
            log.debug("空调电源确认框失败，按原设置继续", exc_info=True)
            return False

    def _on_power(self, on):
        if not self._confirm_power(on):
            self.apply_state({"on": not _to_bool(on)})
            self._enable(not _to_bool(on))
            return
        self.apply_state({"on": _to_bool(on)})
        self._enable(_to_bool(on))
        self.push(self._on_key, _to_bool(on))

    def _on_br(self, v):
        self.br_lbl.setText(f"{v}%")
        self.cache["brightness"] = v
        if self._dragging:
            return
        self.push(self._br_key, int(v))

    def _ct_value(self, v):
        try:
            if self._ct_levels:
                return min(self._ct_levels, key=lambda x: abs(int(x) - int(v)))
        except Exception:
            pass
        return int(v)

    def _on_ct(self, v):
        v = self._ct_value(v)
        self.ct_lbl.setText(f"{v}K")
        self.cache["color_temp"] = v
        if self._dragging:
            return
        self.push(self._ct_key, int(v))

    def _commit_br(self):
        try:
            self.push(self._br_key, int(self.br.value()))
        except Exception:
            log.debug("亮度下发失败")

    def _commit_ct(self):
        try:
            self.push(self._ct_key, self._ct_value(self.ct.value()))
        except Exception:
            log.debug("色温下发失败")

    def refresh(self):
        if BaseBody.warmup:
            return
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        if self._guard():
            return
        try:
            key = self.ctrl.on_key(self.card.did) or "on"
            keys = [key]
            if self._support["brightness"]:
                keys.append(self._br_key)
            if self._support["color_temp"]:
                keys.append(self._ct_key)
            if self._support["watt"]:
                keys.append("electric-power")
            if self._support["energy"]:
                keys.append("power-consumption")
            with self.lock:
                vals = self.ctrl.read_batch(self.card.did, keys)
            self._emit_ok("__state__", {
                "on": vals.get(key), "brightness": vals.get(self._br_key),
                "color_temp": vals.get(self._ct_key),
                "watt": vals.get("electric-power"),
                "energy": vals.get("power-consumption")})
        except Exception:
            log.exception("读灯状态失败")

    def _on_ok(self, prop, value):
        if prop == "__state__" and isinstance(value, dict):
            self.apply_state(value)
            return
        super()._on_ok(prop, value)


# ============================================================
# 插座 / 窗帘 / 门锁（只读）
# ============================================================
class SimpleBody(BaseBody):
    def __init__(self, parent, card, ctrl, cache=None, lock=None, on_changed=None,
                 readonly=False):
        super().__init__(parent, card, ctrl, cache, lock, on_changed)
        self.readonly = readonly
        self.fan = None
        self.fan_lbl = None
        self._fan_key = None
        self._fan_levels = []
        self._build()
        self.apply_state(self.cache)
        if not BaseBody.warmup:
            QTimer.singleShot(0, self.refresh)

    def _build(self):
        c = C()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 4, 24, 18)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        row = QHBoxLayout()
        lb = BodyLabel("电源" if not self.readonly else "状态", self)
        lb.setFont(F(13))
        lb.setStyleSheet(f"background:transparent;color:{c['text']};")
        row.addWidget(lb, 1)
        if self.readonly:
            self.state_lbl = CaptionLabel("只读", self)
            self.state_lbl.setStyleSheet(f"background:transparent;color:{c['sub']};")
            row.addWidget(self.state_lbl)
            lay.addLayout(row)
            self.stat = CaptionLabel("该设备仅支持状态查看，不提供控制", self)
            self.stat.setStyleSheet(f"background:transparent;color:{c['sub']};")
            lay.addWidget(self.stat)
            return
        self.power = SafeSwitch(self)
        for _set in ("setOnText", "setOffText", "setText"):
            try:
                getattr(self.power, _set)("")
            except Exception:
                pass
        self.power.checkedChanged.connect(self._on_power)
        row.addWidget(self.power)
        lay.addLayout(row)
        self.stat = CaptionLabel("功率 —", self)
        self.stat.setStyleSheet(f"background:transparent;color:{c['sub']};")
        lay.addWidget(self.stat)
        self._build_fan(c, lay)
        self._build_gangs(c, lay)

    def _build_fan(self, c, lay):
        self.fan = None
        self.fan_lbl = None
        self._fan_key = None
        self._fan_levels = []
        try:
            caps = getattr(self.card, "caps", None)
            key = getattr(caps, "fan", None)
            props = self.ctrl.dev(self.card.did).prop_list or {}
            if not key or key not in props:
                key = next((k for k in ("fan-level", "fan", "fan-speed", "fan_speed")
                            if k in props), None)
            if not key:
                return
            prop = props.get(key)
            vals = []
            for item in (getattr(prop, "value_list", None) or []):
                if not isinstance(item, dict) or item.get("value") is None:
                    continue
                try:
                    v = int(item["value"])
                except (TypeError, ValueError, OverflowError):
                    continue
                lab = str(item.get("desc_zh_cn") or item.get("description") or "").strip()
                low = lab.lower()
                if not lab or low == "null":
                    lab = "自动" if v == 0 else "%d 档" % v
                elif low == "auto":
                    lab = "自动"
                elif low in ("low", "medium", "high"):
                    lab = {"low": "低档", "medium": "中档", "high": "高档"}[low]
                vals.append((v, lab))
            if not vals:
                rng = getattr(prop, "range", None)
                if isinstance(rng, (list, tuple)) and len(rng) >= 2:
                    try:
                        lo, hi = int(rng[0]), int(rng[1])
                        step = max(1, int(rng[2])) if len(rng) > 2 else 1
                        if not (-10000 <= lo < hi <= 10000):
                            raise ValueError
                        vals = [(v, "自动" if v == 0 else "%d 档" % v)
                                for v in range(lo, hi + 1, step)]
                    except (TypeError, ValueError, OverflowError):
                        vals = []
            if not vals:
                return
            uniq = {}
            for v, lab in vals:
                uniq[int(v)] = lab
            self._fan_key = key
            self._fan_levels = sorted(uniq.items())
            frow = QHBoxLayout()
            flb = CaptionLabel("风速", self)
            flb.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
            frow.addWidget(flb, 1)
            self.fan_lbl = CaptionLabel("—", self)
            self.fan_lbl.setStyleSheet(f"background:transparent;color:{c['text']};font-size:12px;")
            frow.addWidget(self.fan_lbl)
            lay.addLayout(frow)
            self.fan = QSlider(Qt.Orientation.Horizontal, self)
            self.fan.setRange(0, len(self._fan_levels) - 1)
            self.fan.setSingleStep(1); self.fan.setPageStep(1)
            self.fan.setTickPosition(QSlider.TickPosition.TicksBelow)
            self.fan.setTickInterval(1)
            self.fan.setValue(0)
            self.fan.setStyleSheet(f"""
QSlider::groove:horizontal {{height:6px;background:{c['track']};border-radius:3px;}}
QSlider::sub-page:horizontal {{background:{c['chip_on']};border-radius:3px;}}
QSlider::handle:horizontal {{width:18px;height:18px;margin:-6px 0;background:{c['chip_on']};border-radius:9px;}}
""")
            self.fan.sliderPressed.connect(lambda: self._drag(+1))
            self.fan.sliderReleased.connect(lambda: self._drag(-1))
            self.fan.sliderReleased.connect(self._commit_fan)
            self.fan.valueChanged.connect(self._on_fan)
            lay.addWidget(self.fan)
        except Exception:
            log.debug("构建风扇档位失败", exc_info=True)

    def _fan_value(self):
        try:
            if self.fan is None or not self._fan_levels or not self._fan_key:
                return None, ""
            idx = max(0, min(len(self._fan_levels) - 1, int(self.fan.value())))
            return int(self._fan_levels[idx][0]), self._fan_levels[idx][1]
        except Exception:
            return None, ""

    def _on_fan(self, _idx):
        try:
            v, lab = self._fan_value()
            if self.fan_lbl is not None:
                self.fan_lbl.setText(lab)
            if v is None or getattr(self, "_dragging", 0):
                return
            self.push(self._fan_key, v)
        except Exception:
            log.debug("风扇档位下发失败", exc_info=True)

    def _commit_fan(self):
        try:
            v, _lab = self._fan_value()
            if v is None or not self._fan_key:
                return
            self.push(self._fan_key, v)
        except Exception:
            log.debug("风扇档位提交失败", exc_info=True)

    def _build_gangs(self, c, lay):
        """多键开关：抽屉里竖向列全部按键（卡片上只保留总开关）"""
        self._gang_sw = {}
        # 只认真实开关（caps 已经过滤掉按键/倒计时/共享 spec 的幽灵键）
        try:
            caps = getattr(self.card, "caps", None)
            gangs = list(getattr(caps, "power_keys", []) or [])
        except Exception:
            gangs = []
        if len(gangs) <= 1:
            return
        import device_spec as S
        tip = CaptionLabel("该设备有 %d 个按键，可分别控制" % len(gangs), self)
        tip.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        lay.addWidget(tip)
        for i, key in enumerate(gangs, 1):
            row = QHBoxLayout()
            row.setSpacing(8)
            lb = BodyLabel(S.gang_label(self.card.name, i), self)
            lb.setStyleSheet(f"background:transparent;color:{c['text']};font-size:12px;")
            row.addWidget(lb, 1)
            sw = SafeSwitch(self)
            for _set in ("setOnText", "setOffText", "setText"):
                try:
                    getattr(sw, _set)("")
                except Exception:
                    pass
            sw.setFixedHeight(24)
            sw.checkedChanged.connect(lambda on, k=key: self._gang_toggle(k, _to_bool(on)))
            self._gang_sw[key] = sw
            row.addWidget(sw)
            lay.addLayout(row)

    def _gang_toggle(self, key, on):
        if not self._confirm_power(on):
            sw = (getattr(self, "_gang_sw", None) or {}).get(key)
            if sw is not None:
                sw.blockSignals(True)
                sw.setChecked(not _to_bool(on))
                sw.blockSignals(False)
            return
        import time as _t
        last = getattr(self, "_gang_ts", None)
        if last is None:
            last = self._gang_ts = {}
        now = _t.time()
        if now - last.get(key, 0.0) < 1.2:
            self.toast("操作太快，请稍后再试")
            return                       # 防连点：设备响应慢，别把指令刷爆
        last[key] = now
        try:
            if key == self.ctrl.on_key(self.card.did):
                self.card.set_on(_to_bool(on), force=True)
            self.push(key, _to_bool(on))
        except Exception as e:
            log.warning("多路开关失败 %s: %s", key, e)
            self.toast("设置失败：%s" % str(e)[:80])

    def apply_state(self, st):
        if not st or self.readonly:
            return
        on = st.get("on")
        if on is not None:
            self.power.blockSignals(True)
            self.power.setChecked(_to_bool(on))
            self.power.blockSignals(False)
            self._enable(_to_bool(on))
            if self.fan is not None:
                self.fan.setEnabled(_to_bool(on))
        gangs = st.get("gangs") or {}
        if gangs and getattr(self, "_gang_sw", None):
            for k, v in gangs.items():
                sw = self._gang_sw.get(k)
                if sw is not None and v is not None:
                    sw.blockSignals(True)
                    sw.setChecked(_to_bool(v))
                    sw.blockSignals(False)
        if (self.fan is not None and isinstance(st.get("fan"), (int, float))
                and not isinstance(st.get("fan"), bool)):
            idx = next((i for i, (v, _lab) in enumerate(self._fan_levels)
                        if int(v) == int(st["fan"])), None)
            if idx is not None:
                self.fan.blockSignals(True)
                self.fan.setValue(idx)
                self.fan.blockSignals(False)
                if self.fan_lbl is not None:
                    self.fan_lbl.setText(self._fan_levels[idx][1])
        w, e = st.get("watt"), st.get("energy")
        parts = []
        if isinstance(w, (int, float)):
            parts.append(f"功率 {w}W")
        if isinstance(e, (int, float)):
            parts.append(f"电量 {e}kWh")
        if hasattr(self, "stat"):
            self.stat.setText(" · ".join(parts) if parts else "功率 —")

    def _needs_power_confirm(self):
        try:
            import api as A
            want = {str(x) for x in (A.load_cfg().get("confirm_toggle") or [])}
            return str(self.card.did) in want
        except Exception:
            return True

    def _confirm_power(self, on):
        if not self._needs_power_confirm():
            return True
        try:
            from confirm_dialog import ToggleConfirmDialog
            dlg = ToggleConfirmDialog(str(getattr(self.card, "name", "设备")),
                                       _to_bool(on), self.window())
            return dlg.exec() == 1
        except Exception:
            log.debug("空调电源确认框失败，按原设置继续", exc_info=True)
            return False

    def _on_power(self, on):
        if not self._confirm_power(on):
            self.apply_state({"on": not _to_bool(on)})
            self._enable(not _to_bool(on))
            return
        self.apply_state({"on": _to_bool(on)})
        self._enable(_to_bool(on))
        self.push(self._on_key, _to_bool(on))

    def refresh(self):
        if BaseBody.warmup:
            return
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        if self._guard():
            return
        try:
            key = self.ctrl.on_key(self.card.did) or "on"
            gangs = []
            try:
                gangs = [g for g in self.ctrl.all_on_keys(self.card.did) if g != key]
            except Exception:
                gangs = []
            _keys = [key, "electric-power", "power-consumption"] + gangs
            if self._fan_key:
                _keys.append(self._fan_key)
            with self.lock:
                vals = self.ctrl.read_batch(self.card.did, _keys)
            self._emit_ok("__state__", {
                "on": vals.get(key), "watt": vals.get("electric-power"),
                "energy": vals.get("power-consumption"),
                "fan": vals.get(self._fan_key) if self._fan_key else None,
                "gangs": {g: vals.get(g) for g in gangs if g in vals}})
        except Exception:
            log.exception("读状态失败")

    def _on_ok(self, prop, value):
        if prop == "__state__" and isinstance(value, dict):
            self.apply_state(value)
            return
        super()._on_ok(prop, value)


class GroupBody(BaseBody):
    """联动组二级窗口：一个总开关。

    默认控制主设备；主设备离线时自动切到第一个在线联动成员；
    全部离线时开关置灰，只显示“全部离线”，不再摆一排开关。
    """

    def __init__(self, parent, card, ctrl, cache=None, lock=None, on_changed=None,
                 open_main=None):
        super().__init__(parent, card, ctrl, cache, lock, on_changed)
        self._member_on = {}
        self._open_main = open_main
        self._build()
        if not BaseBody.warmup:
            QTimer.singleShot(0, self.refresh)

    def _pick(self):
        """返回 (did,key,name,is_master)；主设备优先，其次第一个在线成员。"""
        try:
            if bool(getattr(self.card, "_online", False)):
                did = str(self.card.did)
                try:
                    _mk = self.ctrl.on_key(did)
                except Exception:
                    _mk = None
                if _mk:
                    return (did, str(_mk),
                            str(getattr(self.card, "name", "主设备")), True)
        except Exception:
            pass
        for m in (getattr(self.card, "members", None) or []):
            try:
                did = str(m.get("did") or "")
                if not did or did == str(self.card.did):
                    continue
                try:
                    import api as _A
                    _mo = _A.is_online(m)
                except Exception:
                    _mo = _A.is_online(m)
                if not _mo:
                    continue
                try:
                    key = self.ctrl.on_key(did)
                except Exception:
                    key = None
                if not key:
                    continue
                try:
                    import device_spec as _S
                    nm = _S.zh_name_of(m)
                except Exception:
                    nm = str(m.get("name") or "联动设备")
                return (did, str(key), nm, False)
            except Exception:
                continue
        return None

    def _sync_one(self, target=None):
        target = target if target is not None else self._pick()
        try:
            if target is None:
                try:
                    import api as _A2
                    _mem_online = any(_A2.is_online(m) for m in
                                      (getattr(self.card, "members", None) or []))
                except Exception:
                    try:
                        import api as _A3
                        _mem_online = any(_A3.is_online(m) for m in
                                          (getattr(self.card, "members", None) or []))
                    except Exception:
                        _mem_online = False
                _any = bool(getattr(self.card, "_online", False)) or _mem_online
                self._one_lb.setText("联动组电源")
                self._one_status.setText("无可控开关 · 无法控制" if _any
                                         else "全部离线 · 无法控制")
                self._one_sw.blockSignals(True)
                self._one_sw.setChecked(False)
                self._one_sw.setEnabled(False)
                self._one_sw.blockSignals(False)
                return
            did, key, nm, is_master = target
            self._one_sw.setEnabled(True)
            self._one_lb.setText("主设备电源" if is_master else ("由「%s」控制" % nm))
            self._one_status.setText("主设备在线" if is_master
                                     else "主设备离线，已切换到在线设备")
            on = False
            if is_master:
                on = bool(getattr(self.card, "_on", False))
            else:
                member = next((m for m in (getattr(self.card, "members", None) or [])
                               if str(m.get("did")) == did), {})
                on = bool(self._member_on.get(str(did),
                                              member.get("on", member.get("__on", False))))
            self._one_sw.blockSignals(True)
            self._one_sw.setChecked(on)
            self._one_sw.blockSignals(False)
        except Exception:
            log.debug("联动组总开关同步失败", exc_info=True)

    def _build(self):
        c = C()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 6, 24, 18)
        lay.setSpacing(10)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._one_lb = BodyLabel("联动组电源", self)
        self._one_lb.setStyleSheet(f"background:transparent;color:{c['text']};font-size:14px;")
        lay.addWidget(self._one_lb)
        row = QHBoxLayout()
        row.setSpacing(10)
        self._one_status = CaptionLabel("检测中…", self)
        self._one_status.setStyleSheet(
            f"background:transparent;color:{c['sub']};font-size:11px;")
        row.addWidget(self._one_status, 1)
        self._one_sw = SafeSwitch(self)
        for _s in ("setOnText", "setOffText", "setText"):
            try:
                getattr(self._one_sw, _s)("")
            except Exception:
                pass
        self._one_sw.setFixedSize(56, 28)
        self._one_sw.checkedChanged.connect(self._on_one)
        row.addWidget(self._one_sw)
        lay.addLayout(row)
        tip = CaptionLabel(
            "联动组只提供整组开关。主设备的亮度、色温、温度等精细控制，"
            "请打开主设备面板；主设备离线时会自动切到在线成员。", self)
        tip.setWordWrap(True)
        tip.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        lay.addWidget(tip)
        try:
            _caps = getattr(self.card, "caps", None)
            if (self._open_main and _caps is not None
                    and (getattr(_caps, "brightness", None)
                         or getattr(_caps, "color_temp", None)
                         or getattr(_caps, "target_temp", None))):
                _label = ("打开主设备控制（亮度 / 色温）"
                          if getattr(_caps, "brightness", None)
                          or getattr(_caps, "color_temp", None)
                          else "打开主设备控制（温度 / 风速）")
                self._open_btn = PushButton(_label, self)
                self._open_btn.setFixedHeight(38)
                self._open_btn.clicked.connect(
                    lambda: self._open_main(str(self.card.did)))
                lay.addWidget(self._open_btn)
        except Exception:
            log.debug("联动组主设备入口创建失败", exc_info=True)
        self._sync_one()

    def _confirm_one(self, did):
        # 先识别网络设备：联动组面板可能绕过 app 的设备墙确认路径
        try:
            import api as A
            _d = self.ctrl.dev(did)
            _dev = {"did": str(did),
                    "model": str(getattr(_d, "model", "") or ""),
                    "name": str(getattr(_d, "name", "") or "")}
            try:
                _net = bool(A.is_protected(_dev) or A.bucket(_dev) == "router")
            except Exception:
                _net = True
            if _net:
                from PySide6.QtWidgets import QMessageBox
                _r = QMessageBox.warning(
                    self.window(), "网络设备二次确认",
                    "这是路由器 / 网关类设备。\n\n确定要切换「%s」吗？"
                    % str(getattr(self.card, "name", "联动组")),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No)
                if _r != QMessageBox.StandardButton.Yes:
                    return False
        except Exception:
            log.warning("联动组网络确认失败，已拒绝执行", exc_info=True)
            return False
        try:
            import api as A
            want = {str(x) for x in (A.load_cfg().get("confirm_toggle") or [])}
            if str(did) not in want and str(self.card.did) not in want:
                return True
            from confirm_dialog import ToggleConfirmDialog
            dlg = ToggleConfirmDialog(str(getattr(self.card, "name", "联动组")),
                                       bool(self._one_sw.isChecked()), self.window())
            return dlg.exec() == 1
        except Exception:
            log.warning("联动组二次确认失败，按需要确认处理", exc_info=True)
            return False

    def _on_one(self, on):
        target = self._pick()
        if target is None:
            self._sync_one(None)
            self.toast("联动组设备全部离线，无法控制")
            return
        did, key, _nm, _is_master = target
        if not self._confirm_one(did):
            self._sync_one(target)
            return
        self._sync_one(target)
        self._set(did, key, _to_bool(on))

    def _set(self, did, key, on):
        _token = (str(did), str(key))
        busy = getattr(self, "_gang_busy", None)
        if busy is None:
            busy = self._gang_busy = set()
        if _token in busy:
            self._sync_one()
            self.toast("正在处理上一条指令，请稍后再试")
            return
        busy.add(_token)
        try:
            self.card.lock(20.0, _to_bool(on))
        except Exception:
            pass
        def work():
            with self.lock:
                self.ctrl.set(did, key, _to_bool(on))
            return _to_bool(on)
        def bad(e):
            busy.discard(_token)
            try:
                self.card.lock(0.0)
            except Exception:
                pass
            self._sync_one()
            log.warning("联动组控制失败 %s/%s: %s", str(did)[-6:], key, e)
            self.toast("设置失败：%s" % str(e)[:80])
        def ok(v):
            busy.discard(_token)
            try:
                if str(did) == str(self.card.did):
                    self.card.set_group(_to_bool(v))
                    self.cache["on" if key == self._on_key else key] = _to_bool(v)
                else:
                    # 备用成员的状态不能写进主设备的缓存，否则主卡会假装已经被切换
                    self._member_on[str(did)] = _to_bool(v)
            except Exception:
                pass
            self._emit_ok("__gang__", v)
            self._sync_one()
        from async_task import run
        try:
            run(work, on_ok=ok, on_err=bad, timeout=8.0)
        except Exception as e:
            busy.discard(_token)
            try:
                self.card.lock(0.0)
            except Exception:
                pass
            self._sync_one()
            log.warning("联动组控制启动失败 %s/%s: %s", str(did)[-6:], key, e)
            self.toast("设置失败：%s" % str(e)[:80])

    def apply_state(self, st):
        self._sync_one()

    def refresh(self):
        return


class DetailBody(BaseBody):
    """只读设备详情：把能读到的数据全部列出来（温湿度/电量/功率/门锁状态…）"""

    def __init__(self, parent, card, ctrl, cache=None, lock=None, on_changed=None):
        super().__init__(parent, card, ctrl, cache, lock, on_changed)
        self._rows = {}
        self._build()
        self.apply_state(cache or {})
        if not BaseBody.warmup:
            QTimer.singleShot(0, self.refresh)

    def _build(self):
        c = C()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 6, 24, 18)
        lay.setSpacing(8)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        _tip = "该设备不支持开关控制，以下是它的实时数据"
        try:
            if getattr(getattr(self.card, "caps", None), "is_network", False):
                _tip = "网络设备：控制请用设备卡开关，下发前会二次确认"
        except Exception:
            pass
        tip = CaptionLabel(_tip, self)
        tip.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        lay.addWidget(tip)
        self._host = QWidget(self)
        self._hl = QVBoxLayout(self._host)
        self._hl.setContentsMargins(0, 0, 0, 0)
        self._hl.setSpacing(8)
        lay.addWidget(self._host)
        # 基础信息（保证任何设备点开都有内容）
        self._base = {}
        for key, label in (("_online", "连接状态"), ("_kind", "设备类型")):
            row = QHBoxLayout()
            lb = CaptionLabel(label, self._host)
            lb.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:12px;")
            val = BodyLabel("—", self._host)
            val.setStyleSheet(f"background:transparent;color:{c['text']};font-size:13px;")
            row.addWidget(lb, 1)
            row.addWidget(val)
            self._hl.addLayout(row)
            self._base[key] = val
        try:
            caps = getattr(self.card, "caps", None)
            self._base["_online"].setText("在线" if bool(getattr(caps, "online", True)) else "离线")
            self._base["_kind"].setText(getattr(caps, "kind", "设备") or "设备")
        except Exception:
            pass
        self._empty = CaptionLabel("暂无更多数据", self)
        self._empty.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:11px;")
        lay.addWidget(self._empty)

    def _ensure_row(self, key, label):
        if key in self._rows:
            return self._rows[key]
        row = QHBoxLayout()
        lb = CaptionLabel(label, self._host)
        lb.setStyleSheet(f"background:transparent;color:{getattr(self,'_c',{}).get('sub','#6B7280')};font-size:12px;")
        val = BodyLabel("—", self._host)
        val.setStyleSheet("background:transparent;font-size:13px;")
        row.addWidget(lb, 1)
        row.addWidget(val)
        self._hl.addLayout(row)
        self._rows[key] = val
        return val

    def apply_state(self, st):
        c = C()
        st = dict(st or {})
        try:
            mapping = (
                ("temp", "温度", lambda v: f"{S.valid_temp(v):.1f}°C"),
                ("hum", "湿度", lambda v: f"{S.valid_hum(v):.0f}%"),
                ("battery", "电量", lambda v: f"{v}%"),
                ("watt", "功率", lambda v: f"{v}W"),
                ("energy", "用电量", lambda v: f"{v}kWh"),
                ("lock_state", "门锁状态", lambda v: "已上锁" if str(v) in ("1","True","true","closed") else "未上锁"),
            )
            import device_spec as S
            shown = 0
            for key, label, fmt in mapping:
                if key not in st or st[key] is None:
                    continue
                try:
                    text = fmt(st[key])
                except Exception:
                    text = "—"
                val = self._ensure_row(key, label)
                val.setText(text)
                shown += 1
            # 门锁：即使读不到也必须显示一行，明确写"状态未知"
            try:
                caps = getattr(self.card, "caps", None)
                if getattr(caps, "is_lock", False) and "lock_state" not in st:
                    val = self._ensure_row("lock_state", "门锁状态")
                    val.setText("状态未知")
                    shown += 1
            except Exception:
                pass
            if hasattr(self, "_empty"):
                self._empty.setVisible(shown == 0)
        except Exception:
            log.debug("详情渲染失败")

    def refresh(self):
        if BaseBody.warmup:
            return
        import threading
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        if self._guard():
            return
        try:
            keys = ["temperature", "humidity", "battery-level",
                    "electric-power", "power-consumption",
                    "lock-state", "door-state"]
            with self.lock:
                vals = self.ctrl.read_batch(self.card.did, keys)
            self._emit_ok("__detail__", {
                "temp": vals.get("temperature"),
                "hum": vals.get("humidity"),
                "battery": vals.get("battery-level"),
                "watt": vals.get("electric-power"),
                "energy": vals.get("power-consumption"),
                "lock_state": vals.get("lock-state", vals.get("door-state")),
            })
        except Exception:
            log.debug("读详情失败")

    def _on_ok(self, prop, value):
        if prop == "__detail__" and isinstance(value, dict):
            self.apply_state(value)
            return
        super()._on_ok(prop, value)


class CurtainBody(BaseBody):
    """窗帘：开 / 停 / 关 + 位置百分比（不再只读）"""

    def __init__(self, parent, card, ctrl, cache=None, lock=None, on_changed=None):
        super().__init__(parent, card, ctrl, cache, lock, on_changed)
        self._pos_key = (getattr(getattr(card, "caps", None), "target_position", None)
                         or "target-position")
        self._pos_lo, self._pos_hi = 0, 100
        try:
            import api as _A
            _pl = ctrl.dev(card.did).prop_list or {}
            _want = self._pos_key
            try:
                _want = ctrl.resolve_prop(card.did, _want)
            except Exception:
                pass
            _p = _pl.get(_want) or _pl.get(self._pos_key)
            _rng = getattr(_p, "range", None)
            if isinstance(_rng, (list, tuple)) and len(_rng) >= 2:
                _lo, _hi = int(_rng[0]), int(_rng[1])
                if 0 <= _lo < _hi <= 100:
                    self._pos_lo, self._pos_hi = _lo, _hi
        except Exception:
            pass
        self._build()
        self.apply_state(self.cache or {})
        if not BaseBody.warmup:
            QTimer.singleShot(0, self.refresh)

    def _build(self):
        c = C()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 6, 24, 18)
        lay.setSpacing(14)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        brow = QHBoxLayout()
        brow.setSpacing(10)
        self.btn_open = PushButton("打开", self)
        self.btn_stop = PushButton("暂停", self)
        self.btn_close = PushButton("关闭", self)
        for b in (self.btn_open, self.btn_stop, self.btn_close):
            b.setFixedHeight(40)
            brow.addWidget(b, 1)
        self.btn_open.clicked.connect(lambda: self._goto(self._pos_hi))
        self.btn_close.clicked.connect(lambda: self._goto(self._pos_lo))
        self.btn_stop.clicked.connect(self._stop)
        lay.addLayout(brow)

        prow = QHBoxLayout()
        lb = CaptionLabel("开合位置", self)
        lb.setStyleSheet(f"background:transparent;color:{c['sub']};font-size:12px;")
        prow.addWidget(lb, 1)
        self.pos_lbl = CaptionLabel("—", self)
        self.pos_lbl.setStyleSheet(f"background:transparent;color:{c['text']};font-size:12px;")
        prow.addWidget(self.pos_lbl)
        lay.addLayout(prow)

        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(self._pos_lo, self._pos_hi)
        self.slider.setValue(self._pos_lo)
        self.slider.setMinimumHeight(28)
        self.slider.setStyleSheet(self._qss(c))
        self.slider.sliderPressed.connect(lambda: self._drag(+1))
        self.slider.sliderReleased.connect(self._commit)
        lay.addWidget(self.slider)

    def _qss(self, c):
        return f"""
QSlider::groove:horizontal {{height:6px;background:{c['track']};border-radius:3px;}}
QSlider::sub-page:horizontal {{background:{c['chip_on']};border-radius:3px;}}
QSlider::handle:horizontal {{width:18px;height:18px;margin:-6px 0;background:{c['chip_on']};border-radius:9px;}}
"""

    def _needs_confirm(self):
        try:
            import api as A
            return str(self.card.did) in {str(x) for x in (
                A.load_cfg().get("confirm_toggle") or [])}
        except Exception:
            return True

    def _confirm_move(self):
        if not self._needs_confirm():
            return True
        try:
            from confirm_dialog import ToggleConfirmDialog
            dlg = ToggleConfirmDialog(str(getattr(self.card, "name", "窗帘")),
                                       self.slider.value() > 0, self.window())
            return dlg.exec() == 1
        except Exception:
            return False

    def _restore_slider(self):
        try:
            old = self.cache.get("position")
            if old is None:
                old = self.cache.get("target-position")
            if isinstance(old, (int, float)):
                self.slider.blockSignals(True)
                self.slider.setValue(int(old))
                self.slider.blockSignals(False)
                self.pos_lbl.setText("%d%%" % int(old))
        except Exception:
            pass

    def _goto(self, pct):
        try:
            pct = max(self._pos_lo, min(self._pos_hi, int(pct)))
            if not self._confirm_move():
                self._restore_slider()
                return
            self.slider.setValue(pct)
            self.pos_lbl.setText("%d%%" % pct)
            self.push(self._pos_key, pct)
        except Exception:
            log.debug("窗帘定位失败")

    def _stop(self):
        try:
            # 多数窗帘用 target-position 停在当前位置；有 motor-control 的走它
            key = "motor-control"
            try:
                props = self.ctrl.dev(self.card.did).prop_list
                try:
                    key = self.ctrl.resolve_prop(self.card.did, key)
                except Exception:
                    pass
                if key not in props:
                    key = None
            except Exception:
                key = None
            if key:
                self.push(key, 2)
            else:
                try:
                    cur = self.ctrl.read(self.card.did, "current-position")
                    if isinstance(cur, (int, float)) and not isinstance(cur, bool):
                        pct = max(self._pos_lo,
                                  min(self._pos_hi, int(cur)))
                        self.push(self._pos_key, pct)
                except Exception:
                    pass
            self.pos_lbl.setText("已暂停")
        except Exception:
            log.debug("窗帘暂停失败")

    def _commit(self):
        try:
            if not self._confirm_move():
                self._restore_slider()
                return
            v = int(self.slider.value())
            self.pos_lbl.setText("%d%%" % v)
            self.push(self._pos_key, v)
        except Exception:
            log.debug("窗帘位置下发失败")

    def apply_state(self, st):
        if not st:
            return
        pos = st.get("position")
        if pos is None:
            pos = st.get("target-position")
        if pos is None:
            pos = st.get("current-position")
        if isinstance(pos, (int, float)) and not isinstance(pos, bool):
            pct = max(self._pos_lo, min(self._pos_hi, int(pos)))
            if not getattr(self, "_dragging", 0):
                self.slider.blockSignals(True)
                self.slider.setValue(pct)
                self.slider.blockSignals(False)
            self.pos_lbl.setText("%d%%" % pct)

    def refresh(self):
        if BaseBody.warmup:
            return
        import threading
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        if self._guard():
            return
        try:
            keys = [self._pos_key, "current-position"]
            with self.lock:
                vals = self.ctrl.read_batch(self.card.did, keys)
            _pv = vals.get(self._pos_key)
            if _pv is None:
                _pv = vals.get("current-position")
            self._emit_ok("__curtain__", {"position": _pv})
        except Exception:
            log.debug("读窗帘失败")

    def _on_ok(self, prop, value):
        if prop == "__curtain__" and isinstance(value, dict):
            self.apply_state(value)
            return
        super()._on_ok(prop, value)
