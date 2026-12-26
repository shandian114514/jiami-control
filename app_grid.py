# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 启动入口（网格版）

串联：登录（keyring）→ 主界面网格 → 后台数据服务（QThreadPool + Signal）→ 托盘 → 退出登录闭环。
底线：高 DPI、全局 excepthook（写 error.log + 弹窗不闪退）、网络绝不在主线程、is_refreshing 防堆积、
      退出登录停表→清 keyring→清内存→销毁主窗→重新弹扫码页。
"""
import logging
import os
import sys
from pathlib import Path

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = sys.stdout
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPropertyAnimation, QTimer, Qt, Signal
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QMenu,
                               QMessageBox, QSystemTrayIcon, QVBoxLayout, QWidget)
from qfluentwidgets import CaptionLabel, PushButton

import api as A
import device_spec as _S
import grid_ui as G
import login as L
from worker import DataService
from layout_store import LayoutStore
from desktop_widget import DesktopWidget, WidgetManager
from scheduler import ScheduleService, ScheduleDialog
import app_lock as _LOCK
from record_log import EventLog
import device_props as _DP
from command_window import CommandWindow

APP_NAME = "嘉米智控"
TOAST_MS = 2200          # 统一提示时长
LOG_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "JiaMiControl"
log = logging.getLogger("app")


def _recent_value_same(a, b):
    """比较最近写入值与云端值；数值不能被 bool() 压成同一个真值。"""
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    try:
        return abs(float(a) - float(b)) < 1e-6
    except Exception:
        return str(a) == str(b)


def enable_high_dpi():
    for name in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
        attr = getattr(Qt.ApplicationAttribute, name, None)
        if attr is not None:
            try:
                QApplication.setAttribute(attr, True)
            except Exception:
                pass


_CRASH_SHOWN = False
_CRASH_FILE = None


def _enable_faulthandler():
    """C 层崩溃（驱动/Qt）也留下日志，而不是进程直接消失"""
    global _CRASH_FILE
    try:
        import faulthandler
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        _CRASH_FILE = open(LOG_DIR / "crash-fatal.log", "a", encoding="utf-8")
        faulthandler.enable(file=_CRASH_FILE, all_threads=True)
    except Exception:
        pass


def install_excepthook():
    """全局异常兜底：写 error.log + 只提示一次，软件不闪退"""
    global _CRASH_SHOWN

    def hook(exc_type, exc, tb):
        global _CRASH_SHOWN
        import traceback
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            with open(LOG_DIR / "error.log", "a", encoding="utf-8") as f:
                f.write(text + "\n")
        except Exception:
            pass
        logging.getLogger("crash").error("未捕获异常\n%s", text)
        if _CRASH_SHOWN:
            return
        _CRASH_SHOWN = True
        try:
            QMessageBox.warning(None, APP_NAME,
                                "程序遇到了一点小问题，但不会影响继续使用。\n\n"
                                "详细信息已经记录到 error.log。\n"
                                "如果反复出现，请把这个文件发给开发者。")
        except Exception:
            pass

    sys.excepthook = hook
    import threading
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)


def setup_logging():
    # 安装目录/用户目录可能被杀软索引短暂锁住；日志不能反过来让程序起不来
    import tempfile
    handler = None
    candidates = []
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        candidates.append(LOG_DIR / "app.log")
        candidates.append(LOG_DIR / ("app-%d.log" % os.getpid()))
    except Exception:
        pass
    try:
        candidates.append(Path(tempfile.gettempdir()) / ("JiaMiControl-%d.log" % os.getpid()))
    except Exception:
        pass
    for path in candidates:
        try:
            handler = logging.FileHandler(path, encoding="utf-8")
            break
        except Exception:
            handler = None
    if handler is not None:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        root = logging.getLogger()
        root.setLevel(logging.INFO)
        root.addHandler(handler)
    else:
        logging.basicConfig(level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log.debug("Fingerprint: Created by Lightning - JiaMi Control")


class CameraPlaceholder(QDialog):
    """没有视频流时的科技感占位：深灰渐变 + 网格 + LIVE 呼吸灯"""

    def __init__(self, parent, name, has_stream=False):
        super().__init__(parent)
        self.setWindowTitle(str(name))
        self.setMinimumSize(760, 470)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.panel = _PlaceholderPanel(self)
        outer.addWidget(self.panel)
        foot = QHBoxLayout()
        foot.setContentsMargins(18, 10, 18, 12)
        msg = ("视频流播放失败，请检查地址是否可用" if has_stream
               else "该摄像头未配置视频流：在配置文件中把 RTSP/HTTP 地址加到 streams[did] 后重试")
        tip = CaptionLabel(msg, self)
        tip.setStyleSheet("color:#8A94A6;")
        foot.addWidget(tip)
        foot.addStretch(1)
        close = PushButton("关闭", self)
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        outer.addLayout(foot)


class _PlaceholderPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(340)
        self._phase = False
        t = QTimer(self)
        t.setInterval(700)
        t.timeout.connect(lambda: (setattr(self, "_phase", not self._phase), self.update()))
        t.start()
        self._timer = t

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#20242B"))
        g.setColorAt(1, QColor("#14171C"))
        p.fillRect(self.rect(), g)
        p.setPen(QPen(QColor(255, 255, 255, 12), 1))
        step = 40
        for x in range(0, self.width(), step):
            p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), step):
            p.drawLine(0, y, self.width(), y)
        p.setPen(QColor("#E5E7EB"))
        f = p.font(); f.setPixelSize(17); f.setBold(True); p.setFont(f)
        p.drawText(self.rect().adjusted(0, -20, 0, -20), Qt.AlignmentFlag.AlignCenter,
                   "监控暂不支持")
        f.setPixelSize(12); f.setBold(False); p.setFont(f)
        p.setPen(QColor(229, 231, 235, 120))
        p.drawText(self.rect().adjusted(0, 26, 0, 26), Qt.AlignmentFlag.AlignCenter,
                   "未配置视频流 · 设备图标与在线状态正常")
        # LIVE 呼吸灯
        alpha = 255 if self._phase else 90
        p.setBrush(QColor(239, 68, 68, alpha)); p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPoint(24, 22), 5, 5)
        p.setPen(QColor(239, 68, 68, 220))
        f.setPixelSize(12); f.setBold(True); p.setFont(f)
        p.drawText(38, 27, "LIVE")
        p.end()


class _HkBus(QObject):
    """keyboard 钩子线程回调 → Signal 回主线程（绝不在钩子线程碰 UI）"""
    hit = Signal(str)


def _ignorable_fullscreen_class(cls):
    """这些全屏窗口是覆盖层/桌面，不是用户正在看的内容。"""
    _cl = str(cls or "").strip().lower()
    if not _cl:
        return False
    return ("overlay" in _cl or "nvidia" in _cl
            or _cl.startswith("cef-osc")
            or _cl in ("progman", "workerw", "shell_traywnd",
                       "shell_secondarytraywnd"))


class App:
    def __init__(self, app: QApplication):
        self.app = app
        # 全局字体：Microsoft YaHei UI（深色背景锐利不发虚）
        try:
            f = app.font()
            f.setFamily("Microsoft YaHei UI")
            app.setFont(f)
        except Exception:
            log.debug("字体设置失败")
        self.api = A.make_api()
        self.ctrl = A.Controller(self.api)
        import device_spec as _spec
        _spec.bind_controller(self.ctrl)      # 解析层拿属性表用（失败不影响渲染）
        try:
            A.load_unprotect()                # 用户手动解除保护的设备
        except Exception:
            log.debug("载入解除保护列表失败")
        self._slider_busy = set()
        self._load_error = ""            # 最近一次加载失败的简短原因（无设备时展示）
        self._refreshing = False
        self.service = DataService(self.api, self.ctrl)
        self.win = None
        self.login = None
        self.tray = None
        self._devs = []
        self._all_devs = []             # 隐藏设备仍保留在这里，供「已隐藏」入口恢复
        self.events = EventLog()
        self._pending = {}
        self._scenes = []
        self._hk_handles = []
        self.layout = LayoutStore()          # 顺序/别名/隐藏 持久化
        self.cache = {}
        self._recent_writes = {}      # did -> (key, value, ts)：刚下发的值 20 秒内不被旧值覆盖                      # did -> 最新状态（弹窗秒开用）
        self._room_filter = None
        self._room_chip = ""
        self._kind_dids = None
        self._kind_filter = None             # set(did) 或 None
        self._online_only = False
        self._type_filter = None
        # 联动组：只认 config.json 里的手动配置，绝不按房间自动联动
        from link_group import LinkBus, normalize_groups
        self._normalize_groups = normalize_groups
        self.link_groups = normalize_groups(A.load_cfg().get("link_groups"))
        self.link_bus = LinkBus()
        self.link_bus.sync.connect(self._apply_link_sync)
        self.link_bus.intent.connect(self._apply_link_intent)
        self._link_state = {}                # frozenset(组) -> (on, ts) 组级权威状态
        self.widget = None                   # 桌面挂件（无边框置顶）
        self._cmd_win = None                 # 口令窗
        self._widget_cfg = A.load_cfg().get("widget_items") or {}
        self._widget_dirty = 0.0
        _cfg0 = A.load_cfg()
        self.sched = ScheduleService(_cfg0.get("schedules") or [],
                                     last=_cfg0.get("sched_last") or {})
        self.sched.fired.connect(self._on_schedule_fire)
        self.sched.online_check = self._is_online
        self.hk_bus = _HkBus()
        self.hk_bus.hit.connect(self._on_hotkey)
        self.timer = QTimer()
        self.timer.setInterval(10000)
        self._game_mode = False
        self._game_pending_restore = None
        self._game_saved = None
        self._dnd_until = 0.0
        self._dnd_timer = QTimer()
        self._dnd_timer.setSingleShot(True)
        self._dnd_timer.timeout.connect(self._dnd_expired)
        self._game_restore_main = False
        self._game_timer = QTimer()
        self._game_timer.setInterval(2500)
        self._game_timer.timeout.connect(self._check_game_mode)
        self.timer.timeout.connect(self.service.refresh)
        self.service.devicesReady.connect(self._on_devices)
        self.service.valuesReady.connect(self._on_values)
        self.service.specsReady.connect(self._on_specs_ready)
        self.service.error.connect(self._on_error)
        self.service.actionDone.connect(self._on_action_done)
        self.service.actionFailed.connect(self._on_action_failed)
        self.service.busyChanged.connect(self._on_busy)

    # ---------- 启动 ----------
    def start(self):
        import time as _t
        self._t_start = _t.time()
        # 登录页也要启动全屏守卫，否则首次登录后整个会话都不生效
        try:
            self._game_timer.start()
            # 首次检测不要等 2.5 秒：否则启动恢复的挂件/浮窗会在游戏上闪一下
            QTimer.singleShot(120, self._check_game_mode)
        except Exception:
            pass
        # 没有已保存凭据时，直接进二维码，不先构造整个设备主窗。
        try:
            if not A.has_saved_auth():
                self.show_login()
                log.info("启动 无凭据 直接二维码 %dms", int((_t.time() - self._t_start) * 1000))
                return
        except Exception:
            log.debug("快速凭据检查失败，按原流程启动", exc_info=True)
        # 先把窗口显示出来（加载圈立刻转），登录校验丢到后台
        self.show_main(prepare=False)
        log.info("启动 窗口显示 %dms", int((_t.time() - self._t_start) * 1000))
        QTimer.singleShot(40, self._restore_auth)

    def _restore_auth(self):
        from async_task import run
        def work():
            return A.load_auth(self.api)
        def ok(avail):
            log.debug("阶段 恢复登录 ok=%r", avail)
            if avail and self.api.available:
                try:
                    log.info("启动 登录恢复完成 %dms", int((__import__("time").time() - self._t_start) * 1000))
                    self.timer.start()
                    self.service.refresh()
                    self._load_smart()
                    self._load_rooms()
                except Exception:
                    log.exception("首次刷新启动失败")
            else:
                self.show_login()
        def err(msg):
            log.debug("恢复登录失败：%s", msg)
            self.show_login()
        run(work, on_ok=ok, on_err=err, timeout=20.0)

    def show_login(self):
        # 换账号/重新登录时不要沿用上一账号的设备能力集合
        self._known_dids = set()
        self._specs_seeded = False
        if self.win is not None:
            self.win.deleteLater()
            self.win = None
        # 幂等：鉴权失败/退登/重试可能连续触发，不能叠出第二个扫码窗
        old = getattr(self, "login", None)
        if old is not None:
            try:
                old.done.disconnect()
            except Exception:
                pass
            try:
                old.close()
                old.deleteLater()
            except Exception:
                pass
            self.login = None
        self.login = L.LoginWindow(self.api)
        self.login.done.connect(self._on_login_ok)
        self.login.show()

    def _on_login_ok(self):
        login = self.login
        if login is None:
            return
        # 重新登录时，只要本机已经完成过引导，就不要再弹一次；
        # 只有真正的新机器/引导被重置时才进入引导。
        try:
            import onboarding as _OB
            self._suppress_onboarding = (
                int(A.load_cfg().get("onboarding_version") or 0) >= _OB.VERSION)
        except Exception:
            self._suppress_onboarding = False
        try:
            self.show_main(fade_in=True)
        except Exception:
            log.exception("登录后显示主窗失败")
            if login is not None:
                try:
                    login.close()
                except Exception:
                    pass
                self.login = None
            return
        # 不依赖 280ms 淡出：主窗已经起来就立即关扫码页，
        # 否则淡出失败/主窗异常时扫码页会一直留在最前面。
        if login is not None:
            try:
                login.hide()
            except Exception:
                pass
            try:
                login.close()
            except Exception:
                pass
            self.login = None

    def _on_window_activated(self):
        try:
            now = __import__("time").time()
            if now - getattr(self, "_last_focus_refresh", 0) < 8:
                return
            self._last_focus_refresh = now
            self.service.refresh()
            self._load_rooms()
            self._load_smart()
        except Exception:
            log.debug("聚焦刷新失败", exc_info=True)

    def _ensure_window_visible(self):
        try:
            if not self.win:
                return
            if self.win.isMinimized():
                self.win.showNormal()
            scr = self.app.screenAt(self.win.frameGeometry().center()) or self.app.primaryScreen()
            if scr is None:
                return
            av = scr.availableGeometry()
            fg = self.win.frameGeometry()
            if (not av.intersects(fg)
                    or fg.center().x() < -5000 or fg.center().y() < -5000
                    or fg.width() > av.width() or fg.height() > av.height()):
                _w = min(1560, max(760, av.width() - 80))
                _h = min(900, max(470, av.height() - 80))
                if _w > av.width():
                    _w = av.width()
                if _h > av.height():
                    _h = av.height()
                self.win.resize(_w, _h)
                self.win.move(av.x() + max(0, (av.width() - _w) // 2),
                              av.y() + max(0, (av.height() - _h) // 2))
            self.win.raise_(); self.win.activateWindow()
        except Exception:
            log.debug("窗口可见性兜底失败", exc_info=True)

    def _open_demo(self):
        try:
            from demo_dialog import DemoDialog
            DemoDialog(self.win).show_centered()
        except Exception:
            log.exception("演示打开失败")

    def _guard_unlocked(self):
        """应用锁启用且未解锁时，先走主窗解锁；取消则拒绝后续 UI 操作。"""
        try:
            lock = A.load_cfg().get("app_lock") or {}
            if bool(lock.get("enabled")) and not getattr(self, "_unlocked", False):
                self._show_window()
                return bool(getattr(self, "_unlocked", False))
        except Exception:
            pass
        return True

    def _apply_sync_config(self, opts=None):
        """把自动同步/间隔立即应用到运行中的定时器，不等重启。"""
        try:
            if (opts is not None and "auto_sync" not in opts
                    and "sync_interval" not in opts):
                return
            if opts is None:
                p = dict(A.load_cfg().get("personalization") or {})
            else:
                # 局部更新（例如只切自动同步）不能把已有间隔重置成默认值
                p = dict(A.load_cfg().get("personalization") or {})
                p.update(opts)
            secs = max(10, min(60, int(p.get("sync_interval") or 10)))
            if getattr(self, "_game_mode", False):
                secs = max(30, secs)
            self.timer.setInterval(secs * 1000)
            if bool(p.get("auto_sync", True)):
                self.timer.start()
            else:
                self.timer.stop()
        except Exception:
            log.debug("应用同步间隔失败", exc_info=True)

    def _open_personalize(self):
        if not self._guard_unlocked():
            return
        try:
            from personalize_dialog import PersonalizeDialog
            from restart_dialog import RestartDialog
            cfg = A.load_cfg()
            before = {**PersonalizeDialog.DEFAULTS,
                      **dict(cfg.get("personalization") or {})}
            before["dashboard_style"] = str(cfg.get("dashboard_style")
                                            or before.get("dashboard_style") or "classic")
            dlg = PersonalizeDialog(before, self.win)
            if dlg.show_centered() != 1:
                return
            after = {**PersonalizeDialog.DEFAULTS,
                     **dict(dlg.options() or {})}
            if after == before:
                return
            cfg["personalization"] = after
            cfg["dashboard_style"] = str(after.get("dashboard_style") or "classic")
            A.save_cfg(cfg)
            self._apply_sync_config(after)
            self._apply_widget_behavior(after)
            try:
                self.win.page_tools.set_personalization(after)
            except Exception:
                pass
            try:
                self._check_game_mode()
                self._update_tools()
                pg = getattr(self.win, "page_dashboard", None) if self.win else None
                if pg is not None:
                    pg.set_style(cfg["dashboard_style"])
            except Exception:
                pass
            _live = {"dashboard_style", "auto_sync", "sync_interval",
                     "edge_snap", "edge_idle_sec", "detail_anim"}
            _need_restart = any(before.get(k) != after.get(k)
                                for k in after if k not in _live)
            if _need_restart and RestartDialog(self.win).show_centered() == 1:
                self._restart_app()
        except Exception:
            log.exception("个性化面板打开失败")

    def _restart_app(self):
        try:
            import sys as _sys
            import subprocess as _sp
            prog = _sys.executable
            # 源码模式下用 pythonw，避免重启后弹出控制台窗口
            if (not getattr(_sys, "frozen", False)
                    and prog.lower().endswith("python.exe")):
                prog = prog[:-10] + "pythonw.exe"
            args = [] if getattr(_sys, "frozen", False) else [os.path.abspath(_sys.argv[0])]
            cmd = 'timeout /t 2 >nul & start "" "%s"' % prog
            for a in args:
                cmd += ' "%s"' % a
            _sp.Popen(cmd, shell=True,
                      creationflags=getattr(_sp, "CREATE_NO_WINDOW", 0))
        except Exception:
            log.exception("重启失败")
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.instance().quit()
        except Exception:
            os._exit(0)

    def _apply_widget_opacity(self, opts):
        try:
            if self.widget is not None:
                v = float((opts or {}).get("widget_opacity") or 100)
                _op = max(0.55, min(1.0, v / 100.0))
                if hasattr(self.widget, "set_base_opacity"):
                    self.widget.set_base_opacity(_op)
                else:
                    self.widget.setWindowOpacity(_op)
                self.widget.set_locked(bool((opts or {}).get("widget_lock", False)))
        except Exception:
            pass

    def _apply_widget_behavior(self, opts):
        try:
            if self.widget is not None:
                _o = dict(opts or {})
                self.widget.set_behavior_opts(
                    bool(_o.get("edge_snap", True)),
                    int(_o.get("edge_idle_sec") or 5),
                    bool(_o.get("detail_anim", True)))
        except Exception:
            pass

    def _save_personalization(self, opts):
        try:
            self._apply_widget_opacity(opts)
            self._apply_widget_behavior(opts)
            self.win.apply_personalization(opts)
            self.win.page_tools.set_personalization(opts)
            self._apply_sync_config(opts)
            self._personal_pending = dict(opts or {})
            if getattr(self, "_personal_timer", None) is None:
                self._personal_timer = QTimer(self.win if self.win is not None else None)
                self._personal_timer.setSingleShot(True)
                self._personal_timer.timeout.connect(self._persist_personalization)
            self._personal_timer.start(180)
        except Exception:
            log.exception("应用个性化失败")

    def _persist_personalization(self):
        try:
            cfg = A.load_cfg()
            cfg["personalization"] = dict(getattr(self, "_personal_pending", {}) or {})
            A.save_cfg(cfg)
        except Exception:
            log.exception("保存个性化失败")

    def _open_sponsor(self):
        try:
            from sponsor_dialog import SponsorDialog
            SponsorDialog(self.win).show_centered()
        except Exception:
            log.exception("赞助面板打开失败")

    def _open_about(self):
        try:
            from about_dialog import AboutDialog
            AboutDialog(self.win).show_centered()
        except Exception:
            log.exception("打开关于与安全失败")

    def _open_diagnose(self):
        try:
            from diagnose_dialog import DiagnoseDialog
            dlg = DiagnoseDialog(self._devs, self.win)
            def _refresh():
                self.service.refresh()
                def _reopen():
                    # 用户可能已经自己关掉诊断，不要强行再弹一个
                    if dlg.isVisible():
                        dlg.accept()
                        self._open_diagnose()
                QTimer.singleShot(1600, _reopen)
            dlg.refreshRequested.connect(_refresh)
            dlg.show_centered()
        except Exception:
            log.exception("离线诊断打开失败")

    def _open_data_folder(self):
        try:
            A.APP_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(A.APP_DIR))
        except Exception:
            log.exception("打开数据目录失败")
            self._toast("打开数据目录失败")

    def _open_log_file(self):
        try:
            p = LOG_DIR / "app.log"
            if not p.exists():
                self._toast("日志文件还没有生成")
                return
            os.startfile(str(p))
        except Exception:
            log.exception("打开日志失败")
            self._toast("打开日志失败")

    def _backup_config(self):
        try:
            from PySide6.QtWidgets import QFileDialog
            import shutil
            stamp = __import__("datetime").datetime.now().strftime("%Y%m%d-%H%M")
            default = str(Path.home() / ("JiaMiControl-config-%s.json" % stamp))
            path, _ = QFileDialog.getSaveFileName(
                self.win, "备份嘉米智控配置", default, "JSON 配置 (*.json)")
            if not path:
                return
            shutil.copy2(A.CFG_PATH, path)
            self._toast("配置已备份到：%s" % Path(path).name)
        except Exception:
            log.exception("备份配置失败")
            self._toast("备份配置失败")

    def _open_records(self):
        try:
            from record_dialog import RecordDialog
            dlg = RecordDialog(self.events, self.win)
            dlg.show_centered()
        except Exception:
            log.exception("记录面板打开失败")

    def _apply_start_page(self):
        try:
            _p = (A.load_cfg().get("personalization") or {})
            key = str(_p.get("start_page") or "dashboard")
            page = {"dashboard": self.win.page_dashboard,
                    "devices": self.win.page_devices,
                    "smart": self.win.page_smart}.get(key)
            if page is not None and page is not self.win.stackedWidget.currentWidget():
                self.win.switchTo(page)
        except Exception:
            log.debug("启动页切换失败", exc_info=True)

    def _maybe_onboarding(self):
        try:
            import onboarding as _OB
            if getattr(self, "_suppress_onboarding", False):
                return
            if not self.win or not self.win.isVisible():
                return
            cfg = A.load_cfg()
            if int(cfg.get("onboarding_version") or 0) >= _OB.VERSION:
                return
            if (cfg.get("app_lock") or {}).get("enabled") and not getattr(self, "_unlocked", False):
                return
            old = getattr(self, "_onboarding", None)
            if old is not None:
                try:
                    if old.isVisible():
                        return
                except Exception:
                    self._onboarding = None
            self._onboarding = _OB.OnboardingOverlay(self.win)
            self._onboarding.show()
        except Exception:
            log.debug("引导展示失败", exc_info=True)

    def show_main(self, prepare=True, fade_in=False):
        self.win = G.MainWindow(on_toggle=self._on_toggle, on_open=self._on_open,
                                on_logout=self.logout, on_theme=self._rebuild_window)
        self.win.on_resize = self._on_window_resize
        self.win.on_hide_to_tray = self._tray_hint
        try:
            _pg = getattr(self.win, "page_dashboard", None)
            if _pg is not None:
                _pg._obs_events_provider = lambda: self.events.all()
                _pg._obs_lock_guard = self._guard_unlocked
        except Exception:
            pass
        try:
            from PySide6.QtGui import QShortcut
            self._sc_quit = QShortcut("Ctrl+Q", self.win, activated=self.quit)
            self._sc_hide = QShortcut("Ctrl+Shift+H", self.win, activated=self._hide_to_tray)
            self._sc_refresh = QShortcut("Ctrl+R", self.win, activated=self._manual_refresh)
            self._sc_refresh2 = QShortcut("F5", self.win, activated=self._manual_refresh)
            self._sc_settings = QShortcut("Ctrl+,", self.win, activated=self._open_personalize)
            self._sc_reset_geom = QShortcut("Ctrl+0", self.win, activated=self._reset_window_geometry)
            self._sc_lock = QShortcut("Ctrl+Shift+L", self.win, activated=self._lock_now)
            self._sc_obs = QShortcut("Ctrl+Shift+O", self.win,
                                     activated=self._open_observation)
            self._nav_sc = []
            for _i, _attr in enumerate(("page_dashboard", "page_devices", "page_rooms",
                                         "page_smart", "page_types", "page_tools"), 1):
                _pg = getattr(self.win, _attr, None)
                if _pg is not None:
                    self._nav_sc.append(QShortcut(
                        "Alt+%d" % _i, self.win,
                        activated=lambda p=_pg: self.win.switchTo(p)))
            self._global_shortcuts = [self._sc_quit, self._sc_hide, self._sc_refresh,
                                      self._sc_refresh2, self._sc_settings,
                                      self._sc_reset_geom, self._sc_lock,
                                      self._sc_obs] + list(self._nav_sc)
            self._apply_shortcuts_enabled()
        except Exception:
            log.debug("全局快捷键注册失败", exc_info=True)
        self._restore_window_geometry()
        self.win.on_move = self._schedule_geometry_save
        try:
            self.win.windowActivated.connect(self._on_window_activated)
        except Exception:
            pass
        # 新卡片信号：开关 / 滑块占用 / 滑块提交
        try:
            self.win.toggleRequested.connect(self._on_card_toggle)
            try:
                self.win.feedback.connect(self._toast)
            except Exception:
                pass
            self.win.typeSelected.connect(self._on_type_selected)
            if getattr(self.win, "page_dashboard", None) is not None:
                self.win.page_dashboard.deviceToggled.connect(self._on_dashboard_toggle)
                self.win.page_dashboard.deviceOpen.connect(self._open_by_did)
                self.win.page_dashboard.powerClicked.connect(self._open_power_detail)
                self.win.page_dashboard.openPage.connect(self._on_dash_open)
            if getattr(self.win, "page_build", None) is not None:
                self.win.page_build.createClicked.connect(self._on_build_create)
                self.win.page_build.sceneSaved.connect(self._on_local_scene_saved)
            self.win.page_devices.hiddenRequested.connect(self._show_hidden_devices)
            self.win.page_devices.bucketFilterChanged.connect(self._on_bucket_filter)
            self.win.page_types.toggleRequested.connect(self._on_type_toggle)
            self.win.page_types.openRequested.connect(self._open_by_did)
            import device_catalog as _DC
            self.win.page_types.set_devices_provider(
                lambda: [dict(d, kind=A.bucket(d),
                              category=_DC.category_of(d),
                              bucket=_DC.bucket_of(d),
                              __on=(self.cache.get(str(d.get("did"))) or {}).get("on"))
                         for d in self._devs])
            self.win.sliderBusy.connect(self._on_slider_busy)
            self.win.sliderCommitted.connect(self._on_slider_commit)
        except Exception:
            log.exception("卡片信号连接失败")
        if fade_in:
            try:
                self.win.setWindowOpacity(0.0)
            except Exception:
                pass
        self.win.show()
        # 进程从后台/快捷方式启动时，Windows 可能继承最小化状态；
        # 恢复最大化或普通显示，避免用户点开却看不到窗口。
        try:
            if getattr(self, "_restore_maximized", False):
                self.win.showMaximized()
            else:
                # 不要只信 Qt 的 isMinimized()：从某些快捷方式/后台启动时，
                # Windows 会用 STARTUPINFO 把窗口置为原生最小化，而 Qt 的
                # windowState 此时不一定已同步成 WindowMinimized，旧判断会跳过。
                # 非最大化偏好一律显式 showNormal()，把窗口真正唤出来。
                self.win.showNormal()
        except Exception:
            pass
        QTimer.singleShot(80, self._apply_start_page)
        QTimer.singleShot(160, self._ensure_window_visible)
        if fade_in:
            try:
                _a = QPropertyAnimation(self.win, b"windowOpacity", self.win)
                _a.setDuration(480)
                _a.setStartValue(0.0)
                _a.setEndValue(1.0)
                _a.setEasingCurve(QEasingCurve.Type.OutCubic)
                _a.finished.connect(lambda: self.win.setWindowOpacity(1.0) if self.win else None)
                self.win._login_fade = _a
                _a.start()
            except Exception:
                pass
        try:
            _c0 = A.load_cfg()
            if _c0.get("readonly_mode") and os.environ.get("JIAMI_READONLY") != "1":
                os.environ["JIAMI_READONLY"] = "1"
            if (_c0.get("app_lock") or {}).get("enabled"):
                QTimer.singleShot(280, self._unlock_startup)
        except Exception:
            log.debug("启动锁初始化失败", exc_info=True)
        try:
            cfgw = A.load_cfg().get("widget_items") or {}
            # 挂件是否随软件启动，只认用户自己保存过的 auto_start。
            # 旧版本会在升级后强制改成 True，导致用户明明关掉了、下次启动却又弹出来。
            # 现在旧配置缺少这个键时按“关闭”迁移一次，绝不再把隐藏状态改回显示。
            if (cfgw.get("devices") or cfgw.get("scenes")) \
                    and "auto_start" not in cfgw:
                cfgw["auto_start"] = False
                cfgw["auto_start_migrated"] = True
                _cc = A.load_cfg(); _cc["widget_items"] = cfgw; A.save_cfg(_cc)
            # 默认关闭：只有用户明确勾选“启动软件时自动显示挂件”才自动出现。
            if self._widget_auto_start():
                QTimer.singleShot(1500, self._startup_widget)
        except Exception:
            pass
        try:
            self._bind_tools()
        except Exception:
            pass
        try:
            if os.environ.get("JIAMI_SHOW_WIDGET") == "1":
                QTimer.singleShot(900, self._startup_widget)
        except Exception:
            pass
        try:
            QTimer.singleShot(900, self._restore_desktop_floats)
        except Exception:
            pass
        try:
            self.win.play_start_splash()
        except Exception:
            pass
        try:
            self.win.page_devices.set_loading(True)
        except Exception:
            pass
        if prepare:
            self.service.refresh()
            self._load_smart()
            self._load_rooms()
            self._apply_sync_config()
        QTimer.singleShot(900, self._maybe_onboarding)
        try:
            def _manual_refresh():
                self._manual_refresh = True
                self.service.refresh()
            self.win.page_devices.refresh_btn.clicked.connect(_manual_refresh)
            self.win.page_dashboard.syncRequested.connect(_manual_refresh)
            self.win.page_dashboard.deviceWidgetRequested.connect(self._open_device_widget)
            self.win.page_dashboard.deviceCardRequested.connect(self._open_device_card_picker)
            self.win.page_devices.online_only.toggled.connect(self._toggle_online_only)
            self.win.page_devices.roomChipChanged.connect(self._on_room_chip)
            self.win.page_devices.recordRequested.connect(self._open_records)
            self.win.page_devices.floatsCleared.connect(self._clear_desktop_floats)
            # 滚动 → 关闭悬浮小窗
            for pg in (self.win.page_devices, self.win.page_rooms,
                       self.win.page_smart):
                pg.scrollStarted.connect(self._on_scroll)
            self.win.page_devices.dragDropped.connect(self._on_drag_dropped)
        except Exception:
            log.exception("工具栏信号连接失败")
        try:
            self.win.page_devices.set_empty_placeholder(True, "正在加载设备…")
        except Exception:
            pass
        self._ensure_tray()
        # 场景/房间必须等登录恢复后再拉（否则并发刷新 token 会失败）
        pass
        # 独立「快捷键」页已移除：热键改到场景卡上按需设置
        # self._build_hotkeys_page()
        self._register_hotkeys()

    # ---------- 大面积离线告警 ----------
    def _check_mass_offline(self):
        """检测“原本不少设备在线，突然大面积离线”，提示疑似网关/断电。

        只在启动完成一段时间后判断，且需要第二次确认，避免启动首次加载、
        单次云端抖动造成误报。只提示，不自动操作任何网络设备。
        """
        import time as _t
        try:
            devs = list(getattr(self, "_devs", []) or [])
            total = len(devs)
            online = sum(1 for d in devs if A.is_online(d))
            now = _t.time()
            self._mass_online_now = online
            if total < 5:
                return
            baseline = int(getattr(self, "_mass_baseline_online", 0) or 0)
            # 恢复：清掉本轮告警，重新建立基线
            if online >= max(3, int(total * 0.45)):
                self._mass_baseline_online = max(baseline, online)
                if getattr(self, "_mass_alerted", False):
                    log.info("设备在线恢复：%d/%d", online, total)
                self._mass_alerted = False
                self._mass_candidate = False
                return
            # 首次加载/启动前 10 秒只建立基线，不弹窗
            if now - float(getattr(self, "_t_start", now) or now) < 10:
                if online > baseline:
                    self._mass_baseline_online = online
                return
            # 基线太少：如果启动后持续所有设备离线，也要提示一次
            if baseline < max(5, int(total * 0.5)):
                if online != 0:
                    return
                if now < float(getattr(self, "_mass_cooldown_until", 0) or 0):
                    return
                if getattr(self, "_mass_alerted", False):
                    return
                if not getattr(self, "_mass_candidate", False):
                    self._mass_candidate = True
                    self._mass_candidate_seq = int(getattr(self, "_devices_seq", 0) or 0)
                    log.info("检测到所有设备离线 %d/%d，等待二次确认", online, total)
                    QTimer.singleShot(2500, self._confirm_mass_offline)
                    try:
                        self.service.refresh()
                    except Exception:
                        pass
                return
            drop = baseline - online
            if drop < max(5, int(baseline * 0.7)):
                return
            if now < float(getattr(self, "_mass_cooldown_until", 0) or 0):
                return
            if getattr(self, "_mass_alerted", False):
                return
            if not getattr(self, "_mass_candidate", False):
                self._mass_candidate = True
                self._mass_candidate_seq = int(getattr(self, "_devices_seq", 0) or 0)
                log.info("疑似大面积离线：在线 %d/%d（基线 %d），等待二次确认",
                         online, total, baseline)
                QTimer.singleShot(2500, self._confirm_mass_offline)
                # 用一次新刷新来确认，而不是拿同一份快照吓用户
                try:
                    self.service.refresh()
                except Exception:
                    pass
        except Exception:
            log.debug("大面积离线检测失败", exc_info=True)

    def _confirm_mass_offline(self):
        try:
            import time as _t
            if not getattr(self, "_mass_candidate", False):
                return
            total = len(getattr(self, "_devs", []) or [])
            online = int(getattr(self, "_mass_online_now", total) or 0)
            baseline = int(getattr(self, "_mass_baseline_online", 0) or 0)
            # 必须拿到一次新的设备快照，不能拿同一份快照吓用户
            if int(getattr(self, "_devices_seq", 0) or 0) <= int(
                    getattr(self, "_mass_candidate_seq", 0) or 0):
                self._mass_candidate = False
                return
            # 二次确认时仍处于大面积离线
            if total < 5 or (baseline < 5 and not (baseline == 0 and online == 0)):
                self._mass_candidate = False
                return
            if baseline > 0 and online > max(1, int(baseline * 0.3)):
                self._mass_candidate = False
                return
            self._mass_candidate = False
            self._mass_alerted = True
            self._mass_cooldown_until = _t.time() + 600
            log.warning("确认大面积离线：在线 %d/%d（基线 %d）", online, total, baseline)
            self._show_mass_offline_alert(online, total, baseline)
        except Exception:
            log.debug("大面积离线确认失败", exc_info=True)

    def _show_mass_offline_alert(self, online, total, baseline):
        # 已在弹窗中不重复叠加
        if getattr(self, "_mass_alert_open", False):
            return
        self._mass_alert_open = True
        try:
            if self.win is not None and not self.win.isVisible():
                self._show_window()
            from PySide6.QtWidgets import QMessageBox
            box = QMessageBox(self.win)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("设备大面积离线")
            if baseline <= 0:
                box.setText("检测到所有设备都离线（共 %d 台）。" % total)
                _prev = "当前 0 台在线。\n\n"
            else:
                box.setText("检测到 %d 台设备同时离线（共 %d 台）。" % (total - online, total))
                _prev = "此前有 %d 台在线，现在只有 %d 台在线。\n\n" % (baseline, online)
            box.setInformativeText(
                _prev +
                "可能是路由器 / 网关掉线、宽带故障，或设备集中供电断电。\n\n"
                "请先检查路由器电源、网线和光猫指示灯。\n"
                "本软件不会自动重启路由器或修改网关。")
            retry = box.addButton("重新刷新", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("知道了", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is retry:
                try:
                    self.service.refresh()
                    self._toast("正在重新刷新设备状态…")
                except Exception:
                    log.debug("大面积离线后刷新失败", exc_info=True)
        except Exception:
            log.debug("大面积离线弹窗失败", exc_info=True)
        finally:
            self._mass_alert_open = False

    # ---------- 数据回调（全部在主线程） ----------
    def _on_devices(self, devs):
        # 公开版第一道防线：脏数据/缺 did/非 dict 直接丢弃，不让单个设备拖垮整页
        devs = [d for d in (devs or []) if isinstance(d, dict) and d.get("did")]
        for d in devs:
            if not isinstance(d.get("model"), str):
                d["model"] = str(d.get("model") or "")
            if not isinstance(d.get("name"), str) or not d.get("name"):
                d["name"] = "未命名设备"
        if not devs:
            try:
                self.win.page_devices.set_loading(False)
            except Exception:
                pass
        # 每次刷新都重新套房间映射，避免 raw 设备没有 room 字段
        try:
            for d in devs:
                _r = (getattr(self, "_room_map", {}) or {}).get(str(d.get("did"))) \
                     or str(d.get("room") or d.get("_room") or "")
                if _r:
                    d["room"] = _r
                    d["_room"] = _r
        except Exception:
            pass
        try:
            devs = A.sort_devices(devs)          # 基础排序：可控 → 摄像头 → 状态 → 离线
        except Exception:
            log.exception("排序失败，沿用原始顺序")
        try:
            # LayoutStore.apply 会剔除隐藏设备，先留一份完整列表给恢复入口
            self._all_devs = [dict(d) for d in devs]
        except Exception:
            self._all_devs = list(devs or [])
        # 叠加用户布局：隐藏 / 置顶 / 拖拽顺序 / 中文别名
        try:
            devs = self.layout.apply(devs)
        except Exception:
            log.exception("应用布局失败")
        try:
            import device_catalog as _C
            _buckets = [_C.bucket_of(d) for d in devs]
            self.win.page_devices.set_bucket_options(_buckets)
        except Exception:
            log.debug("类型胶囊更新失败", exc_info=True)
        # 统一中文显示名：后面所有页面（总览/挂件/口令/构建器）都读 name
        try:
            import device_spec as _S
            for d in devs:
                d["_raw_name"] = d.get("name")
                d["name"] = _S.zh_name_of(d)
        except Exception:
            log.debug("中文名归一失败", exc_info=True)
        # 别名覆盖显示名
        for d in devs:
            if d.get("_alias"):
                d["name"] = d["_alias"]
        # 同一 did 只保留一张卡（多键开关合并展示），优先保留在线的那条
        seen = {}
        for d in devs:
            did = str(d.get("did"))
            old = seen.get(did)
            if old is None or (not A.is_online(old) and A.is_online(d)):
                seen[did] = d
        devs = list(seen.values())
        _dids = {str(d.get("did")) for d in devs}
        _prev = set(getattr(self, "_known_dids", set()) or set())
        _new = _dids - _prev
        self._known_dids = _dids
        if _prev and _new:
            # 新设备热插拔后要重新注入真实属性表，否则未知型号会一直只读
            self._specs_seeded = False
            log.info("发现新设备 %d 台，准备重建能力", len(_new))
        self._devs = devs
        try:
            self.ctrl.seed_devices(devs)
        except Exception:
            pass
        self._devices_seq = int(getattr(self, "_devices_seq", 0) or 0) + 1
        try:
            QTimer.singleShot(0, self._check_mass_offline)
        except Exception:
            pass
        self._sync_room_choices()
        QTimer.singleShot(0, self._ensure_room_cards)
        QTimer.singleShot(0, self._update_room_counts)
        log.debug("设备到达 %d 台", len(devs))
        # 每次刷新都重读一次联动组：用户手动改 config.json 也能立刻生效
        try:
            self._reload_link_groups()
        except Exception:
            log.debug("重载联动组失败")
        log.debug("进入渲染分支")
        if self.win:
            try:
                self._apply_view()
                try:
                    self.win.page_devices.set_room_mode(
                        bool(self._room_chip or self._room_filter))
                except Exception:
                    pass
            except Exception:
                log.exception("渲染卡片失败")
            try:
                self._hide_loading()
            except Exception:
                log.exception("撤加载遮罩失败")
            self._update_build_stats()
            self._update_dashboard()
            # 不在启动后自动预热抽屉：构建 AcBody/LightBody/SimpleBody
            # 会阻塞主线程约 1~3 秒，是切页白屏的主要来源。
            self._warmup_scheduled = True
            # 给每张卡装拖拽 + 右键菜单
            try:
                from card_interact import enable_card_interactions
                for c in self.win.page_devices.cards():
                    enable_card_interactions(
                        c, self.win.page_devices,
                        on_rename=self._rename_device,
                        on_pin=self._pin_device,
                        on_hide=self._hide_device,
                        is_pinned=self.layout.is_pinned,
                        on_link=self._edit_link_group,
                        on_bind=self._bind_target,
                        bind_label=self._bind_label,
                        on_unprotect=self._unprotect_device)
            except Exception:
                log.exception("卡片交互装载失败")
            self.win.page_devices.set_empty_placeholder(not devs)
            try:
                _dids = {str(d.get("did")) for d in self._devs}
                _old = getattr(self, "_last_dids", None)
                if _old is not None:
                    _add = len(_dids - _old); _rm = len(_old - _dids)
                    if _add:
                        self.events.add("sync", "云端新增 %d 台设备" % _add, "已同步")
                        self._toast("云端新增 %d 台设备，已同步" % _add, ok=True)
                    if _rm:
                        self.events.add("sync", "云端移除 %d 台设备" % _rm, "已同步")
                        self._toast("云端移除 %d 台设备，已同步" % _rm)
                self._last_dids = _dids
            except Exception:
                pass

    # ---------- 视图（房间筛选 + 只看在线，统一在这里算） ----------
    def _retry_refresh(self):
        try:
            if not self._devs and self.win:
                self.service.refresh()
        except Exception:
            log.debug("自动重试失败")

    def _hide_loading(self):
        try:
            if self.win:
                self.win.page_devices.set_loading(False)
        except Exception:
            pass

    def _card_stats(self, devs):
        """按"卡片"统计：联动组算一张，绑定的开关并到目标设备"""
        gmap = {}
        for g in (self.link_groups or []):
            key = frozenset(str(x) for x in g)
            for x in key:
                gmap[x] = key
        try:
            bind = A.load_cfg().get("bindings") or {}
        except Exception:
            bind = {}
        seen, online = {}, {}
        for d in devs:
            did = str(d.get("did"))
            tgt = str(bind.get(did) or did)
            key = gmap.get(tgt) or gmap.get(did) or tgt
            seen[key] = True
            if A.is_online(d):
                online[key] = True
        return len(seen), sum(1 for k in seen if online.get(k))

    def _group_expand(self):
        """did -> 同组的所有 did（包含自己），用于房间筛选不丢联动卡"""
        out = {}
        for g in (self.link_groups or []):
            gs = {str(x) for x in g}
            for x in gs:
                out.setdefault(x, set()).update(gs)
        return out

    def _view_devs(self):
        try:
            _key = (
                tuple(repr(d) for d in (self._devs or [])),
                self._bucket_filter,
                tuple(sorted(self._kind_dids)) if self._kind_dids else None,
                tuple(self._room_filter) if self._room_filter else None,
                self._room_chip, bool(self._online_only),
                tuple(tuple(str(x) for x in g) for g in (self.link_groups or [])),
                tuple(sorted((str(k), str(v))
                             for k, v in (getattr(self, "_room_map", None)
                                          or {}).items())),
            )
            if getattr(self, "_view_cache_key", None) == _key:
                return list(self._view_cache or [])
        except Exception:
            _key = None
        devs = self._devs
        bucket = getattr(self, "_bucket_filter", None)
        if bucket:
            import device_catalog as _DC
            devs = [d for d in devs
                    if _DC.bucket_of(d) == bucket]
        if getattr(self, "_kind_dids", None):
            devs = [d for d in devs if str(d.get("did")) in self._kind_dids]
        _gexp = self._group_expand()
        if self._room_filter:
            _rf = set(str(x) for x in self._room_filter)
            devs = [d for d in devs
                    if _gexp.get(str(d.get("did")), {str(d.get("did"))}) & _rf]
        if getattr(self, "_room_chip", ""):
            _rc = self._room_chip
            def _in_room(d):
                did = str(d.get("did"))
                for m in _gexp.get(did, {did}):
                    dm = next((x for x in self._devs if str(x.get("did")) == m), None)
                    if dm is None:
                        continue
                    r = str(dm.get("room") or dm.get("_room") or "")
                    if r == _rc:
                        return True
                return False
            devs = [d for d in devs if _in_room(d)]
        if self._online_only:
            devs = [d for d in devs if A.is_online(d)]
        # 可操作设备（开关/滑块）永远排前面（稳定排序，不破坏组内拖拽顺序）
        try:
            import device_spec as _S
            devs = _S.sort_devices(devs)
        except Exception:
            pass
        _rmap = getattr(self, "_room_map", None) or {}
        for d in devs:
            _r = (_rmap.get(str(d.get("did")), "")
                  or str(d.get("room") or d.get("_room") or ""))
            d["room"] = _r
            d["_room"] = _r
        try:
            self._view_cache_key = _key
            self._view_cache = list(devs)
        except Exception:
            pass
        return devs

    def _refresh_hint(self, view):
        # 顶部统计按“设备”口径：39 台就是 39 台，不再按合并后的卡片数显示
        total = len(view)
        online = sum(1 for d in view if A.is_online(d))
        page = self.win.page_devices
        try:
            page.stats.set_counts(total, online)
        except Exception:
            pass
        if not total and (getattr(self, "_room_chip", "") or self._room_filter
                          or getattr(self, "_kind_filter", None)
                          or getattr(self, "_bucket_filter", None)):
            try:
                page.set_empty_placeholder(
                    True, "这个筛选下还没有设备\n点「看全部」或换个房间试试")
            except Exception:
                pass
            try:
                page.all_btn.setVisible(True)
            except Exception:
                pass
            page.hint.setText("")
            return
        try:
            page.set_empty_placeholder(False)
        except Exception:
            pass
        if not total and not self._devs:
            try:
                page.set_empty_placeholder(
                    True, "还没有设备\n请在米家 App 里添加设备后刷新")
            except Exception:
                pass
            page.hint.setText("")
            return
        if not total and getattr(self, "_load_error", ""):
            page.hint.setText("加载失败")
            return
        if getattr(self, "_kind_filter", None):
            page.hint.setText("类型：%s · %d 台 · 点「看全部」返回" % (
                self._kind_filter, len(view)))
            try:
                page.all_btn.setVisible(True)
            except Exception:
                pass
            return
        if getattr(self, "_room_chip", ""):
            page.hint.setText("" if view else "这个房间还没有设备 · 点「看全部」返回")
            try:
                page.all_btn.setVisible(True)
            except Exception:
                pass
            return
        if self._room_filter is not None:
            page.hint.setText("" if view else "这个房间还没有设备 · 点「看全部」返回")
            try:
                page.all_btn.setVisible(True)
            except Exception:
                pass
        elif self._room_filter is None and not self._online_only:
            if page.hint.text():
                page.hint.setText("")
            try:
                page.all_btn.setVisible(False)
            except Exception:
                pass
        elif self._online_only and self._room_filter is None:
            # 状态由按钮文字表达，旁边不再重复"只看在线"
            page.hint.setText("")
            try:
                page.all_btn.setVisible(False)
            except Exception:
                pass
        else:
            page.hint.setText(f"筛选：{len(view)} 台")

    def _ensure_room_cards(self):
        """设备里出现新房间但房间表没刷新时，补一张房间卡"""
        try:
            if not self.win or not getattr(self, "_room_cards", None):
                return
            names = {str(n) for n, _d, _c in self._room_cards if n}
            missing = []
            for d in self._devs:
                r = str(d.get("room") or d.get("_room") or "").strip()
                if r and r not in names and r not in missing:
                    missing.append(r)
            missing.sort()
            import grid_ui as _G
            for r in missing:
                card = _G.RoomCard(r, 0, on_click=lambda _x=None, n=r:
                                   self._filter_room_name(n))
                self.win.page_rooms.flow.addWidget(card)
                self._room_cards.append((r, [], card))
            # 动态房间已经不存在（也没设备）→ 把卡片撤掉
            _home = set(getattr(self, "_home_rooms", set()))
            _now = set()
            for d in self._devs:
                rr = str(d.get("room") or d.get("_room") or "").strip()
                if rr:
                    _now.add(rr)
            for ent in list(self._room_cards):
                nm, _dids, card = ent
                if not nm or nm in _home or nm in _now:
                    continue
                try:
                    self.win.page_rooms.flow.removeWidget(card)
                except Exception:
                    try:
                        card.setParent(None)
                    except Exception:
                        pass
                try:
                    card.deleteLater()
                except Exception:
                    pass
                self._room_cards.remove(ent)
        except Exception:
            log.debug("补充房间卡失败", exc_info=True)

    def _update_rooms_hint(self):
        try:
            if not self.win or not getattr(self, "_room_cards", None):
                return
            names = [str(n) for n, _d, _c in self._room_cards if n]
            if not names:
                return
            self.win.page_rooms.hint.setText(
                f"{len(names)} 个房间 · {len(self._devs)} 台设备")
        except Exception:
            pass

    def _update_room_counts(self):
        try:
            self._update_rooms_hint()
            if not getattr(self, "_room_cards", None):
                return
            onmap = {str(d.get("did")): A.is_online(d) for d in self._devs}
            for name, dids, card in self._room_cards:
                if dids is None:
                    _cnt = (len(self._devs),
                            sum(1 for v in onmap.values() if v))
                    if getattr(card, "_last_room_counts", None) == _cnt:
                        continue
                    card._last_room_counts = _cnt
                    card.set_counts(*_cnt)
                    continue
                # 房间成员可能变化：按当前设备的 room 重新算，不信旧 did 列表
                cur = [str(d.get("did")) for d in self._devs
                       if str(d.get("room") or d.get("_room") or "") == str(name)]
                use = cur or list(dids or [])
                _cnt = (len(use),
                        sum(1 for x in use if onmap.get(str(x))))
                if getattr(card, "_last_room_counts", None) == _cnt:
                    continue
                card._last_room_counts = _cnt
                card.set_counts(*_cnt)
        except Exception:
            log.debug("房间卡计数刷新失败", exc_info=True)

    def _sync_room_choices(self):
        try:
            names = []
            for v in (getattr(self, "_room_order", []) or []):
                v = str(v or "").strip()
                if v and v not in names:
                    names.append(v)
            for v in (getattr(self, "_room_map", {}) or {}).values():
                v = str(v or "").strip()
                if v and v not in names:
                    names.append(v)
            for d in self._devs:
                v = str(d.get("room") or "").strip()
                if v and v not in names:
                    names.append(v)
            # 当前选中的房间已经不存在 → 自动回到全部房间
            if getattr(self, "_room_chip", "") and self._room_chip not in names:
                self._room_chip = ""
            if self._room_filter:
                _alive = {str(d.get("did")) for d in self._devs}
                if not (set(self._room_filter) & _alive):
                    self._room_filter = None
                    self._room_name = ""
            if self.win and names:
                self.win.page_devices.set_rooms(names)
                try:
                    self.win.page_devices.set_room_chip(self._room_chip)
                except Exception:
                    pass
        except Exception:
            log.debug("同步房间下拉失败", exc_info=True)

    def _on_room_chip(self, key):
        self._room_chip = str(key or "")
        self._room_filter = None
        self._room_name = ""
        try:
            self._close_drawer()
        except Exception:
            pass
        try:
            self.win.page_devices.set_room_chip(self._room_chip)
            if not self._room_chip:
                self.win.page_devices.set_empty_placeholder(False)
        except Exception:
            pass
        self._apply_view()

    def _on_bucket_filter(self, key, apply=True):
        try:
            self._close_drawer()
        except Exception:
            pass
        self._bucket_filter = key or None
        self._kind_dids = None
        self._kind_filter = None
        self._kind_dids = None
        self._type_filter = None
        self._room_filter = None
        self._room_name = ""
        if self.win:
            self.win.page_devices.set_bucket_chip(key)
            self.win.page_devices.set_room_label("")
            self.win.switchTo(self.win.page_devices)
        if apply:
            self._apply_view()

    def _on_type_selected(self, kind):
        try:
            self._close_drawer()
        except Exception:
            pass
        """选分类 → 回设备页只显示这一类（卡片带开关，布局和动画都统一）"""
        try:
            import device_catalog as _DC
            self._kind_filter = str(kind)
            dids = {str(d.get("did")) for d in self._devs
                    if (_DC.category_of(d) or _DC.bucket_label(_DC.bucket_of(d))) == kind}
            self._kind_dids = dids
            self._room_filter = None
            self.win.switchTo(self.win.page_devices)
            self._apply_view()
            try:
                self.win.page_devices.set_type_filter("%s · %d 台" % (kind, len(dids)))
            except Exception:
                pass
        except Exception:
            log.exception("按类型筛选失败")

    def _apply_view(self, values=None):
        """任何刷新 / 筛选都只走这里，保证不会被后台刷新冲掉"""
        if not self.win:
            return
        try:
            if getattr(self.win.page_devices, "_dragging", False):
                self._pending_view = True      # 拖动中先记账，松手再刷
                return
        except Exception:
            pass
        view = self._view_devs()
        try:
            bindings = A.load_cfg().get("bindings") or {}
        except Exception:
            bindings = {}
        # 联动组（右键「联动组…」）也要合并成一张大卡
        groups = []
        try:
            by_did = {str(d.get("did")): d for d in self._devs}
            for g in (self.link_groups or []):
                dids = [str(x).split("|")[0] for x in g if str(x).split("|")[0] in by_did]
                if len(dids) < 2:
                    continue
                # 主设备优先选灯/空调，否则第一个
                main = None
                for did in dids:
                    if A.bucket(by_did[did]) in ("light", "ac"):
                        main = did
                        break
                main = main or dids[0]
                groups.append((main, [d for d in dids if d != main]))
        except Exception:
            log.exception("构建联动组合并失败")
        self._last_groups = groups
        # 只有"一张卡都没有"（首次加载）才盖遮罩；
        # 合并组会让卡片数永远小于设备数，用数量对比会导致每 5 秒闪一次白屏
        try:
            need = len(self.win.page_devices.cards()) == 0
        except Exception:
            need = False
        if need:
            self.win.page_devices.set_loading(True)
        log.debug("apply_view 调用 apply_devices")
        self.win.apply_devices(view, values, bindings, groups)
        try:
            self.win.page_devices.set_room_mode(
                bool(getattr(self, "_room_chip", "") or self._room_filter))
        except Exception:
            pass
        try:
            _hidden = set(str(x) for x in (self.layout.data.get("hidden") or []))
            _known = {str(d.get("did")) for d in (getattr(self, "_all_devs", []) or [])}
            self.win.page_devices.set_hidden_count(len(_hidden & _known))
        except Exception:
            pass
        try:
            _t, _onl = self._card_stats(view)
            self.win.page_devices.stats.set_counts(_t, _onl)
            if getattr(self, "_kind_filter", None):
                self.win.page_devices.set_type_filter(
                    "%s · %d 台" % (self._kind_filter, len(view)))
            elif self._room_name:
                self.win.page_devices.set_room_label(self._room_name)
        except Exception:
            pass
        log.debug("apply_devices 返回")
        # 联动组：意图窗口内保持用户选择，窗口外按 OR 语义对齐
        for c in self.win.page_devices.cards():
            want = self._link_hold(str(c.did))
            if want is None:
                continue
            try:
                if c._on != want:
                    c.set_on(want, force=True)
                c.lock(self.INTENT_TTL, want)
            except Exception:
                pass
        # 绑定组：锁定窗口内以主状态为准，强制成员对齐（防止事件顺序导致的"有的开有的关"）
        try:
            from device_card import GroupCard
            import time as _t
            for c in self.win.page_devices.cards():
                if isinstance(c, GroupCard) and _t.time() < c._user_lock:
                    c.set_group(c._on)
        except Exception:
            log.debug("组状态收敛失败")
        self._link_reconcile()
        if need:
            # 布局已落地 → 撤掉加载遮罩（这条别丢，丢了会一直转圈）
            QTimer.singleShot(180, self._hide_loading)
        # 每次刷新都确保卡片按视口宽度排好（否则重建后可能挤成一列）
        try:
            pg = self.win.page_devices
            pg._force_flow()
            log.debug("force_flow 完成")
            QTimer.singleShot(120, pg._force_flow)
            # 卡片建完后再放小游戏（此时 cards() 才有东西）
            QTimer.singleShot(280, pg._place_filler)
            QTimer.singleShot(650, pg._place_filler)
            QTimer.singleShot(600, pg.ensure_filler_ok)

        except Exception:
            pass
        try:
            import device_catalog as _DC
            self.win.page_types.set_devices(
                [dict(d, kind=A.bucket(d),
                      category=_DC.category_of(d),
                      bucket=_DC.bucket_of(d)) for d in self._devs])
        except Exception:
            pass
        self._refresh_hint(view)
        if not view:
            if self._room_filter:
                tip = "该房间暂无设备"
            elif self._online_only:
                tip = "当前没有在线设备，请检查设备电源/网络"
            elif not self._devs and self._refreshing:
                tip = "正在加载设备…"
            elif not self._devs and self._load_error:
                tip = ("加载失败：%s\n请检查网络后点右上角「刷新」，8 秒后会自动重试"
                       % self._load_error)
            elif not self._devs:
                tip = "未发现设备：请确认米家 App 里该账号下有设备，然后点右上角刷新"
            else:
                tip = "这里还没有设备"
            self.win.page_devices.set_empty_placeholder(True, tip)
        else:
            self.win.page_devices.set_empty_placeholder(False)

    def _apply_specs_rebuild(self):
        try:
            import device_spec as _S
            props = getattr(self.service, "PROPS", {}) or {}
            models = {str(d.get("did")): str(d.get("model") or "") for d in self._devs}
            n = 0
            raw_all = getattr(self.service, "_RAW", {}) or {}
            for did, m in props.items():
                if m:
                    # 用真实属性键（on-1/on-2…）而不是 UI 短标签，
                    # 否则未知多路设备会拿到一个不存在的 "on" 键。
                    keys = list((raw_all.get(did) or {}).keys()) or list(m.keys())
                    _S.seed_props(did, keys, models.get(str(did)))
                    n += 1
            log.info("属性表注入 %d 台", n)
            if n and self.win and self.win.page_devices.cards():
                self.win.apply_devices(
                    self._view_devs(), self.cache,
                    (A.load_cfg().get("bindings") or {}),
                    getattr(self, "_last_groups", []), force=True)
                try:
                    import device_catalog as _DC
                    self.win.page_types.set_devices(
                        [dict(d, kind=A.bucket(d),
                              category=_DC.category_of(d),
                              bucket=_DC.bucket_of(d)) for d in self._devs])
                except Exception:
                    pass
                try:
                    self._refresh_dashboard_wall()
                except Exception:
                    pass
        except Exception:
            log.exception("属性表重建失败")

    def _on_specs_ready(self):
        """worker 抓到属性表后，重建一次卡片，让滑块/空调面板按真实能力渲染"""
        if getattr(self, "_specs_applied", False):
            return
        if not self._devs:
            return
        self._specs_applied = True
        self._apply_specs_rebuild()
        try:
            if self.win and self.win.page_devices.cards():
                self.win.page_devices.apply_devices(
                    self._devs, values=self.cache,
                    bindings=(A.load_cfg().get("bindings") or {}),
                    groups=getattr(self, "_last_groups", []), force=True)
                log.info("属性表就绪，卡片重建")
        except Exception:
            log.exception("属性表就绪重建失败")

    def _update_env_chip(self):
        self._update_room_counts()
        try:
            chips = []
            ts, hs = [], []
            for _did, v in (self.cache or {}).items():
                if v.get("temp") is not None:
                    ts.append(float(v["temp"]))
                if v.get("hum") is not None:
                    hs.append(float(v["hum"]))
            if ts:
                chips.append("%.1f°" % (sum(ts) / len(ts)))
            if hs:
                chips.append("%d%%" % round(sum(hs) / len(hs)))
            _n = len(self._devs or [])
            _on = sum(1 for d in (self._devs or []) if A.is_online(d))
            if _n:
                chips.append("在线 %d%%" % round(_on * 100.0 / _n))
            if self.win:
                self.win.page_devices.set_env_status("  ·  ".join(chips))
        except Exception:
            log.debug("环境胶囊失败", exc_info=True)

    def _on_values(self, values):
        if not isinstance(values, dict):
            values = {}
        self._update_env_chip()
        if not getattr(self, "_specs_seeded", False) and self._devs:
            self._specs_seeded = True
            QTimer.singleShot(80, self._apply_specs_rebuild)
        if not self.win:
            return
        # 0) 刚下发过的属性：20 秒内以本地为准，忽略云端旧值
        try:
            import time as _t
            now = _t.time()
            for did in list((values or {}).keys()):
                rec = self._recent_writes.get(str(did))
                if not rec:
                    continue
                key, val, ts = rec
                if now - ts > 20:
                    self._recent_writes.pop(str(did), None)
                    continue
                patch = values.get(did)
                if isinstance(patch, dict):
                    _kn = str(key).replace("_", "-").lower()
                    if _kn == "on" or (_kn.startswith("on-")
                                       and _kn[3:].isdigit()):
                        # worker 的统一短标签是 "on"，设备真实键可能是 on-2。
                        # 它还会把 on 与 on-2 两个别名一起回传；必须同时过滤，
                        # 否则只删掉 on 时 on-2 的旧值又会写回缓存导致状态回弹。
                        _allowed = {"on"} if _kn == "on" else {"on", _kn}
                        _alias_keys = [
                            _pk for _pk in patch
                            if str(_pk).replace("_", "-").lower() in _allowed]
                        for _ak in _alias_keys:
                            try:
                                if bool(patch.get(_ak)) != bool(val):
                                    patch.pop(_ak, None)
                            except Exception:
                                continue
                    else:
                        # 实际属性可能用 on-2，也可能用 on_2，按归一化名找真实键
                        try:
                            tag = next((_pk for _pk in patch
                                        if str(_pk).replace("_", "-").lower() == _kn),
                                       None)
                            if tag is None:
                                # 滑杆记录的是卡片真实属性名，worker 回传的是短标签；
                                # 例如 target-position -> position、color-temperature -> color_temp。
                                _worker_alias = {
                                    "target-position": "position",
                                    "target-temperature": "temp",
                                    "target-temp": "temp",
                                    "color-temperature": "color-temp",
                                    "brightness-level": "brightness",
                                    "fan-level": "fan",
                                    "fan-speed": "fan-speed",
                                    "electric-power": "watt",
                                    "power-consumption": "energy",
                                }.get(_kn)
                                if _worker_alias:
                                    tag = next((_pk for _pk in patch
                                                if str(_pk).replace("_", "-").lower()
                                                == _worker_alias), None)
                        except Exception:
                            tag = None
                        if (tag is not None and tag in patch
                                and not _recent_value_same(patch[tag], val)):
                            patch.pop(tag, None)
        except Exception:
            pass
        # 1) 先算出「真正变化了 on」的设备（用旧缓存对比），只有它们能驱动联动组
        changed = []
        for did, patch in (values or {}).items():
            if not isinstance(patch, dict):
                continue
            # 入缓存前统一归一 on/on-N，防任何来源的字符串布尔污染
            for _pk in list(patch.keys()):
                _n = str(_pk).replace("_", "-")
                if _pk == "on" or (_n.startswith("on-") and _n[3:].isdigit()):
                    patch[_pk] = _S.as_bool(patch[_pk])
            # 所有属性都进缓存（温度/湿度没有 on，之前被这条 continue 丢掉了）
            _st = self.cache.setdefault(str(did), {})
            _old_on = _st.get("on")
            _st.update(patch)
            if "on" not in patch:
                continue
            old = None if _old_on is None else _S.as_bool(_old_on)
            _nv = patch["on"]
            if isinstance(_nv, str):
                new = _nv.strip().lower() in ("1", "true", "on", "yes", "open", "opened")
            elif isinstance(_nv, (int, float)) and not isinstance(_nv, bool):
                new = _nv != 0
            else:
                new = bool(_nv)
            if old is None or bool(old) != new:
                # 该组正处于用户意图窗口 → 刷新不得驱动它
                if self._link_hold(str(did)) is None:
                    changed.append((str(did), new))
        # 2) 记录组状态（先记录，让视图里的意图覆盖生效）
        for did, on in changed:
            try:
                self.link_bus.sync.emit(did, on)
            except Exception:
                pass
        # 3) 用户正在拖滑块 / 操作该设备 → 跳过它，别跟用户抢
        busy = self._occupied_did()
        if busy:
            values = {k: v for k, v in (values or {}).items() if str(k) != busy}
        self._apply_view(values)
        # 3) 视图落地后统一对齐（OR 语义）
        # 绑定组：锁定窗口内以主状态为准，强制成员对齐（防止事件顺序导致的"有的开有的关"）
        try:
            from device_card import GroupCard
            import time as _t
            for c in self.win.page_devices.cards():
                if isinstance(c, GroupCard) and _t.time() < c._user_lock:
                    c.set_group(c._on)
        except Exception:
            log.debug("组状态收敛失败")
        self._link_reconcile()
        try:
            self._push_dashboard(values)
        except Exception:
            pass


    def _toggle_online_only(self, only: bool):
        self._online_only = bool(only)
        self._apply_view()

    def _on_busy(self, busy):
        self._refreshing = bool(busy)
        manual = bool(getattr(self, "_manual_refresh", False))
        if not busy:
            self._manual_refresh = False
        # 后台轮询不显示"刷新中"，只有用户手动刷新才反馈
        if self.win and manual:
            self.win.page_devices.set_refreshing(bool(busy))

    @staticmethod
    def _clamp_window_geometry(x, y, w, h, av):
        """旧几何可能来自更大的显示器：尺寸也要夹，不能只夹 x/y。"""
        x, y, w, h = int(x), int(y), int(w), int(h)
        w = max(900, min(w, av.width()))
        h = max(600, min(h, av.height()))
        x = max(av.left(), min(x, av.right() - w + 1))
        y = max(av.top(), min(y, av.bottom() - h + 1))
        return x, y, w, h

    def _restore_window_geometry(self):
        """恢复上次窗口位置/大小；越界时夹回当前屏幕。"""
        try:
            cfg = A.load_cfg()
            self._restore_maximized = bool(cfg.get("win_maximized"))
            g = cfg.get("win_geometry")
            if not (isinstance(g, (list, tuple)) and len(g) == 4):
                # 首次启动也居中，不沿用 Qt/系统给的随机位置。
                w, h = self.win.width(), self.win.height()
            else:
                _x, _y, w, h = [int(v) for v in g]
                if w < 900 or h < 600:
                    w, h = self.win.width(), self.win.height()
            scr = self.app.primaryScreen()
            if scr is None:
                return
            av = scr.availableGeometry()
            w = max(760, min(int(w), av.width()))
            h = max(470, min(int(h), av.height()))
            x = av.x() + max(0, (av.width() - w) // 2)
            y = av.y() + max(0, (av.height() - h) // 2)
            x, y, w, h = self._clamp_window_geometry(x, y, w, h, av)
            self.win.setGeometry(x, y, w, h)
        except Exception:
            log.debug("恢复窗口位置失败", exc_info=True)

    def _save_window_geometry(self):
        try:
            if self.win is None or self.win.isMinimized():
                return
            cfg = A.load_cfg()
            maxed = bool(self.win.isMaximized())
            cfg["win_maximized"] = maxed
            if not maxed:
                r = self.win.geometry()
                cfg["win_geometry"] = [int(r.x()), int(r.y()), int(r.width()), int(r.height())]
            A.save_cfg(cfg)
        except Exception:
            log.debug("保存窗口位置失败", exc_info=True)

    def _schedule_geometry_save(self):
        try:
            if getattr(self, "_geom_timer", None) is None:
                self._geom_timer = QTimer(self.win)
                self._geom_timer.setSingleShot(True)
                self._geom_timer.setInterval(700)
                self._geom_timer.timeout.connect(self._save_window_geometry)
            self._geom_timer.start()
        except Exception:
            pass

    def _on_window_resize(self):
        """主窗缩放：空调抽屉实时贴右边"""
        self._schedule_geometry_save()
        dr = getattr(self, "_drawer", None)
        if dr is not None:
            try:
                dr.reposition()
            except RuntimeError:
                self._drawer = None     # 已销毁
            except Exception:
                pass
        mk = getattr(self, "_mask", None)
        if mk is not None and self.win is not None:
            try:
                if mk.isVisible():
                    mk.setGeometry(self.win.rect())
                    mk.raise_()
            except RuntimeError:
                self._mask = None

    def _on_drag_dropped(self, did, target_did):
        """拖拽落点：两张卡片并行换位（脱离布局，动画结束再提交数据）"""
        if not self.win:
            return
        page = self.win.page_devices
        log.debug("拖拽调试 drop %s -> %s swapping=%r", did, target_did, page.is_swapping())
        if page.is_swapping():
            return
        by_did = {str(c.did): c for c in page.cards()}
        src = by_did.get(str(did))
        dst = by_did.get(str(target_did))
        if src is None or dst is None or src is dst:
            return

        def commit():
            # 4) 动画结束后交换底层数据 + 存盘
            order = [str(d.get("did")) for d in self._devs]
            try:
                a, b = order.index(str(did)), order.index(str(target_did))
            except ValueError:
                return
            self._devs[a], self._devs[b] = self._devs[b], self._devs[a]
            self.layout.set_order([str(d.get("did")) for d in self._devs])

        page.swap_cards_animated(src, dst, on_commit=commit)

    # ---------- 联动组（手动绑定，广播同步） ----------
    def _reload_link_groups(self):
        self.link_groups = self._normalize_groups(A.load_cfg().get("link_groups"))
        return self.link_groups

    def _group_key(self, did):
        """返回该 did 所在组（frozenset），不在组里返回 None"""
        did = str(did)
        for g in self.link_groups:
            if any(x.split("|", 1)[0] == did for x in g):
                return frozenset(x.split("|", 1)[0] for x in g)
        return None

    INTENT_TTL = 8.0        # 用户操作后 8 秒内以"意图"为准（设备慢响应不打架）

    def _apply_link_sync(self, did, on):
        """刷新驱动：不直接改 UI，由 _link_reconcile 统一按物理语义对齐"""
        return

    def _apply_link_intent(self, did, on):
        """用户驱动：8 秒内整组以用户意图为准（立刻推给同伴）"""
        if not self.win:
            return
        import time as _t
        key = self._group_key(did)
        if key is None:
            return
        self._link_state[key] = (bool(on), _t.time(), True)
        cards = {str(c.did): c for c in self.win.page_devices.cards()}
        for member in key:
            c = cards.get(member)
            if c is None:
                continue
            try:
                if c._on != bool(on):
                    c.set_on(bool(on), force=True)
                c.lock(self.INTENT_TTL, bool(on))
                self.cache.setdefault(member, {})["on"] = bool(on)
            except Exception:
                log.debug("联动同步失败 %s", member)
        log.info("联动意图: %s -> on=%s（组内 %d 台）", str(did)[-6:], on, len(key))

    def _link_hold(self, did):
        """该设备所在组是否处于「用户意图」窗口；是则返回 on，否则 None"""
        import time as _t
        key = self._group_key(did)
        if key is None:
            return None
        st = self._link_state.get(key)
        if not st:
            return None
        on, ts, hold = st
        if not hold or _t.time() - ts > self.INTENT_TTL:
            return None
        return on

    def _link_reconcile(self):
        # [已废弃] 联动组改为合并成一张大卡后，这里再按 OR 对齐会把灯强行拉回"开"。
        # 组状态只认主设备（灯）自己的真实值 + 用户操作锁，保持返回。
        return

        """组内对齐（物理语义）：任一台为开 → 整组显示开。

        这样两个开关控制同一盏灯时，UI 永远不会出现"A关着B开着"的撕裂状态。
        用户刚操作过的组（意图窗口内）跳过，尊重用户当下的选择。
        """
        if not self.win or not self.link_groups:
            return
        cards = {str(c.did): c for c in self.win.page_devices.cards()}
        for g in self.link_groups:
            members = [str(x.split("|", 1)[0]) for x in g]
            cs = [cards[m] for m in dict.fromkeys(members) if m in cards]
            if len(cs) < 2:
                continue
            if any(self._link_hold(str(c.did)) is not None for c in cs):
                continue                       # 用户正在操作这个组
            val = any(c._on for c in cs)
            for c in cs:
                if c._on != val:
                    try:
                        c.set_on(val, force=True)
                        self.cache.setdefault(str(c.did), {})["on"] = val
                    except Exception:
                        pass

    def _edit_link_group(self, card):
        """右键「控制关系…」：绑定目标 + 联动组合并成一个面板"""
        if not self.win:
            return
        try:
            from relation_dialog import RelationDialog
            from link_group import group_of
            import device_spec as _S
            did = str(card.did)
            def _has_real_switch(d):
                try:
                    _d = str(d.get("did") or "")
                    _c = _S.safe_parse(d, _S.props_of(_d))
                    return bool(_c.has_power)
                except Exception:
                    return False
            others = [d for d in self._devs
                      if str(d.get("did")) != did and _has_real_switch(d)]
            targets = [d for d in others if A.bucket(d) in ("light", "ac")]
            current = (A.load_cfg().get("bindings") or {}).get(did)
            cur_group = [str(x).split("|", 1)[0] for x in group_of(self.link_groups, did)]
            cur_group = [x for x in cur_group if x != did]
            dlg = RelationDialog(self.win, card.name, targets, others,
                                 current, cur_group,
                                 lambda tgt, picks: self._save_relation(did, tgt, picks))
            dlg.exec()
        except Exception:
            log.debug("控制关系面板失败", exc_info=True)

    def _save_relation(self, did, target, picks):
        cfg = A.load_cfg()
        b = dict(cfg.get("bindings") or {})
        if target:
            b[str(did)] = str(target)
        else:
            b.pop(str(did), None)
        cfg["bindings"] = b
        groups = self._normalize_groups(cfg.get("link_groups"))
        picks = [str(x).split("|", 1)[0] for x in (picks or []) if x]
        picks = [x for x in picks if x != str(did) and x != str(target or "")]
        groups = [g for g in ([x for x in grp if x.split("|", 1)[0] != str(did)]
                              for grp in groups) if len(g) >= 2]
        if picks:
            groups = [g for g in ([x for x in grp
                                   if x.split("|", 1)[0] not in set(picks)]
                                  for grp in groups) if len(g) >= 2]
            groups.append([str(did)] + picks)
        cfg["link_groups"] = groups
        A.save_cfg(cfg)
        self._reload_link_groups()
        self._apply_view()
        if target:
            self._toast("已绑定目标设备", ok=True)
        if picks:
            self._toast("已设置 %d 台联动设备" % (len(picks) + 1), ok=True)
        if not target and not picks:
            self._toast("已清除控制关系")

    def _save_link_group(self, did, picked):
        """把 did 和 picked 写成一组（互斥：先从旧组里摘掉）"""
        cfg = A.load_cfg()
        groups = self._normalize_groups(cfg.get("link_groups"))
        # 1) 解除联动：把 did 所在的整组一起解体（用户预期是拆回独立卡片）
        if not picked:
            groups = [g for g in groups
                      if not any(x.split("|", 1)[0] == did for x in g)]
        else:
            groups = [g for g in ([x for x in grp if x.split("|", 1)[0] != did]
                                  for grp in groups) if len(g) >= 2]
        # 2) 把 picked 也一并从旧组移除，避免一人多组
        picked = [str(x) for x in picked if x]
        if picked:
            groups = [g for g in ([x for x in grp
                                   if x.split("|", 1)[0] not in set(picked)]
                                  for grp in groups) if len(g) >= 2]
            groups.append([did] + picked)
        cfg["link_groups"] = groups
        A.save_cfg(cfg)
        self._reload_link_groups()
        if picked:
            self._toast("已绑定 %d 台设备的联动" % (len(picked) + 1), ok=True)
        else:
            self._toast("已解除联动")
        # 立刻重建卡片（不然大卡会一直留着，等 5 秒刷新才变）
        self._apply_view()
        card = next((c for c in self.win.page_devices.cards()
                     if str(c.did) == str(did)), None) if self.win else None
        if card is not None:
            self.link_bus.sync.emit(str(did), bool(card._on))

    def _rename_device(self, card):
        try:
            from relation_dialog import RenameDialog
            def _save(n):
                if n:
                    self.layout.set_alias(card.did, n)
                    self.service.refresh()
            RenameDialog(self.win, card.name, _save).exec()
        except Exception:
            log.debug("重命名失败", exc_info=True)

    def _pin_device(self, card):
        try:
            pinned = self.layout.toggle_pin(card.did)
            # 立即按最新置顶顺序重排，不等下一次网络刷新
            try:
                self._devs = self.layout.apply(self._devs)
                self._apply_view()
            except Exception:
                pass
            self._toast("已置顶：%s" % card.name if pinned else "已取消置顶：%s" % card.name)
            if pinned:
                QTimer.singleShot(20, lambda d=card.did: self._pulse_card(d))
        except Exception:
            log.debug("置顶失败", exc_info=True)
        self.service.refresh()

    def _pulse_card(self, did):
        """置顶后用一次短光脉冲提示卡片已移动，不再瞬间无反馈。"""
        try:
            from PySide6.QtCore import QPropertyAnimation
            page = getattr(self.win, "page_devices", None)
            card = next((c for c in page.cards() if str(c.did) == str(did)), None)
            if card is None:
                return
            a = QPropertyAnimation(card, b"glow", card)
            a.setDuration(620)
            a.setKeyValueAt(0.0, 0.0)
            a.setKeyValueAt(0.22, 1.0)
            a.setKeyValueAt(1.0, 0.0)
            a.start()
            card._pin_anim = a
        except Exception:
            pass

    def _hide_device(self, card):
        self.layout.set_hidden(card.did, True)
        try:
            self._devs = self.layout.apply(self._devs)
            self._apply_view()
        except Exception:
            pass
        self._toast(f"已隐藏：{card.name}")
        self.service.refresh()

    def _show_hidden_devices(self):
        """设备页「已隐藏 N」：列出隐藏设备，点一下恢复，不需要翻配置。"""
        try:
            hidden = {str(x) for x in (self.layout.data.get("hidden") or [])}
            devs = [d for d in (getattr(self, "_all_devs", []) or [])
                    if str(d.get("did")) in hidden]
            if not devs:
                self._toast("当前没有隐藏设备")
                try:
                    self.win.page_devices.set_hidden_count(0)
                except Exception:
                    pass
                return
            menu = QMenu(self.win)
            for d in devs:
                did = str(d.get("did"))
                name = self.layout.alias_of(did) or d.get("name") or did
                try:
                    import device_spec as _S
                    name = _S.zh_name_of(dict(d, name=name))
                except Exception:
                    pass
                room = str(d.get("room") or d.get("_room") or "")
                state = "在线" if A.is_online(d) else "离线"
                txt = "%s · %s · %s" % (name, room or "未分房间", state)
                act = menu.addAction(txt)
                act.triggered.connect(lambda _=False, x=did: self._unhide_device(x))
            menu.addSeparator()
            all_act = menu.addAction("恢复全部隐藏设备")
            all_act.triggered.connect(lambda _=False: self._unhide_all_devices())
            btn = self.win.page_devices.hidden_btn
            menu.exec(btn.mapToGlobal(QPoint(0, btn.height())))
        except Exception:
            log.exception("打开隐藏设备列表失败")

    def _unhide_device(self, did):
        try:
            self.layout.set_hidden(did, False)
            self._devs = self.layout.apply(getattr(self, "_all_devs", self._devs))
            self._apply_view()
            self.service.refresh()
            self._toast("已恢复显示")
        except Exception:
            log.exception("恢复隐藏设备失败")

    def _unhide_all_devices(self):
        try:
            for did in list(self.layout.data.get("hidden") or []):
                self.layout.set_hidden(did, False)
            self._devs = self.layout.apply(getattr(self, "_all_devs", self._devs))
            self._apply_view()
            self.service.refresh()
            self._toast("已恢复全部隐藏设备")
        except Exception:
            log.exception("恢复全部隐藏设备失败")

    def _on_scroll(self):
        """滚动列表时关闭悬浮小窗"""
        w = getattr(self, "_popup", None)
        if w is not None:
            try:
                w.close_popup()
            except Exception:
                pass
            self._popup = None

    def _fullscreen_busy(self):
        """Windows 通知状态：全屏 D3D 游戏 / 演示 / 忙碌时为 True。"""
        try:
            import ctypes
            from ctypes import wintypes
            state = ctypes.c_int(0)
            hr = ctypes.windll.shell32.SHQueryUserNotificationState(
                ctypes.byref(state))
            # 2=BUSY 太宽泛（全屏窗口/系统忙碌都可能），只认独占全屏与演示
            if hr == 0 and state.value in (3, 4):
                u = ctypes.windll.user32
                u.GetForegroundWindow.restype = wintypes.HWND
                u.GetWindowThreadProcessId.argtypes = [
                    wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
                hwnd = u.GetForegroundWindow()
                if not hwnd:
                    return False
                pid = wintypes.DWORD()
                u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value and pid.value != __import__("os").getpid():
                    return True
        except Exception:
            pass
        return False

    def _fullscreen_foreground(self):
        """前台窗口铺满所在显示器（无边框全屏视频/游戏）也算全屏。"""
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            u.GetForegroundWindow.restype = wintypes.HWND
            u.GetWindowThreadProcessId.argtypes = [
                wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR,
                                        ctypes.c_int]
            u.GetWindowRect.argtypes = [wintypes.HWND,
                                        ctypes.POINTER(wintypes.RECT)]
            u.MonitorFromWindow.restype = wintypes.HANDLE
            u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            hwnd = u.GetForegroundWindow()
            if not hwnd:
                return False
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == __import__("os").getpid():
                return False
            cls = ctypes.create_unicode_buffer(256)
            u.GetClassNameW(hwnd, cls, 256)
            if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd",
                             "Shell_SecondaryTrayWnd"):
                return False
            if _ignorable_fullscreen_class(cls.value):
                return False
            try:
                if u.GetWindowLongW(hwnd, -20) & 0x20:
                    return False
            except Exception:
                pass
            rc = wintypes.RECT()
            if not u.GetWindowRect(hwnd, ctypes.byref(rc)):
                return False
            mon = u.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST

            class MI(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD),
                            ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT),
                            ("dwFlags", wintypes.DWORD)]

            u.GetMonitorInfoW.argtypes = [wintypes.HANDLE,
                                          ctypes.POINTER(MI)]
            mi = MI()
            mi.cbSize = ctypes.sizeof(MI)
            if not u.GetMonitorInfoW(mon, ctypes.byref(mi)):
                return False
            # 媒体播放器：最大化也算（抖音/VLC/播放器常是无边框最大化）；
            # 其它应用只认真正铺满显示器，避免最大化资源管理器把挂件藏掉。
            _media = ("douyin", "potplayer", "vlc", "mpc", "mpv", "bilibili",
                      "iqiyi", "youku", "qqlive", "tencentvideo", "wmplayer",
                      "kodi", "plex", "kuaishou", "xigua", "mgtv", "pptv",
                      "sohu", "qiyi", "acfun", "huya", "douyu")
            _exe = ""
            try:
                k = ctypes.windll.kernel32
                k.OpenProcess.restype = wintypes.HANDLE
                k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL,
                                          wintypes.DWORD]
                k.QueryFullProcessImageNameW.argtypes = [
                    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                    ctypes.POINTER(wintypes.DWORD)]
                k.CloseHandle.argtypes = [wintypes.HANDLE]
                hproc = k.OpenProcess(0x1000, False, pid.value)
                if hproc:
                    _buf = ctypes.create_unicode_buffer(1024)
                    _sz = wintypes.DWORD(1024)
                    if k.QueryFullProcessImageNameW(hproc, 0, _buf,
                                                    ctypes.byref(_sz)):
                        _exe = __import__("os").path.basename(
                            _buf.value).lower().rsplit(".", 1)[0]
                    k.CloseHandle(hproc)
            except Exception:
                _exe = ""
            if _exe in _media:
                mw = mi.rcWork.right - mi.rcWork.left
                mh = mi.rcWork.bottom - mi.rcWork.top
                ratio = 0.96
            else:
                mw = mi.rcMonitor.right - mi.rcMonitor.left
                mh = mi.rcMonitor.bottom - mi.rcMonitor.top
                ratio = 0.98
            ww = rc.right - rc.left
            wh = rc.bottom - rc.top
            if mw <= 0 or mh <= 0:
                return False
            return (ww >= mw * ratio and wh >= mh * ratio)
        except Exception:
            return False

    def _any_fullscreen_window(self):
        """检测任意可见的独占/无边框全屏窗口，避免后台全屏视频被小窗抢焦点后误恢复。"""
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            self_pid = os.getpid()
            found = [False]
            # 只看前台窗口所在显示器：副屏全屏不应藏掉主屏挂件
            watch_mons = set()
            try:
                _fg = u.GetForegroundWindow()
                if _fg:
                    _am = u.MonitorFromWindow(_fg, 2)
                    if _am:
                        watch_mons.add(_am)
            except Exception:
                pass
            try:
                if self.widget is not None and self.widget.isVisible():
                    _wm = u.MonitorFromWindow(int(self.widget.winId()), 2)
                    if _wm:
                        watch_mons.add(_wm)
            except Exception:
                pass
            skip_cls = {"Progman", "WorkerW", "Shell_TrayWnd",
                        "Shell_SecondaryTrayWnd"}

            def _cb(hwnd, _lp):
                if found[0]:
                    return False
                try:
                    if not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
                        return True
                    pid = wintypes.DWORD()
                    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    if pid.value == self_pid:
                        return True
                    cls = ctypes.create_unicode_buffer(128)
                    u.GetClassNameW(hwnd, cls, 128)
                    if cls.value in skip_cls:
                        return True
                    # NVIDIA/CEF 透明覆盖层也是“全屏窗口”，但不是视频/游戏
                    if _ignorable_fullscreen_class(cls.value):
                        return True
                    _ex = u.GetWindowLongW(hwnd, -20)
                    if _ex & 0x20:  # WS_EX_TRANSPARENT
                        return True
                    cloaked = wintypes.DWORD(0)
                    try:
                        ctypes.windll.dwmapi.DwmGetWindowAttribute(
                            hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                    except Exception:
                        pass
                    if cloaked.value:
                        return True
                    rc = wintypes.RECT()
                    u.GetWindowRect(hwnd, ctypes.byref(rc))
                    ww, wh = rc.right - rc.left, rc.bottom - rc.top
                    if ww <= 0 or wh <= 0:
                        return True
                    class MONITORINFO(ctypes.Structure):
                        _fields_ = [("cbSize", wintypes.DWORD),
                                    ("rcMonitor", wintypes.RECT),
                                    ("rcWork", wintypes.RECT),
                                    ("dwFlags", wintypes.DWORD)]
                    mi = MONITORINFO()
                    mi.cbSize = ctypes.sizeof(MONITORINFO)
                    mon = u.MonitorFromWindow(hwnd, 2)
                    if not mon or not u.GetMonitorInfoW(mon, ctypes.byref(mi)):
                        return True
                    if watch_mons and mon not in watch_mons:
                        return True
                    mw = mi.rcMonitor.right - mi.rcMonitor.left
                    mh = mi.rcMonitor.bottom - mi.rcMonitor.top
                    if mw > 0 and mh > 0 and ww >= mw * 0.98 and wh >= mh * 0.98:
                        found[0] = True
                        return False
                except Exception:
                    pass
                return True

            proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(_cb)
            u.EnumWindows(proc, 0)
            return found[0]
        except Exception:
            return False

    def _check_game_mode(self):
        try:
            p = A.load_cfg().get("personalization") or {}
            if not bool(p.get("game_hide", False)):
                if self._game_mode:
                    self._exit_game_mode()
                return
            _pg = getattr(self.win, "page_dashboard", None) if self.win else None
            _ov = getattr(_pg, "_obs_overlay", None) if _pg is not None else None
            if _ov is not None and _ov.isVisible():
                # 观测自己就是全屏置顶，SHQuery 会被它触发；
                # 此时只信“前台窗口真的铺满显示器”，别把自己藏掉
                busy = self._fullscreen_foreground()
            else:
                busy = (self._fullscreen_busy() or self._fullscreen_foreground()
                        or self._any_fullscreen_window())
            if busy and not self._game_mode:
                self._enter_game_mode()
            elif not busy and self._game_mode:
                self._exit_game_mode()
        except Exception:
            log.debug("游戏模式检测失败", exc_info=True)

    def _hide_floats_for_game(self):
        self._game_floats_hidden = []
        for _fw in list(getattr(self, "_desktop_floats", []) or []):
            try:
                if _fw.isVisible():
                    self._game_floats_hidden.append(_fw)
                    _fw.hide()
            except Exception:
                pass

    def _restore_game_floats(self):
        if self._game_mode or not self._ui_unlocked():
            return
        for _fw in list(getattr(self, "_game_floats_hidden", []) or []):
            try:
                _fw.show()
                _fw.raise_()
            except Exception:
                pass
        self._game_floats_hidden = []

    def _enter_game_mode(self):
        if self._game_mode:
            return
        self._game_mode = True
        _pending = getattr(self, "_game_pending_restore", None)
        self._game_pending_restore = None
        # 全屏重建时继承进入前的可见性，不能用“已隐藏”的当前状态覆盖
        _obs_was = False
        try:
            _pg0 = getattr(self.win, "page_dashboard", None) if self.win else None
            _ov0 = getattr(_pg0, "_obs_overlay", None) if _pg0 else None
            _obs_was = bool(_ov0 is not None and _ov0.isVisible())
        except Exception:
            pass
        self._game_saved = dict(_pending) if _pending else {
            "widget": bool(self.widget is not None and self.widget.isVisible()),
            "timer": int(self.timer.interval()),
        }
        self._game_saved.setdefault("obs", _obs_was)
        try:
            if self.widget is not None:
                try:
                    self.widget.hide_faded()
                except Exception:
                    self.widget.hide()
            self._update_tools()
            QTimer.singleShot(180, self._update_tools)
        except Exception:
            pass
        # 观测模式也是全屏置顶窗口；游戏全屏时主动收起，别挡住游戏
        try:
            page = getattr(self.win, "page_dashboard", None) if self.win else None
            ov = getattr(page, "_obs_overlay", None) if page else None
            if ov is not None and ov.isVisible():
                ov._timer.stop()
                try:
                    import ctypes
                    if getattr(ov, "_time_period", False):
                        ctypes.windll.winmm.timeEndPeriod(1)
                        ov._time_period = False
                except Exception:
                    pass
                ov.hide()
                self._game_restore_main = True
                if page is not None:
                    try:
                        page._obs_btn.show()
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            if getattr(self, "_cmd_win", None) is not None:
                self._cmd_win.close()
                self._cmd_win = None
        except Exception:
            pass
        try:
            self._hide_floats_for_game()
        except Exception:
            pass
        try:
            self.timer.setInterval(max(30000, self.timer.interval()))
        except Exception:
            pass
        log.info("检测到全屏应用/游戏：挂件隐藏，刷新降频")

    def _ui_unlocked(self):
        try:
            lock = A.load_cfg().get("app_lock") or {}
            # 与 _guard_unlocked 一致：锁启用但尚未初始化 _unlocked 时按“未解锁”
            return bool(getattr(self, "_unlocked", False)
                        or not lock.get("enabled"))
        except Exception:
            return True

    def _exit_game_mode(self):
        if not self._game_mode:
            return
        self._game_mode = False
        saved = self._game_saved or {}
        self._game_saved = None
        self._game_pending_restore = saved
        try:
            self.timer.setInterval(int(saved.get("timer") or 10000))
        except Exception:
            pass
        # 防抖：小窗切换/播放器重建全屏的瞬间不要立刻弹挂件
        QTimer.singleShot(250, self._restore_after_fullscreen)
        log.info("全屏应用结束：等待恢复")

    def _restore_after_fullscreen(self):
        saved = getattr(self, "_game_pending_restore", None)
        if not saved or self._game_mode:
            return
        if not self._ui_unlocked():
            # 锁屏期间不要丢掉“全屏结束后该恢复”的状态，解锁后再恢复
            return
        try:
            if (self._any_fullscreen_window() or self._fullscreen_busy()
                    or self._fullscreen_foreground()):
                # 又进入全屏：保留待恢复状态，稍后重试，避免永久不恢复
                self._game_pending_restore = saved
                QTimer.singleShot(1000, self._restore_after_fullscreen)
                return
        except Exception:
            pass
        self._game_pending_restore = None
        _visible_ok = True
        try:
            if saved.get("widget"):
                if self.widget is None:
                    # 启动时在全屏守卫里 return，挂件对象根本没建；
                    # 退出全屏必须补建，而不是只 show 已有对象。
                    self._ensure_widget(True)
                else:
                    try:
                        self.widget.show_faded()
                    except Exception:
                        self.widget.show()
                    self.widget.raise_()
        except Exception:
            pass
        try:
            self._restore_game_floats()
        except Exception:
            pass
        if saved.get("obs"):
            try:
                page = getattr(self.win, "page_dashboard", None) if self.win else None
                if page is not None:
                    page._toggle_obs()
                self._game_restore_main = False
            except Exception:
                log.debug("全屏后恢复观测失败", exc_info=True)
                try:
                    if self.win is not None:
                        self.win.show()
                        self.win.raise_()
                except Exception:
                    pass
        elif getattr(self, "_game_restore_main", False):
            self._game_restore_main = False
            try:
                if self.win is not None and _visible_ok:
                    self.win.show()
                    self.win.raise_()
            except Exception:
                pass
        try:
            self._update_tools()
        except Exception:
            pass

    def _in_dnd(self):
        """夜间免打扰：支持跨零点区间；托盘可临时开 30 分钟。"""
        if getattr(self, "_dnd_until", 0) > __import__("time").time():
            return True
        try:
            p = A.load_cfg().get("personalization") or {}
            if not p.get("dnd_enabled"):
                return False
            f = int(p.get("dnd_from", 22)) % 24
            t = int(p.get("dnd_to", 7)) % 24
            if f == t:
                return False
            h = __import__("time").localtime().tm_hour
            if f < t:
                return f <= h < t
            return h >= f or h < t
        except Exception:
            return False

    def _toast(self, msg, ok=False):
        if getattr(self, "_game_mode", False):
            return
        # 免打扰只静音成功提示，失败/告警仍然要看得见
        if ok and self._in_dnd():
            return
        if not self.win:
            return
        try:
            from qfluentwidgets import InfoBar, InfoBarPosition
            (InfoBar.success if ok else InfoBar.warning)(
                "嘉米智控", msg, duration=2400,
                position=InfoBarPosition.TOP_RIGHT, parent=self.win)
        except Exception:
            log.warning(msg)

    def _rebuild_window(self):
        """主题切换后重建窗口，让所有颜色按新主题重新生成"""
        if not self.win:
            return
        # 切主题不是首次启动，绝对不能再弹新手引导。
        self._suppress_onboarding = True
        # 先清掉所有弹窗/抽屉/遮罩引用（随窗口一起销毁）
        self._drawer = None
        self._mask = None
        self._close_all_popups()
        if getattr(self, "_panel", None) is not None:
            try:
                self._panel.hide()
            except Exception:
                pass
            self._panel = None
        was_max = self.win.isMaximized()
        self.win.hide()
        self.win.setParent(None)
        self.win.deleteLater()
        self.win = None
        self.show_main()
        if was_max and self.win:
            self.win.showMaximized()

    # 只有这些才是"真的登录失效"，避免网络抖动（文案里带"登录"）被误判成过期
    @staticmethod
    def _cn_err(msg) -> str:
        """把 requests 的英文异常翻成人话，界面绝不出现英文"""
        low = str(msg).lower()
        if any(k in low for k in ("connection", "remote", "disconnected",
                                  "timeout", "timed out", "max retries")):
            return "网络连接失败"
        if "401" in low or "unauthorized" in low:
            return "登录已失效"
        if "ssl" in low or "certificate" in low:
            return "安全连接失败"
        text = str(msg).split("\n")[0].strip()
        # 全英文就统一兜底
        return text if any("\u4e00" <= ch <= "\u9fff" for ch in text) else "网络请求失败"

    AUTH_FAIL_MARKERS = ("401", "unauthorized", "token失效", "token 失效",
                         "请重新登录", "登录已过期", "登录过期", "auth expired")

    def _on_error(self, msg):
        low = str(msg).lower()
        if any(k in low for k in self.AUTH_FAIL_MARKERS):
            log.warning("登录态失效，静默回到扫码页：%s", msg)
            # 不再先弹“登录已过期”InfoBar；扫码窗就是唯一提示，
            # 避免登录窗后面又叠一个登录失效提示窗。
            self.logout(confirm=False)
            return
        short = self._cn_err(msg)
        if not self._devs:
            self._load_error = short
        if self.win:
            try:
                from qfluentwidgets import InfoBar, InfoBarPosition
                InfoBar.error(APP_NAME, f"刷新失败：{short}", duration=TOAST_MS,
                              position=InfoBarPosition.TOP_RIGHT, parent=self.win)
            except Exception:
                log.warning("刷新失败：%s", short)
        # 一台设备都没加载过：不能留白，要说明原因并自动重试
        if self.win and not self._devs:
            try:
                self.win.page_devices.hint.setText("加载失败")
                self.win.page_devices.set_empty_placeholder(
                    True, f"加载失败：{short}\n请检查网络后点右上角「刷新」，8 秒后会自动重试")
            except Exception:
                pass
            try:
                if getattr(self.win, "page_dashboard", None) is not None:
                    self.win.page_dashboard.set_error("加载失败：%s" % short)
            except Exception:
                pass
            QTimer.singleShot(8000, self._retry_refresh)

    def _is_master_key(self, did, key):
        try:
            if str(key) in ("", "None", "on"):
                return True
            return str(key) == str(self.ctrl.on_key(did) or "on")
        except Exception:
            return True

    def _on_action_done(self, did, name, text):
        pending = self._pending.pop(str(did), None)
        if pending:
            try:
                card, _val, _key = pending
                card.set_busy(False)            # 恢复按钮
            except Exception:
                log.debug("成功回调时卡片已销毁", exc_info=True)
                try:
                    _card, _val, _key = pending
                except Exception:
                    _val = None
            try:
                if _val is not None and self._is_master_key(did, _key):
                    self.link_bus.intent.emit(str(did), bool(_val))
            except Exception:
                log.debug("联动广播失败", exc_info=True)
            try:
                self.win.page_types.set_device_on(did, bool(_val))
            except Exception:
                pass
        try:
            _fb = getattr(self, "_type_fallback", None) or {}
            if str(did) in _fb:
                _on = _fb.pop(str(did))
                self.win.page_types.set_device_on(did, bool(_on))
        except Exception:
            pass
        try:
            _df = getattr(self, "_dashboard_fallback", None) or {}
            if str(did) in _df:
                _ent = _df.pop(str(did))
                _want = _ent[1] if isinstance(_ent, tuple) and len(_ent) > 1 else None
                if (not isinstance(_ent, tuple) or len(_ent) < 3) and self._is_master_key(did, "on"):
                    self.link_bus.intent.emit(str(did), bool(_want))
        except Exception:
            pass
        try:
            self._refresh_dashboard_wall()
        except Exception:
            pass
        try:
            _ev = str(text)
            if pending:
                _key = str(pending[2] or "")
                if _key == "on":
                    _ev = "开启" if bool(pending[1]) else "关闭"
                else:
                    _ev = "设置"
            else:
                _ev = _ev.replace("已开", "开启").replace("已关", "关闭")
            self.events.add("device", f"{name}", _ev, True)
        except Exception:
            pass
        if self.win:
            try:
                from qfluentwidgets import InfoBar, InfoBarPosition
                InfoBar.success(APP_NAME, f"{name}：{text}", duration=TOAST_MS,
                                position=InfoBarPosition.TOP_RIGHT, parent=self.win)
            except Exception:
                pass
        self.service.refresh()
        _verb = ("开启" if bool(pending[1]) else "关闭") if pending and str(pending[2] or "") == "on" else str(text)
        self._cmd_finish(True, "%s：%s" % (name, _verb))

    def _on_action_failed(self, did, name, msg):
        pending = self._pending.pop(str(did), None)
        if pending:                             # UI 先变了 → 回滚到真实状态
            try:
                card, value, key = pending
                card._user_lock = 0.0           # 解锁，允许回到真实状态
                card._intent = None
                card.set_on(not value, force=True)
                card.set_busy(False)            # 恢复按钮，绝不让它永远灰
            except Exception:
                log.debug("失败回滚时卡片已销毁", exc_info=True)
                try:
                    _card, value, key = pending
                except Exception:
                    value, key = None, None
            try:
                _k = str(key).replace("_", "-").lower()
                _ck = "on" if _k == "on" else str(key)
                if _k == "on" or (_k.startswith("on-") and _k[3:].isdigit()):
                    self.cache.setdefault(str(did), {})[_ck] = not bool(value)
            except Exception:
                log.debug("失败回滚缓存异常", exc_info=True)
            try:
                self._recent_writes.pop(str(did), None)
            except Exception:
                pass
            try:
                if self._is_master_key(did, key):
                    self.link_bus.intent.emit(str(did), not bool(value))
            except Exception:
                pass
            try:
                self.win.page_types.set_device_on(did, not bool(value))
            except Exception:
                pass
        try:
            _fb = getattr(self, "_type_fallback", None) or {}
            if str(did) in _fb:
                _want = _fb.pop(str(did))
                self.win.page_types.set_device_on(did, not bool(_want))
        except Exception:
            pass
        try:
            _df = getattr(self, "_dashboard_fallback", None) or {}
            if str(did) in _df:
                _ent = _df.pop(str(did))
                if isinstance(_ent, tuple) and len(_ent) >= 3:
                    _old, _want, _fk = _ent[0], _ent[1], str(_ent[2])
                else:
                    _old, _want = _ent if isinstance(_ent, tuple) else (None, None)
                    _fk = "on"
                if _old is not None:
                    self.cache.setdefault(str(did), {})[_fk] = _old
                else:
                    self.cache.setdefault(str(did), {}).pop(_fk, None)
                if _fk == "on" and self._is_master_key(did, "on"):
                    self.link_bus.intent.emit(str(did), not bool(_want))
        except Exception:
            pass
        try:
            # 挂件二级控制不走 _pending；失败回滚后同样要放开 recent 保护，
            # 让下一轮真实回读立刻纠正卡片/挂件，而不是被错误的新值挡 20 秒。
            self._recent_writes.pop(str(did), None)
        except Exception:
            pass
        try:
            self._refresh_dashboard_wall()
        except Exception:
            pass
        try:
            self.events.add("error", f"{name} 失败", str(msg), False)
        except Exception:
            pass
        if self.win:
            try:
                from qfluentwidgets import InfoBar, InfoBarPosition
                soft = ("超时" in str(msg)) or ("无法判断" in str(msg))
                text = (f"{name} 指令已发送，设备响应慢，请稍后确认"
                        if soft else f"{name} 失败：{msg}")
                (InfoBar.warning if soft else InfoBar.error)(
                    APP_NAME, text, duration=TOAST_MS,
                    position=InfoBarPosition.TOP_RIGHT, parent=self.win)
            except Exception:
                pass
        self._cmd_finish(False, "%s：%s" % (name, str(msg)[:50]))

    # ---------- 交互 ----------
    def _on_toggle(self, card, value):
        """真下发：先记下原状态；失败由 _on_action_failed 回滚并提示"""
        if not self._has_window():
            try:
                card.set_on(not bool(value), force=True)
            except Exception:
                pass
            return
        try:
            if (self._network_device(card.did)
                    or bool(getattr(getattr(card, "caps", None), "is_network", False))):
                if not self._ask_network_confirm(getattr(card, "name", ""), bool(value)):
                    card.set_on(not bool(value), force=True)
                    return
            key = self.ctrl.on_key(card.did) or "on"
        except Exception as e:
            card.set_on(not bool(value))
            self._on_error(str(e))
            return
        self._pending[str(card.did)] = (card, bool(value), key)
        # 立即反馈 + 锁 6 秒（设备慢响应时不被刷新刷回）
        try:
            card.set_on(bool(value), force=True)
            card.lock(20.0, bool(value))
        except Exception:
            pass
        card.set_busy(True)
        # 联动广播：组内其它设备立刻跟着变（只改 UI，不下发）
        try:
            self.link_bus.intent.emit(str(card.did), bool(value))
        except Exception:
            log.debug("联动广播失败")
        try:
            self.service.toggle(card.did, card.name, key, bool(value))
        except Exception as e:
            log.exception("旧开关入口控制失败")
            self._pending.pop(str(card.did), None)
            try:
                card.set_on(not bool(value), force=True)
                card.set_busy(False)
            except Exception:
                pass
            self._on_error("控制失败：%s" % str(e)[:80])

    # ---------- 手动绑定控制目标（绝不自动猜） ----------
    def _bind_target(self, card):
        """右键 → 选择这组开关要控制哪台设备（灯/空调）"""
        return self._edit_link_group(card)
        from binding import BindTargetDialog
        from device_card import GroupCard
        if isinstance(card, GroupCard):
            self._toast("这已经是一个绑定组了，请在单个开关上操作")
            return
        candidates = [d for d in self._devs
                      if str(d.get("did")) != str(card.did)
                      and A.is_controllable(d)
                      and A.bucket(d) in ("light", "ac")]
        if not candidates:
            self._toast("没有可绑定的目标设备（灯/空调）")
            return
        current = (A.load_cfg().get("bindings") or {}).get(str(card.did))
        dlg = BindTargetDialog(self.win, card.name, candidates, current,
                               lambda tgt: self._save_binding(str(card.did), tgt))
        dlg.exec()

    def _save_binding(self, sw_did, target_did):
        cfg = A.load_cfg()
        b = dict(cfg.get("bindings") or {})
        if target_did:
            b[sw_did] = str(target_did)
        else:
            b.pop(sw_did, None)
        cfg["bindings"] = b
        A.save_cfg(cfg)
        self._toast("已绑定到目标设备" if target_did else "已解除绑定", ok=bool(target_did))
        self._apply_view()

    def _unprotect_device(self, card):
        """用户主动解除网关/路由器类设备的保护（危险，需二次确认）"""
        A.add_unprotect(card.did)
        self._toast("%s 已解除保护，可手动控制（请谨慎）" % card.name, ok=True)
        self.service.refresh()
        self._apply_view()

    def _toggle_needs_confirm(self, did):
        try:
            _want = set(str(x) for x in (A.load_cfg().get("confirm_toggle") or []))
            return str(did) in _want and self.win is not None
        except Exception:
            # 配置读不到时宁可多确认一次，也不能绕过用户设置
            return True

    def _ask_toggle_confirm(self, name, on):
        try:
            from confirm_dialog import ToggleConfirmDialog
            dlg = ToggleConfirmDialog(str(name or ""), bool(on), self.win)
            return dlg.exec() == 1
        except Exception:
            # 确认框失败不能降级成“直接执行”，否则二次确认形同虚设
            log.warning("开关确认框失败，已拒绝执行", exc_info=True)
            return False

    def _network_device(self, did):
        try:
            d = next((x for x in self._devs if str(x.get("did")) == str(did)), None)
            if d is None:
                return False
            # is_protected 异常/识别失败时按网络设备处理，宁可多确认一次
            try:
                protected = bool(A.is_protected(d))
            except Exception:
                protected = True
            try:
                is_router = A.bucket(d) == "router"
            except Exception:
                is_router = True
            return bool(protected or is_router)
        except Exception:
            return False

    def _ask_network_confirm(self, name, on):
        try:
            if self.win is None:
                return False
            if not self.win.isVisible():
                self._show_window()
                if not self.win.isVisible():
                    return False
            from PySide6.QtWidgets import QMessageBox
            what = "开启" if on else "关闭"
            r = QMessageBox.warning(
                self.win, "网络设备二次确认",
                "这是路由器 / 网关类设备。\n\n"
                "确定要%s「%s」吗？\n"
                "操作可能让全屋网络短暂中断。" % (what, name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            return r == QMessageBox.StandardButton.Yes
        except Exception:
            log.debug("网络设备确认框失败", exc_info=True)
            return False

    def _scene_toggle(self, did, name, key, on):
        """本地场景动作：按 did 直接下发，不能再把 did 当 card 传给 _on_card_toggle。"""
        if not self._has_window():
            log.warning("主窗口已销毁，忽略场景动作")
            return False
        if isinstance(on, str):
            on = on.strip().lower() in ("1", "true", "on", "yes")
        else:
            on = bool(on)
        did, name, key = str(did), str(name or ""), str(key or "on")
        try:
            _dev = next((d for d in (self._devs or [])
                         if str(d.get("did")) == did), None)
            if _dev is None:
                return False
            if not A.is_online(_dev):
                self._toast("%s 当前离线，场景动作已跳过" % (name or "设备"))
                return False
            if key.replace("_", "-").lower() == "on" and self._control_kind(_dev) != "power":
                self._toast("%s 不支持开关，场景动作已跳过" % (name or "设备"))
                return False
        except Exception:
            pass
        if self._network_device(did):
            if not self._ask_network_confirm(name, bool(on)):
                return
        if self._toggle_needs_confirm(did):
            if not self._ask_toggle_confirm(name, bool(on)):
                return
        try:
            self.service.toggle(did, name, key, bool(on))
            return True
        except Exception as e:
            log.exception("场景设备控制失败")
            self._on_error("场景控制失败：%s" % str(e)[:80])
            return False

    def _has_window(self):
        if self.win is None:
            return False
        try:
            self.win.isVisible()
            return True
        except RuntimeError:
            self.win = None
            return False

    def _on_type_toggle(self, did, key, on):
        """类型页开关只带 did/key/on，必须找回卡片或走 dashboard 兜底。"""
        if not self._has_window():
            log.warning("主窗口已销毁，忽略类型页控制")
            return
        did = str(did)
        try:
            card = next((c for c in self.win.page_devices.cards()
                         if str(getattr(c, "did", "")) == did), None)
        except Exception:
            card = None
        if card is not None:
            try:
                res = self._on_card_toggle(card, did, key, on)
                if res is not True:
                    # 取消确认/离线/异常时把类型页开关也恢复
                    try:
                        self.win.page_types.set_device_on(did, not bool(on))
                    except Exception:
                        pass
                return res
            except Exception as e:
                log.exception("类型页卡片控制失败")
                try:
                    self.win.page_types.set_device_on(did, not bool(on))
                except Exception:
                    pass
                self._on_error("控制失败：%s" % str(e)[:80])
                return
        try:
            name = next((str(d.get("name") or did) for d in (self._devs or [])
                         if str(d.get("did")) == did), did)
            if not hasattr(self, "_type_fallback"):
                self._type_fallback = {}
            self._type_fallback[did] = bool(on)
            ok = self._on_dashboard_toggle(did, name, bool(on), confirm=True)
            if ok is not True:
                self._type_fallback.pop(did, None)
                self.win.page_types.set_device_on(did, not bool(on))
        except Exception as e:
            log.exception("类型页控制失败")
            try:
                _fb = getattr(self, "_type_fallback", None) or {}
                _fb.pop(str(did), None)
                self.win.page_types.set_device_on(did, not bool(on))
            except Exception:
                pass
            self._on_error("控制失败：%s" % str(e)[:80])

    def _on_card_toggle(self, card, device_did, key, on, confirm=True,
                        network_ok=False):
        """用户点卡片开关：先弹确认，确认后才真正下发；程序调用可 confirm=False"""
        did = str(device_did or getattr(card, "did", ""))
        if not self._has_window():
            try:
                card.set_on(not bool(on), force=True)
            except Exception:
                pass
            log.warning("主窗口已销毁，忽略控制 %s", did[-6:])
            return False
        try:
            _dev = next((d for d in (self._devs or [])
                         if str(d.get("did")) == did), None)
            _k = str(key).replace("_", "-").lower()
            if _dev is None and not getattr(card, "members", None):
                self._toast("%s 已不在当前设备列表，控制已取消" % (
                    getattr(card, "name", "") or "设备"))
                card.set_on(not bool(on), force=True)
                self._refresh_dashboard_wall()
                return False
            if _dev is not None:
                if not A.is_online(_dev):
                    self._toast("%s 当前离线，控制已取消" % (
                        getattr(card, "name", "") or "设备"))
                    card.set_on(not bool(on), force=True)
                    self._refresh_dashboard_wall()
                    return False
                if (_k == "on" or _k.startswith("on-")) and self._control_kind(_dev) != "power":
                    self._toast("%s 不支持开关控制" % (
                        getattr(card, "name", "") or "设备"))
                    card.set_on(not bool(on), force=True)
                    self._refresh_dashboard_wall()
                    return False
        except Exception:
            pass
        _net = (self._network_device(did)
                or bool(getattr(getattr(card, "caps", None), "is_network", False)))
        if not network_ok and _net:
            if not self._ask_network_confirm(getattr(card, "name", ""), bool(on)):
                try:
                    card.set_on(not bool(on), force=True)
                except Exception:
                    pass
                return False
            network_ok = True
        _did_set = {str(did)}
        try:
            from device_card import GroupCard as _GC
            if isinstance(card, _GC):
                _did_set |= {str(m.get("did")) for m in (card.members or [])}
        except Exception:
            pass
        interactive = bool(confirm) and any(
            self._toggle_needs_confirm(_d) for _d in _did_set if _d)
        if interactive:
            if not self._ask_toggle_confirm(getattr(card, "name", ""), on):
                try:
                    card._intent = None
                    card._user_lock = 0.0
                    card.set_on(not bool(on), force=True)
                    card.update()
                except Exception:
                    pass
                self._refresh_dashboard_wall()
                return False
        try:
            return self._do_card_toggle(card, device_did, key, on,
                                        network_ok=network_ok or _net)
        except Exception as e:
            # 任何同步异常都必须给用户明确结果并回滚，不能静默“点了没反应”
            log.exception("卡片控制失败")
            try:
                for _d in {str(device_did or ""), str(getattr(card, "did", "") or "")}:
                    if _d:
                        self._pending.pop(_d, None)
                card.set_on(not bool(on), force=True)
                card._intent = None
                card._user_lock = 0.0
                card.set_busy(False)
            except Exception:
                pass
            try:
                _k = str(key).replace("_", "-").lower()
                _ck = "on" if _k == "on" else str(key)
                if _k == "on" or (_k.startswith("on-") and _k[3:].isdigit()):
                    self.cache.setdefault(str(did), {})[_ck] = not bool(on)
            except Exception:
                pass
            try:
                self._recent_writes.pop(str(did), None)
            except Exception:
                pass
            try:
                if self._is_master_key(did, key):
                    self.link_bus.intent.emit(str(did), not bool(on))
            except Exception:
                pass
            self._on_error("控制失败：%s" % str(e)[:80])
            return False

    def _do_card_toggle(self, card, device_did, key, on, network_ok=False):
        """卡片开关：联动组只向主设备下发一次，其余成员只同步 UI，避免重复写/把供电开关关掉"""
        if os.environ.get("JIAMI_READONLY") == "1":
            try:
                card.set_on(not bool(on), force=True)
            except Exception:
                pass
            self._toast("只读保护已开启，先到「工具」页关闭")
            return
        from device_card import GroupCard
        # 组内全部设备（主设备 + 绑定开关）
        dids = []
        if isinstance(card, GroupCard):
            dids = [str(card.did)] + [str(m.get("did")) for m in card.members]
        else:
            dids = [str(device_did or card.did)]

        online = {str(x.get("did")): A.is_online(x) for x in self._devs}
        if (not network_ok and any(self._network_device(x) for x in dids)):
            if not self._ask_network_confirm(getattr(card, "name", ""), bool(on)):
                try:
                    card.set_on(not bool(on), force=True)
                    card._intent = None
                    card._user_lock = 0.0
                    card.set_busy(False)
                except Exception:
                    pass
                self._refresh_dashboard_wall()
                return
        try:
            import time as _t
            for _d in dids:
                self._recent_writes[str(_d)] = (str(key or "on"), bool(on), _t.time())
        except Exception:
            pass
        targets = []
        skipped = 0
        for d in dids:
            if not online.get(str(d), False):
                skipped += 1
                continue                      # 离线设备不浪费一次超时
            requested = str(key or "on")
            try:
                # 联动组总开关：每一台都用它自己的真实主开关键，
                # 不能把主设备的 on-2 照抄给成员，否则会点到别的继电器。
                # 单设备卡/类型页/多路开关仍按它们带来的 key 原样下发。
                if isinstance(card, GroupCard):
                    k = self.ctrl.on_key(d)
                elif requested in ("", "on"):
                    k = self.ctrl.on_key(d)
                else:
                    k = requested
            except Exception:
                k = None if (isinstance(card, GroupCard) or requested in ("", "on")) else requested
            if not k:
                skipped += 1
                log.warning("跳过没有真实开关键的设备 %s", str(d)[-6:])
                continue
            targets.append((str(d), str(k)))
        if not targets:
            try:
                card.set_on(not bool(on), force=True)
            except Exception:
                pass
            self._on_action_failed("", getattr(card, "name", "设备"), "设备离线")
            return False
        # 联动组只选一台真正下发：优先主设备，其次任一在线成员
        if len(targets) > 1:
            # 优先真正执行负载的灯/空调，避免把给网关/灯具供电的开关关掉
            _bucket = {str(d.get("did")): A.bucket(d) for d in self._devs}
            _load = next((t for t in targets
                          if _bucket.get(t[0]) in ("light", "ac")), None)
            _primary = _load or next((t for t in targets if t[0] == str(card.did)),
                                     targets[0])
            log.info("联动组只下发主设备 %s，其余 %d 台仅同步 UI",
                     str(_primary[0])[-6:], len(targets) - 1)
            targets = [_primary]

        # 没真正下发的成员不能留下“刚写过”的记录，否则轮询值会被无谓忽略
        _sent_ids = {str(t[0]) for t in targets}
        for _d in dids:
            if str(_d) not in _sent_ids:
                self._recent_writes.pop(str(_d), None)
        # 记录每台目标真正使用的属性键（组内备用成员可能不是主键）
        try:
            import time as _t2
            for _d, _k in targets:
                self._recent_writes[str(_d)] = (str(_k), bool(on), _t2.time())
        except Exception:
            pass
        # 立刻反馈（整组一起变），并锁住 20 秒防止慢设备把状态刷回去
        try:
            if isinstance(card, GroupCard):
                card.set_group(bool(on))
                card.lock(90.0, bool(on))
            else:
                card.set_on(bool(on), force=True)
                card.lock(20.0, bool(on))
            # 控制后的本地缓存也要立刻对齐，否则总览/挂件/联动组会显示旧状态
            # 只更新真正下发的目标，离线/没有真实开关的成员不能假装已切换。
            for _d, _k in targets:
                _c = self.cache.setdefault(str(_d), {})
                _c[str(_k)] = bool(on)
                _c["on"] = bool(on)
        except Exception:
            pass
        card.set_busy(True)

        # 联动组（自动同步的那套）也通知一声；分键不能冒充主开关
        try:
            if self._is_master_key(card.did, key):
                self.link_bus.intent.emit(str(card.did), bool(on))
        except Exception:
            pass

        log.info("组下发: 目标=%d 跳过离线=%d (%s)", len(targets), skipped,
                 ",".join(t[0][-4:] for t in targets))
        if len(targets) == 1:
            d, k = targets[0]
            self._pending[d] = (card, bool(on), k)
            self.service.toggle(d, card.name, k, bool(on))
            return True

        # 多设备：一次性循环下发
        name = card.name
        def work():
            ok = 0
            for d, k in targets:
                try:
                    if self.ctrl.set(d, k, bool(on)):
                        ok += 1
                except Exception as e:
                    log.warning("组内下发失败 %s: %s", str(d)[-6:], e)
            return (ok, len(targets))

        def done(res):
            ok, total = res if isinstance(res, tuple) else (res, len(targets))
            card.set_busy(False)
            text = ("已%s %d/%d 台" % ("打开" if on else "关闭", ok, total))
            self._on_action_done("", name, text)

        def failed(msg):
            card.set_busy(False)
            self._on_action_failed("", name, msg)

        self.service._submit(work, done, failed, timeout=12.0)

    def _on_slider_busy(self, did, busy):
        """滑块拖动期间标记占用：后台刷新跳过该设备"""
        did = str(did)
        if busy:
            self._slider_busy.add(did)
        else:
            self._slider_busy.discard(did)

    def _on_slider_commit(self, card, key, value):
        """滑块松手才下发，避免拖动过程中疯狂写指令"""
        if not self._has_window():
            try:
                card.set_busy(False)
            except Exception:
                pass
            return
        did = str(card.did)
        name = card.name
        try:
            _old = (self.cache.get(did) or {}).get(str(key))
        except Exception:
            _old = None
        try:
            _sdev = next((d for d in (self._devs or [])
                          if str(d.get("did")) == did), None)
            if _sdev is None:
                self._toast("%s 已不在当前设备列表，控制已取消" % (name or "设备"))
                try:
                    if _old is not None:
                        card.set_values({str(key): _old})
                    card.set_busy(False)
                except Exception:
                    pass
                return False
            if not A.is_online(_sdev):
                self._toast("%s 当前离线，控制已取消" % (name or "设备"))
                try:
                    if _old is not None:
                        card.set_values({str(key): _old})
                    card.set_busy(False)
                except Exception:
                    pass
                return False
        except Exception:
            pass
        if (str(key).replace("_", "-") in ("target-position", "position")
                and self._toggle_needs_confirm(did)):
            if not self._ask_toggle_confirm(name, int(value) > 0):
                try:
                    card.set_values({str(key): _old})
                    card.set_busy(False)
                except Exception:
                    pass
                return
        try:
            self.cache.setdefault(did, {})[str(key)] = int(value)
        except Exception:
            pass
        try:
            import time as _t
            self._recent_writes[did] = (str(key), int(value), _t.time())
        except Exception:
            pass

        def work():
            with self.service.lock:
                return self.ctrl.set(did, key, int(value))

        def failed_slider(m):
            # 失败时把滑块和缓存恢复到下发前的值，别让界面假装成功
            if _old is not None:
                try:
                    self.cache.setdefault(did, {})[str(key)] = _old
                    card.set_values({str(key): _old})
                except Exception:
                    pass
            try:
                self._recent_writes.pop(str(did), None)
            except Exception:
                pass
            self._on_action_failed(did, name, m)
        self.service._submit(work,
                             lambda ok: self._on_action_done(did, name, "已设置"),
                             failed_slider,
                             timeout=10.0)

    def _ensure_mask(self):
        """半透明遮罩：抽屉打开时盖住主窗，点击即关"""
        if getattr(self, "_mask", None) is None and self.win is not None:
            from drawer import MaskOverlay
            self._mask = MaskOverlay(self.win)
            self._mask.clicked.connect(self._close_drawer)
            self._mask.hide()
        return self._mask

    def _close_drawer(self):
        d = getattr(self, "_drawer", None)
        if d is not None:
            try:
                d.close_drawer()
            except Exception:
                pass
            self._drawer = None

    def _on_local_scene_saved(self, item):
        try:
            self._toast("已保存场景：%s" % (item.get("name") or ""))
            self._on_smart(self._scenes or [])
            if self.win:
                self.win.switchTo(self.win.page_smart)
        except Exception:
            log.exception("刷新本地场景失败")

    def _on_build_create(self):
        self._toast("创建流程正在接入米家场景接口，当前版本先看数据面板")

    def _update_build_devices(self):
        try:
            page = getattr(self.win, "page_build", None)
            if page is None:
                return
            import device_catalog as _DC
            CONTROL = {"light", "ac", "switch", "plug", "curtain", "fan"}
            items = []
            import device_spec as _S
            for d in self._devs:
                try:
                    _cat, bucket, _ic = _DC.match(str(d.get("model") or ""),
                                                  str(d.get("spec_type") or ""))
                except Exception:
                    continue
                if bucket not in CONTROL:
                    continue
                try:
                    caps = _S.safe_parse(d)
                    capinfo = {"brightness": bool(caps.brightness),
                               "color_temp": bool(caps.color_temp),
                               "target_temp": bool(caps.target_temp),
                               "position": bool(caps.target_position)}
                except Exception:
                    capinfo = {}
                items.append((str(d.get("did")), str(d.get("name") or "设备"), capinfo))
            page.set_devices(items)
        except Exception:
            log.debug("新建设备下拉刷新失败", exc_info=True)




    def _refresh_dashboard_wall(self):
        try:
            wall = self.win.page_dashboard.wall
            # set_devices 有签名去重；取消时墙内已被本地翻转，必须强制重放
            wall._sig = None
            wall.set_devices(self._dashboard_controls())
        except Exception:
            pass

    def _control_kind(self, dev):
        """原始 _devs 没有 control 时，从设备模型/cache 能力解析。"""
        if not isinstance(dev, dict):
            return "none"
        c = str(dev.get("control") or "").strip().lower()
        if c in ("power", "position"):
            return c
        try:
            import device_spec as _DS
            props = dict(self.cache.get(str(dev.get("did") or "")) or {})
            caps = _DS.safe_parse(dev, props)
            if getattr(caps, "target_position", None):
                return "position"
            if any((getattr(caps, "has_power", None),
                    getattr(caps, "brightness", None),
                    getattr(caps, "color_temp", None),
                    getattr(caps, "target_temp", None),
                    getattr(caps, "fan", None))):
                return "power"
        except Exception:
            pass
        # 能力表拿不到时按模型兜底，避免空调/灯被误判成 none。
        low = (str(dev.get("model") or "") + " " +
               str(dev.get("spec_type") or "")).lower()
        if any(k in low for k in ("sensor", "magnet", "motion", "button",
                                  "thermometer", "hygro")):
            return "none"
        if "curtain" in low or "window" in low:
            return "position"
        if any(k in low for k in ("light", "lamp", "plug", "switch",
                                  "aircondition", "air-condition", "heater",
                                  "fan", "purifier", "humidifier", "cooker",
                                  "kettle", "washer", "dryer", "vacuum")):
            return "power"
        return "none"

    @staticmethod
    def _filter_live_targets(targets, devices):
        have = {str(d.get("did")) for d in (devices or []) if isinstance(d, dict)}
        kept = [str(t) for t in (targets or []) if str(t) in have]
        missed = [str(t) for t in (targets or []) if str(t) not in have]
        return kept, missed

    def _on_dashboard_toggle(self, did, name, on, confirm=True):
        try:
            if not any(str(d.get("did")) == str(did)
                       for d in (self._devs or [])):
                self._toast("设备不在当前列表，控制已取消")
                return False
        except Exception:
            pass
        try:
            _dev = next((d for d in (self._devs or [])
                         if str(d.get("did")) == str(did)), None)
            if _dev is not None and not A.is_online(_dev):
                self._toast("%s 当前离线，控制已取消" % (name or "设备"))
                try:
                    self._refresh_dashboard_wall()
                except Exception:
                    pass
                return False
            if _dev is not None and self._control_kind(_dev) != "power":
                self._toast("%s 不支持开关控制" % (name or "设备"))
                try:
                    self._refresh_dashboard_wall()
                except Exception:
                    pass
                return False
            if _dev is None:
                try:
                    _ci = next((x for x in self._widget_catalog()[0]
                                if str(x.get("key")) == str(did)), None)
                    if (_ci is not None
                            and str(_ci.get("control") or "none") != "power"):
                        self._toast("%s 不支持开关控制" % (name or "设备"))
                        return False
                except Exception:
                    pass
        except Exception:
            pass
        if not self._has_window():
            log.warning("主窗口已销毁，忽略设备墙控制")
            return False
        if os.environ.get("JIAMI_READONLY") == "1":
            try:
                self._refresh_dashboard_wall()
            except Exception:
                pass
            self._toast("只读保护已开启，先到「工具」页关闭")
            return False
        try:
            did = str(did)
            if self._network_device(did) and not self._ask_network_confirm(name, bool(on)):
                try:
                    self._refresh_dashboard_wall()
                except Exception:
                    pass
                return False
            members = None
            for g in (self.link_groups or []):
                gs = [str(x) for x in g]
                if did in gs:
                    members = gs
                    break
            targets = members or [did]
            targets, _missing_targets = self._filter_live_targets(
                targets, self._devs)
            if not targets:
                self._toast("联动组里的设备已不在列表，控制已取消")
                try:
                    self._refresh_dashboard_wall()
                except Exception:
                    pass
                return False
            if (not self._network_device(did)
                    and any(self._network_device(m) for m in targets)
                    and not self._ask_network_confirm(name, bool(on))):
                self._refresh_dashboard_wall()
                return False
            if confirm and any(self._toggle_needs_confirm(m) for m in targets):
                if not self._ask_toggle_confirm(name, on):
                    self._refresh_dashboard_wall()
                    return False
                confirm = False
            # 有联动组大卡时只交给这一张卡：组内只下发主设备，
            # 不能再对成员逐个 service.toggle，否则可能把供电开关关掉。
            try:
                from device_card import GroupCard as _GC
                _target_set = {str(x) for x in targets}
                _gc = next((c for c in self.win.page_devices.cards()
                            if isinstance(c, _GC) and str(c.did) in _target_set), None)
            except Exception:
                _gc = None
            if _gc is not None:
                _r = self._on_card_toggle(_gc, _gc.did, "on", on,
                                          confirm=False, network_ok=True)
                try:
                    self._refresh_dashboard_wall()
                except Exception:
                    pass
                return _r is True

            # 只对“真的可能下发”的目标做乐观缓存：
            # 离线、无真实开关、没有卡片的设备不先假装已切换。
            _online = {str(d.get("did")): A.is_online(d) for d in self._devs}
            _ui_targets = []
            for m in targets:
                _card = next((c for c in self.win.page_devices.cards()
                              if str(getattr(c, "did", "")) == m), None)
                try:
                    _k = self.ctrl.on_key(m)
                except Exception:
                    _k = None
                if _k and _online.get(str(m), False):
                    _ui_targets.append(m)
            # 记录乐观写入前的旧值，取消/失败时恢复
            _old_on = {}
            for m in _ui_targets:
                try:
                    _old_on[str(m)] = (self.cache.get(str(m)) or {}).get("on")
                except Exception:
                    _old_on[str(m)] = None
            # 先本地生效：墙、卡片、缓存立刻变，不等刷新
            try:
                import time as _t
                for m in _ui_targets:
                    self.cache.setdefault(str(m), {})["on"] = bool(on)
                    self._recent_writes[str(m)] = ("on", bool(on), _t.time())
                try:
                    self._refresh_dashboard_wall()
                except Exception:
                    pass
            except Exception:
                pass
            for m in targets:
                card = next((c for c in self.win.page_devices.cards()
                             if str(getattr(c, "did", "")) == m), None)
                if card is not None:
                    _r = self._on_card_toggle(card, m, "on", on, confirm=False,
                                              network_ok=True)
                    if _r is not True:
                        for _m in targets:
                            _ov = _old_on.get(str(_m))
                            if _ov is not None:
                                self.cache.setdefault(str(_m), {})["on"] = _ov
                            else:
                                self.cache.setdefault(str(_m), {}).pop("on", None)
                            try:
                                self._recent_writes.pop(str(_m), None)
                                self.link_bus.intent.emit(str(_m), not bool(on))
                            except Exception:
                                pass
                        try:
                            self._refresh_dashboard_wall()
                        except Exception:
                            pass
                        return False
                else:
                    name = next((str(d.get("name") or m) for d in self._devs
                                 if str(d.get("did")) == m), m)
                    try:
                        k = self.ctrl.on_key(m)
                    except Exception:
                        k = None
                    if not k:
                        _ov = _old_on.get(str(m))
                        if _ov is not None:
                            self.cache.setdefault(str(m), {})["on"] = _ov
                        else:
                            self.cache.setdefault(str(m), {}).pop("on", None)
                        log.warning("跳过没有真实开关键的设备 %s", str(m)[-6:])
                        continue
                    if not hasattr(self, "_dashboard_fallback"):
                        self._dashboard_fallback = {}
                    self._dashboard_fallback[str(m)] = (_old_on.get(str(m)), bool(on))
                    self.service.toggle(m, name, k, on)
            return True
        except Exception as e:
            log.exception("仪表盘设备开关失败")
            # 同步异常也不能留下乐观缓存
            try:
                _df = getattr(self, "_dashboard_fallback", None) or {}
                for _did, _entry in list(_df.items()):
                    _old, _desired = (_entry if isinstance(_entry, tuple) else (_entry, None))
                    if _old is not None:
                        self.cache.setdefault(str(_did), {})["on"] = _old
                    else:
                        self.cache.setdefault(str(_did), {}).pop("on", None)
                    _df.pop(str(_did), None)
                    if _desired is not None:
                        try:
                            self.link_bus.intent.emit(str(_did), not bool(_desired))
                        except Exception:
                            pass
                    try:
                        _tf = getattr(self, "_type_fallback", None) or {}
                        _want = _tf.pop(str(_did), None)
                        if _want is not None:
                            self.win.page_types.set_device_on(_did, not bool(_want))
                    except Exception:
                        pass
                self._refresh_dashboard_wall()
            except Exception:
                pass
            self._on_error("控制失败：%s" % str(e)[:80])

    def _on_dash_open(self, target):
        try:
            target = str(target)
            if target == "scenes":
                self.win.switchTo(self.win.page_smart)
                return
            if target == "rooms":
                self.win.switchTo(self.win.page_rooms)
                return
            self.win.switchTo(self.win.page_devices)
            page = self.win.page_devices
            try:
                page.online_only.setChecked(False)
            except Exception:
                pass
            if target in ("devices", "sensors", "online"):
                # 从总览任何入口进设备页都回到"全部设备"，不继承房间/分类筛选
                self._room_chip = ""
                self._room_filter = None
                self._room_name = ""
                self._kind_filter = None
                self._kind_dids = None
                self._type_filter = None
                try:
                    page.set_room_chip("")
                except Exception:
                    pass
            if target == "sensors":
                page.set_bucket_chip("sensor")
                self._on_bucket_filter("sensor", apply=False)
            elif target == "online":
                page.set_bucket_chip("")
                self._on_bucket_filter("", apply=False)
                try:
                    page.online_only.setChecked(True)
                except Exception:
                    pass
            else:
                self._type_filter = None
                page.set_bucket_chip("")
                self._on_bucket_filter("", apply=False)
            self._apply_view()      # 入口切换只重建一次，避免连续闪两下
        except Exception:
            log.exception("总览卡片跳转失败")

    def _open_power_detail(self):
        try:
            from power_detail import PowerDetail
            from device_catalog import match as _match
            by_did = {str(d.get("did")): d for d in self._devs}
            items = []
            total_w = 0.0
            total_e = 0.0
            for did, vals in (self.cache or {}).items():
                if not isinstance(vals, dict):
                    continue
                w = vals.get("watt")
                e = vals.get("energy")
                if w is None and e is None:
                    continue
                dev = by_did.get(str(did)) or {}
                items.append({"name": str(dev.get("name") or "设备"),
                              "watt": float(w or 0), "energy": e})
                total_w += float(w or 0)
                if e is not None:
                    total_e += float(e)
            items.sort(key=lambda x: -float(x.get("watt") or 0))
            dlg = PowerDetail(items, total_w or None, total_e or None, self.win)
            dlg.exec()
        except Exception:
            log.exception("功率明细打开失败")

    def _dashboard_controls(self):
        """所有可控设备：给仪表盘设备墙"""
        import device_catalog as _DC
        def _b(v):
            if isinstance(v, str):
                return v.strip().lower() in ("1", "true", "on", "yes")
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return v == 1
            if isinstance(v, (dict, list, tuple, set)):
                return False
            return bool(v)
        CONTROL = {"light", "ac", "switch", "plug", "curtain", "fan"}
        by_did = {str(d.get("did")): d for d in self._devs}
        groups = [[str(x) for x in g] for g in (self.link_groups or [])]
        did2group = {}
        for gi, g in enumerate(groups):
            for m in g:
                did2group[m] = gi
        out, done = [], set()
        for d in self._devs:
            try:
                _cat, bucket, _ic = _DC.match(str(d.get("model") or ""),
                                              str(d.get("spec_type") or ""))
            except Exception:
                continue
            did = str(d.get("did"))
            # 总览设备墙提供的是开关按钮；没有真实开关键的设备宁可不上墙，
            # 也不要点下去才发现不支持。温度/亮度等只读能力留给设备页。
            try:
                import device_spec as _S
                _caps = _S.safe_parse(d, self.cache.get(did) or {})
            except Exception:
                continue
            if not (_caps.has_power or _caps.brightness or _caps.color_temp
                    or _caps.target_temp or _caps.target_position or _caps.fan):
                continue
            _control = "power" if _caps.has_power else "none"
            gi = did2group.get(did)
            if gi is not None:
                if gi in done:
                    continue
                done.add(gi)
                members = [m for m in groups[gi] if m in by_did]
                main = members[0] if members else did
                main_dev = by_did.get(main) or d
                main_vals = self.cache.get(main) or {}
                if "on" in main_vals:
                    on = _b(main_vals.get("on"))
                else:
                    on = any(_b((self.cache.get(m) or {}).get("on")) for m in members)
                online = any(A.is_online(by_did.get(m) or {}) for m in members)
                out.append({"did": main,
                            "name": str(main_dev.get("name") or "联动组") + " · 联动",
                            "on": on, "online": online,
                            "control": "power",
                            "members": members})
                continue
            vals = self.cache.get(did) or {}
            out.append({"did": did,
                        "name": str(d.get("name") or "设备"),
                        "on": _b(vals.get("on")),
                        "control": _control,
                        "online": A.is_online(d)})
        out.sort(key=lambda x: (not x["online"], x["name"]))
        return out

    def _dashboard_breakdown(self, values):
        """按设备拆出温湿度/功率明细，让总览能看出「哪台是哪台」"""
        import device_catalog as _DC
        by_did = {str(d.get("did")): d for d in self._devs}
        sensors, tops = [], []
        for did, vals in (values or {}).items():
            if not isinstance(vals, dict):
                continue
            dev = by_did.get(str(did)) or {}
            name = str(dev.get("name") or "设备")
            try:
                _cat, bucket, _ic = _DC.match(str(dev.get("model") or ""),
                                              str(dev.get("spec_type") or ""))
            except Exception:
                bucket = ""
            t = vals.get("temp")
            hu = vals.get("hum")
            if bucket == "sensor" and (t is not None or hu is not None):
                sensors.append({"name": name, "temp": t, "hum": hu})
            w = vals.get("watt")
            if w is not None:
                try:
                    tops.append({"name": name, "watt": float(w)})
                except Exception:
                    pass
        sensors.sort(key=lambda x: str(x.get("name")))
        tops.sort(key=lambda x: -float(x.get("watt") or 0))
        return sensors, tops

    def _push_dashboard(self, values):
        """用这次推送的值刷新仪表盘（不依赖缓存）"""
        page = getattr(self.win, "page_dashboard", None) if self.win else None
        if page is None:
            return
        temps, hums, watts, energies = [], [], [], []
        for _did, vals in (values or {}).items():
            try:
                if vals.get("temp") is not None:
                    temps.append(float(vals["temp"]))
                if vals.get("hum") is not None:
                    hums.append(float(vals["hum"]))
                if vals.get("watt") is not None:
                    watts.append(float(vals["watt"]))
                if vals.get("energy") is not None:
                    energies.append(float(vals["energy"]))
            except Exception:
                continue
        online = sum(1 for d in self._devs if A.is_online(d))
        scene_n = len(getattr(self, "_scenes", []) or [])
        try:
            import scene_store
            scene_n += len(scene_store.all_scenes())
        except Exception:
            pass
        sensors, tops = self._dashboard_breakdown(self.cache)
        _all_nodes = []
        try:
            import device_spec as _S
            for _d in (self._devs or []):
                _did = str(_d.get("did") or "")
                if not _did:
                    continue
                _v = self.cache.get(_did) or {}
                _all_nodes.append({
                    "did": _did,
                    "name": str(_d.get("name") or _S.zh_name_of(_d) or "设备")[:28],
                    "online": bool(A.is_online(_d)),
                    "on": _S.as_bool(_v.get("on")),
                    "kind": str(A.bucket(_d) or "device"),
                    "temp": _v.get("temp"), "hum": _v.get("hum"),
                    "watt": _v.get("watt"),
                    "battery": _v.get("battery"),
                    "brightness": _v.get("brightness"),
                    "position": _v.get("position"),
                })
        except Exception:
            log.debug("观测节点构建失败", exc_info=True)
        _tv = [float(x["temp"]) for x in sensors if x.get("temp") is not None]
        _hv = [float(x["hum"]) for x in sensors if x.get("hum") is not None]
        page.set_data(
            devices=len(self._devs), online=online,
            temp=(sum(_tv) / len(_tv)) if _tv else None,
            hum=(sum(_hv) / len(_hv)) if _hv else None,
            watt=(sum(watts)) if watts else None,
            energy=(sum(energies)) if energies else None,
            scenes=self._real_scene_count(),
            rooms=int(getattr(self, "_rooms_count", 0)),
            sensors=sensors, top=tops,
            controllable=self._dashboard_controls(),
            all_devices=_all_nodes,
            scene_names=self._obs_scene_names(),
            group_count=len(self.link_groups or []),
            obs_extra=self._obs_extra(_all_nodes),
        )

    def _obs_scene_names(self):
        """云端场景 + 本地场景，按名字去重，供观测终端显示真实场景名。"""
        out, seen = [], set()

        def _add(nm):
            nm = str(nm or "场景")
            if nm not in seen:
                seen.add(nm)
                out.append(nm)

        try:
            for sc in (getattr(self, "_scenes", []) or []):
                _add(sc.get("name") if isinstance(sc, dict) else sc)
        except Exception:
            pass
        try:
            import scene_store
            for it in scene_store.all_scenes():
                if isinstance(it, dict):
                    _add(it.get("name"))
        except Exception:
            pass
        return out

    def _real_scene_count(self):
        """真实场景数：排除“示例”演示场景，与场景页/观测终端一致。"""
        names = self._obs_scene_names()
        if names:
            return sum(1 for n in names if not str(n).startswith("示例"))
        n = len(getattr(self, "_scenes", []) or [])
        try:
            import scene_store
            n += len(scene_store.all_scenes())
        except Exception:
            pass
        return n

    def _obs_extra(self, nodes=None):
        """观测终端扩展遥测：设备类型分布、房间矩阵、告警、联动与定时摘要。"""
        try:
            _labels = {
                "light": "灯", "ac": "空调", "switch": "开关", "plug": "插座",
                "curtain": "窗帘", "camera": "摄像头", "sensor": "传感器",
                "router": "路由/网关", "lock": "门锁", "speaker": "音箱",
                "watch": "手表", "scale": "体脂秤", "peephole": "猫眼",
                "box": "其他", "other": "其他",
            }
            _types = {}
            _rooms = {}
            _cache = self.cache or {}
            _rmap = getattr(self, "_room_map", {}) or {}
            for _d in (self._devs or []):
                _did = str(_d.get("did") or "")
                if not _did:
                    continue
                try:
                    _b = str(A.bucket(_d) or "other")
                except Exception:
                    _b = "other"
                _t = _types.setdefault(
                    _b, {"key": _b, "label": _labels.get(_b, _b),
                         "count": 0, "online": 0})
                _t["count"] += 1
                _on = bool(A.is_online(_d))
                if _on:
                    _t["online"] += 1
                _rn = str(_rmap.get(_did)
                          or _d.get("_room") or _d.get("room") or "未分组")
                _r = _rooms.setdefault(
                    _rn, {"name": _rn, "count": 0, "online": 0, "watt": 0.0})
                _r["count"] += 1
                if _on:
                    _r["online"] += 1
                try:
                    _w = (_cache.get(_did) or {}).get("watt")
                    if _w is not None:
                        _r["watt"] += float(_w)
                except Exception:
                    pass
            _alerts = []
            for _n in (nodes or []):
                if not isinstance(_n, dict):
                    continue
                _nm = str(_n.get("name") or "设备")[:18]
                if not _n.get("online"):
                    _alerts.append({"name": _nm, "reason": "离线", "level": "bad"})
                    continue
                try:
                    _bat = _n.get("battery")
                    if _bat is not None and 0 <= float(_bat) < 20:
                        _alerts.append({"name": _nm,
                                        "reason": "电量 %d%%" % int(float(_bat)),
                                        "level": "warn"})
                except Exception:
                    pass
            _names = {str(_d.get("did") or ""):
                      str(_d.get("name") or "设备") for _d in (self._devs or [])}
            _links = []
            for _g in (getattr(self, "link_groups", []) or []):
                _parts = []
                _seen_dids = []
                for _x in (_g or []):
                    _did = str(_x).split("|", 1)[0]
                    if _did and _did not in _seen_dids:
                        _seen_dids.append(_did)
                    _nm = _names.get(_did, "")
                    if _nm and _nm not in _parts:
                        _parts.append(_nm)
                if _seen_dids:
                    _links.append({"name": _parts[0] if _parts else "联动组",
                                   "count": len(_seen_dids),
                                   "members": _parts[:5]})
            try:
                _sched = list((A.load_cfg().get("schedules") or []))
            except Exception:
                _sched = []
            try:
                _next = str(self._next_schedule_text() or "")
            except Exception:
                _next = ""
            return {
                "type_stats": sorted(_types.values(),
                                     key=lambda x: (-x["count"], x["label"])),
                "room_stats": sorted(_rooms.values(),
                                     key=lambda x: (-x["count"], x["name"]))[:10],
                "alerts": _alerts[:12],
                "links": _links[:8],
                "schedule_count": len(_sched),
                "schedule_next": _next,
                "updated_at": int(__import__("time").time()),
            }
        except Exception:
            log.debug("观测扩展遥测构建失败", exc_info=True)
            return {}

    def _update_dashboard(self):
        try:
            now = __import__("time").time()
            if now - getattr(self, "_tools_dirty", 0) > 8:
                self._tools_dirty = now
                self._update_tools()
            if (self.widget is not None and self.widget.isVisible()
                    and now - self._widget_dirty > 4):
                self._widget_dirty = now
                self._refresh_widget()
        except Exception:
            pass
        page = getattr(self.win, "page_dashboard", None) if self.win else None
        if page is None:
            return
        temps, hums, watts, energies = [], [], [], []
        for did, vals in (self.cache or {}).items():
            try:
                if vals.get("temp") is not None:
                    temps.append(float(vals["temp"]))
                if vals.get("hum") is not None:
                    hums.append(float(vals["hum"]))
                if vals.get("watt") is not None:
                    watts.append(float(vals["watt"]))
                if vals.get("energy") is not None:
                    energies.append(float(vals["energy"]))
            except Exception:
                continue
        online = sum(1 for d in self._devs if A.is_online(d))
        sensors, tops = self._dashboard_breakdown(self.cache)
        _all_nodes = []
        try:
            import device_spec as _S
            for _d in (self._devs or []):
                _did = str(_d.get("did") or "")
                if not _did:
                    continue
                _v = self.cache.get(_did) or {}
                _all_nodes.append({
                    "did": _did,
                    "name": str(_d.get("name") or _S.zh_name_of(_d) or "设备")[:28],
                    "online": bool(A.is_online(_d)),
                    "on": _S.as_bool(_v.get("on")),
                    "kind": str(A.bucket(_d) or "device"),
                    "temp": _v.get("temp"), "hum": _v.get("hum"),
                    "watt": _v.get("watt"),
                    "battery": _v.get("battery"),
                    "brightness": _v.get("brightness"),
                    "position": _v.get("position"),
                })
        except Exception:
            log.debug("观测节点构建失败", exc_info=True)
        _tv = [float(x["temp"]) for x in sensors if x.get("temp") is not None]
        _hv = [float(x["hum"]) for x in sensors if x.get("hum") is not None]
        page.set_data(
            devices=len(self._devs), online=online,
            temp=(sum(_tv) / len(_tv)) if _tv else None,
            hum=(sum(_hv) / len(_hv)) if _hv else None,
            watt=(sum(watts)) if watts else None,
            energy=(sum(energies)) if energies else None,
            scenes=self._real_scene_count(),
            rooms=int(getattr(self, "_rooms_count", 0)),
            sensors=sensors, top=tops,
            controllable=self._dashboard_controls(),
            all_devices=_all_nodes,
            scene_names=self._obs_scene_names(),
            group_count=len(self.link_groups or []),
            obs_extra=self._obs_extra(_all_nodes),
        )

    def _update_build_stats(self):
        try:
            page = getattr(self.win, "page_build", None)
            if page is None:
                return
            online = sum(1 for d in self._devs if A.is_online(d))
            self._update_build_devices()
            page.set_stats(len(self._devs), online,
                           len(getattr(self, "_scenes", []) or []),
                           int(getattr(self, "_rooms_count", 0)))
        except Exception:
            log.debug("新建场景页数据刷新失败", exc_info=True)

    def _open_by_did(self, did, force_device=False):
        try:
            from device_card import GroupCard as _GroupCard
            for c in self.win.page_devices.cards():
                if str(c.did) != str(did):
                    continue
                # 联动组“打开主设备控制”要打开真实设备面板，不能再次打开组面板
                if force_device and isinstance(c, _GroupCard):
                    continue
                self._on_open(c)
                return
            # 主设备被联动组替换后没有独立 DeviceCard；临时造一张卡，
            # 复用统一 _on_open 的真实能力重解析，保证亮度/色温/温度面板可打开。
            from device_card import DeviceCard
            d = next((x for x in (self._devs or [])
                      if str(x.get("did")) == str(did)), None)
            if d:
                c = DeviceCard(d, values=self.cache.get(str(did)) or {})
                self._on_open(c)
                return
        except Exception:
            log.exception("按 did 打开失败")

    def _on_open(self, card):
        """统一步骤：先关旧抽屉 → 用缓存 0 秒渲染新抽屉 → 后台补真实值"""
        self._close_drawer()
        self._close_all_popups()
        self._ensure_mask()

        kind = card.kind
        did = str(card.did)
        self._hide_loading()
        # 离线设备不弹控制面板：控制必然失败，别让用户以为能用
        if not bool(getattr(card, "_online", False)):
            self._toast(f"{card.name} 当前离线，请先给设备通电/联网")
            return
        # 联动组是复合设备：永远可以点开看成员，不受单设备能力判定影响
        try:
            from device_card import GroupCard
            if isinstance(card, GroupCard):
                from drawer import SlideDrawer
                from control_body import GroupBody
                cached0 = self.cache.setdefault(str(did), {})
                d = SlideDrawer(self.win, card.name,
                                lambda parent: GroupBody(parent, card, self.ctrl,
                                                         cached0, self.service.lock,
                                                         self.service.refresh,
                                                         open_main=lambda _d: self._open_by_did(_d, force_device=True)),
                                width=400, mask=self._mask, subtitle="联动组")
                d._card_did = did
                d.closed.connect(lambda _d=d: self._on_drawer_closed(_d))
                self._drawer = d
                d.open_drawer()
                return
        except Exception:
            log.exception("联动组面板打开失败")

        # 卡片缓存里的 caps 可能只由首屏 values 推导，缺少 target-temperature 等
        # 未同步属性；打开面板时用真实 prop_list 再解析一次，避免空调被当成
        # “只有电源+风速”的 SimpleBody，丢掉温控/模式 UI。
        try:
            import device_spec as _S2
            _pl = self.ctrl.dev(did).prop_list or {}
            _actual = _S2.safe_parse(getattr(card, "d", {}) or {},
                                     _pl or None)
            if _actual is not None:
                card.caps = _actual
                card._online = bool(_actual.online)
                if _actual.power_keys:
                    card._on_key = _actual.power_keys[0]
        except Exception:
            log.debug("打开面板时重解析真实能力失败 %s", did, exc_info=True)

        # 点击分流（来自 device_spec 的能力判定）
        try:
            action = getattr(card, "caps", None) and card.caps.click_action
        except Exception:
            action = None
        # 摄像头：始终走占位面板（可配置地址），不要落到只读详情
        try:
            if getattr(card, "caps", None) is not None and card.caps.is_camera:
                from camera_panel import CameraPanel
                CameraPanel(self.win, card, A.load_cfg()).exec()
                return
        except Exception:
            log.exception("摄像头面板打开失败")
        if action == "none":            # 纯开关设备：卡片背景不弹窗
            return
        if action == "info":            # 只读设备：打开数据详情抽屉
            from drawer import SlideDrawer
            from control_body import DetailBody
            cached = dict(self.cache.get(did) or {})
            if card.vals:
                for k in ("temp", "hum", "watt", "energy", "battery", "lock_state"):
                    if k in card.vals:
                        cached.setdefault(k, card.vals[k])
            factory = lambda parent: DetailBody(parent, card, self.ctrl, cached,
                                                self.service.lock, self.service.refresh)
            d = SlideDrawer(self.win, card.name, factory, width=380,
                            mask=self._mask, subtitle="设备信息")
            d._card_did = did
            d.closed.connect(lambda _d=d: self._on_drawer_closed(_d))
            self._drawer = d
            d.open_drawer()
            return

        if getattr(card, "_protected", False):
            self._toast(f"{card.name} 为路由器/网关供电，已锁定：关闭会导致断网")
            return

        cached = self.cache.setdefault(str(did), {})
        # 卡片自身已知的状态也塞进缓存，保证首屏不缺数据
        for k in ("on", "temp", "brightness", "color_temp", "watt", "energy"):
            if k in cached:
                continue
        if card.vals:
            if "temp" in card.vals:
                cached.setdefault("temp", card.vals["temp"])
            if "hum" in card.vals:
                cached.setdefault("hum", card.vals["hum"])

        # 摄像头 / 猫眼：专属面板（占位 + 可配置 RTSP）
        if kind in ("camera", "peephole"):
            try:
                from camera_panel import CameraPanel
                CameraPanel(self.win, card, A.load_cfg()).exec()
            except Exception:
                log.exception("摄像头面板打开失败")
                self._toast("摄像头面板打开失败")
            return

        from drawer import SlideDrawer
        from control_body import AcBody, LightBody, SimpleBody, GroupBody, CurtainBody
        from device_card import GroupCard
        if isinstance(card, GroupCard):
            factory = lambda parent: GroupBody(parent, card, self.ctrl, cached,
                                               self.service.lock, self.service.refresh,
                                               open_main=lambda _d: self._open_by_did(_d, force_device=True))
            d = SlideDrawer(self.win, card.name, factory, width=400,
                            mask=self._mask, subtitle="联动组")
            d._card_did = did
            d.closed.connect(lambda _d=d: self._on_drawer_closed(_d))
            self._drawer = d
            d.open_drawer()
            return

        # 面板一律按"能力"选，不看品类（浴霸有温度就走温度面板，晾衣架有开合就走窗帘面板）
        caps = getattr(card, "caps", None)
        if caps is not None and caps.target_temp:
            factory = lambda parent: AcBody(parent, card, self.ctrl, cached,
                                            self.service.lock, self.service.refresh)
            width, subtitle = 400, "温度控制"
        elif caps is not None and (caps.brightness or caps.color_temp):
            factory = lambda parent: LightBody(parent, card, self.ctrl, cached,
                                               self.service.lock, self.service.refresh)
            width, subtitle = 360, "灯光"
        elif caps is not None and caps.target_position:
            factory = lambda parent: CurtainBody(parent, card, self.ctrl, cached,
                                                 self.service.lock,
                                                 self.service.refresh)
            width, subtitle = 360, "开合"
        elif caps is not None and caps.has_power:
            factory = lambda parent: SimpleBody(parent, card, self.ctrl, cached,
                                                self.service.lock,
                                                self.service.refresh)
            width, subtitle = 340, (caps.kind or "设备")
        else:
            # 没有任何可控能力：只读详情（门锁/传感器/未知设备）
            factory = lambda parent: DetailBody(parent, card, self.ctrl, cached,
                                                self.service.lock,
                                                self.service.refresh)
            width, subtitle = 380, "设备信息"

        d = SlideDrawer(self.win, card.name, factory, width=width,
                        mask=self._mask, subtitle=subtitle)
        d._card_did = did
        d.closed.connect(self._on_drawer_closed)
        self._drawer = d
        d.open_drawer()


    def _on_drawer_closed(self, drawer=None):
        # 旧抽屉的延迟 closed 不能把刚打开的新抽屉引用清掉；
        # App 不是 QObject，不能用 self.sender()。
        if drawer is getattr(self, "_drawer", None):
            self._drawer = None

    def _warmup_bodies(self):
        """预热：提前解析 QSS / 建字体，避免首次开抽屉慢 700ms"""
        try:
            if getattr(self, "_warmed", False) or not self.win:
                return
            self._warmed = True
            from PySide6.QtWidgets import QWidget
            from control_body import AcBody, BaseBody, LightBody, SimpleBody
            BaseBody.warmup = True
            holder = QWidget(self.win)
            holder.hide()
            ac = next((c for c in self.win.page_devices.cards() if c.kind == "ac"), None)
            lt = next((c for c in self.win.page_devices.cards() if c.kind == "light"), None)
            sw = next((c for c in self.win.page_devices.cards()
                       if c.kind in ("switch", "curtain")), None)
            cache = {}
            for cls, card in ((AcBody, ac), (LightBody, lt), (SimpleBody, sw)):
                if card is None:
                    continue
                try:
                    b = cls(holder, card, self.ctrl, cache, self.service.lock)
                    b.hide()
                except Exception:
                    log.debug("预热 %s 失败", cls.__name__)
            BaseBody.warmup = False
            holder.deleteLater()
            log.info("抽屉控件预热完成")
        except Exception:
            log.exception("预热失败")

    # ---------- 手动绑定控制目标（绝不自动猜） ----------
    def _bind_label(self, card) -> str:
        try:
            b = (A.load_cfg().get("bindings") or {}).get(str(card.did))
            if b:
                name = next((d.get("name") for d in self._devs
                             if str(d.get("did")) == str(b)), None)
                return "已绑定：%s（点击改绑）" % (name or "设备")
        except Exception:
            pass
        return "绑定控制目标…"

    def _close_all_popups(self):
        for attr in ("_ctrl_panel", "_popup"):
            w = getattr(self, attr, None)
            if w is not None:
                try:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
                except Exception:
                    pass
                setattr(self, attr, None)

    def _occupied_did(self):
        """用户正在拖拽/操作的设备：后台刷新必须跳过"""
        busy = getattr(self, "_slider_busy", None)
        if busy:
            return str(next(iter(busy)))
        d = getattr(self, "_drawer", None)
        if d is None:
            return None
        try:
            body = d.body
            if hasattr(body, "is_occupied") and body.is_occupied():
                return str(getattr(d, "_card_did", "") or "")
        except Exception:
            pass
        return None

    def _panel_open_did(self):
        d = getattr(self, "_drawer", None)
        if d is not None:
            try:
                return str(d._card_did)
            except Exception:
                return None
        return None


    def _load_smart(self):
        def work():
            with self.service.lock:
                return self.api.get_scenes_list()

        self.service._submit(work, self._on_smart,
                             lambda m: log.warning("场景拉取失败：%s", m))

    def _on_smart(self, scenes):
        if not isinstance(scenes, (list, tuple)):
            scenes = []
        scenes = [x for x in scenes if isinstance(x, dict)]
        self._scenes = scenes
        self._update_build_stats()
        if not self.win:
            return
        page = self.win.page_smart
        # 彻底清掉旧场景卡（含被 takeAt 漏掉的）
        try:
            from grid_ui import SceneCard as _SC
            for old in page.findChildren(_SC):
                old.hide(); old.setParent(None); old.deleteLater()
        except Exception:
            pass
        for i in range(page.flow.count() - 1, -1, -1):
            item = page.flow.takeAt(i)
            w = item.widget() if hasattr(item, "widget") else item
            if w is not None:
                w.deleteLater()

        page.set_empty_placeholder(False)
        cfg = A.load_cfg()
        hot = cfg.get("scene_hotkeys") or {}
        # 本地场景（本程序执行）排前面
        local_scenes = []
        try:
            import scene_store
            for it in scene_store.all_scenes():
                local_scenes.append({
                    "scene_id": "local:" + str(it.get("id")),
                    "name": str(it.get("name") or "本地场景"),
                    "local": True,
                    "actions": list(it.get("actions") or []),
                })
        except Exception:
            log.debug("读取本地场景失败", exc_info=True)
        scenes = local_scenes + list(scenes or [])
        if not scenes:
            page.hint.setText("还没有场景")
            page.set_empty_placeholder(
                True, "还没有场景：点右边「新建场景」，把几个设备的动作串起来")
            nc = G.NewSceneCard()
            nc.clicked.connect(self._open_builder)
            page.flow.addWidget(nc)
            return
        page.set_empty_placeholder(False)
        page.hint.setText("本地：仅本机 · 米家：云端同步 · 点卡片看详情，右侧设热键")
        page.play_intro()
        for sc in scenes:
            sid = str(sc.get("scene_id") or sc.get("id") or sc.get("name"))
            card = G.SceneCard(
                sc, self._run_scene,
                on_hotkey=self._save_scene_hotkey,
                combo=hot.get(sid, ""),
                on_menu=self._scene_menu_action)
            try:
                card.opened.connect(self._open_scene_detail)
            except Exception:
                pass
            page.flow.addWidget(card)
        try:
            nc = G.NewSceneCard()
            nc.clicked.connect(self._open_builder)
            page.flow.addWidget(nc)
        except Exception:
            log.debug("新建场景卡添加失败", exc_info=True)

    def _scene_menu_action(self, action, scene):
        if action != "widget":
            return
        try:
            sid = str(scene.get("scene_id") or scene.get("id") or scene.get("name"))
            cfg = A.load_cfg()
            wi = dict(cfg.get("widget_items") or {})
            scenes = list(wi.get("scenes") or [])
            if sid not in scenes:
                scenes.append(sid)
            wi["scenes"] = scenes
            # 用户明确“加入桌面挂件”，就把显示状态记下来，下次启动继续显示。
            wi["auto_start"] = True
            wi["auto_start_migrated"] = True
            cfg["widget_items"] = wi
            A.save_cfg(cfg)
            self._ensure_widget(True)
            self._refresh_widget()
            try:
                self._update_tools()
            except Exception:
                pass
            self._toast("已加入桌面挂件：" + str(scene.get("name") or "场景"))
        except Exception:
            log.debug("场景加入挂件失败", exc_info=True)

    # ---------- 房间 ----------
    def _load_rooms(self):
        def work():
            with self.service.lock:
                return self.api.get_homes_list()

        self.service._submit(work, self._on_homes,
                             lambda m: log.warning("房间拉取失败：%s", m))

    def _on_homes(self, homes):
        log.info("房间数据到达: %d 个 home", len(homes or []))
        if not self.win:
            return
        page = self.win.page_rooms
        for i in range(page.flow.count() - 1, -1, -1):
            item = page.flow.takeAt(i)
            w = item.widget() if hasattr(item, "widget") else item
            if w is not None:
                w.deleteLater()
        self._room_cards = []
        self._home_rooms = set()
        self._room_map = {}
        rooms = []
        _seen_dids = set()
        _room_labels = set()
        for home in (homes or []):
            if not isinstance(home, dict):
                continue
            _rlist = home.get("roomlist") or []
            if not isinstance(_rlist, (list, tuple)):
                continue
            for room in _rlist:
                if not isinstance(room, dict):
                    continue
                _raw_dids = room.get("dids") or []
                if not isinstance(_raw_dids, (list, tuple, set)):
                    _raw_dids = []
                dids = []
                for x in _raw_dids:
                    if not x:
                        continue
                    sx = str(x)
                    if sx in _seen_dids:
                        continue
                    _seen_dids.add(sx)
                    dids.append(x)
                _rname = str(room.get("name") or "").strip() or "未命名房间"
                if _rname in _room_labels:
                    _home_label = str(home.get("name") or home.get("home_name") or "").strip()
                    _base = ("%s · %s" % (_rname, _home_label)
                             if _home_label else _rname)
                    _rname = _base
                    _i = 2
                    while _rname in _room_labels:
                        _rname = "%s (%d)" % (_base, _i)
                        _i += 1
                _room_labels.add(_rname)
                rooms.append((_rname, dids))
        if not rooms:
            self._rooms_count = 0
            page.hint.setText("暂无房间")
            page.set_empty_placeholder(True, "该账号还没有房间分组（可在米家 App 里创建房间）")
            try:
                self._sync_room_choices()      # 下拉改由设备房间兜底
            except Exception:
                pass
            return
        page.set_empty_placeholder(False)
        self._room_map = {}
        for _room_name, _dids in rooms:
            for _d in _dids:
                self._room_map[str(_d)] = str(_room_name)
        self._rooms_count = len(rooms)
        self._room_order = [str(r[0]) for r in rooms]
        self._home_rooms = {str(r[0]) for r in rooms}
        try:
            self.win.page_devices.set_rooms([str(r[0]) for r in rooms])
            log.info("房间按钮刷新: %d 个", len(rooms))
        except Exception:
            pass
        try:
            for d in self._devs:
                r = self._room_map.get(str(d.get("did"))) or str(d.get("room") or "")
                d["room"] = r
                d["_room"] = r
        except Exception:
            pass
        self._update_build_stats()
        self._sync_room_choices()
        try:
            page.play_intro()
        except Exception:
            pass
        page.hint.setText(f"{len(rooms)} 个房间 · {len(self._devs)} 台设备")
        self._room_cards = []
        _all = G.RoomCard("全部设备", len(self._devs),
                          online=sum(1 for d in self._devs if A.is_online(d)),
                          on_click=self._show_all_devices)
        page.flow.addWidget(_all)
        self._room_cards.append(("", None, _all))
        for name, dids in rooms:
            _onmap = {str(d.get("did")): A.is_online(d) for d in self._devs}
            _on = sum(1 for x in dids if _onmap.get(str(x)))
            _card = G.RoomCard(name, len(dids), online=_on,
                               on_click=lambda d=list(dids), n=name:
                               self._filter_room(d, n))
            page.flow.addWidget(_card)
            self._room_cards.append((str(name), list(dids), _card))

    def _filter_room_name(self, name):
        """动态房间卡：点击时按当前设备重新算 did，不能用建卡时的空列表"""
        nm = str(name or "")
        # 以 get_homes_list 的 room_map 为准；设备 raw 数据经常没有 room 字段
        dids = [str(did) for did, room in (getattr(self, "_room_map", {}) or {}).items()
                if str(room) == nm]
        if not dids:
            dids = [str(d.get("did")) for d in self._devs
                    if str(d.get("room") or d.get("_room") or "") == nm]
        self._filter_room(dids, nm)

    def _filter_room(self, dids, name="筛选"):
        try:
            self._close_drawer()
        except Exception:
            pass
        if not self.win:
            return
        _dids = set(str(x) for x in (dids or []))
        if not _dids:
            _nm = str(name or "")
            _dids = {str(d.get("did")) for d in self._devs
                     if str(d.get("room") or d.get("_room") or "") == _nm}
        self._room_filter = _dids if _dids else None
        self._room_name = str(name or "筛选")
        # 房间卡代表"这个房间全部设备"：先清掉分类/类型过滤，避免叠加成空
        self._kind_filter = None
        self._kind_dids = None
        self._type_filter = None
        self._bucket_filter = None
        try:
            self.win.page_devices.set_bucket_chip("")
            self.win.page_devices.set_type_filter("")
        except Exception:
            pass
        # 房间卡带的是 did 列表，不能再叠加"按房间名"过滤，否则会双重过滤成空
        self._room_chip = ""
        try:
            self.win.page_devices.set_room_chip(self._room_name)  # 仅视觉同步
        except Exception:
            pass
        self.win.switchTo(self.win.page_devices)
        try:
            # 程序化切页不会点亮左侧导航，这里同步一下
            self.win.navigationInterface.setCurrentItem("设备")
        except Exception:
            log.debug("同步导航失败")
        self._apply_view()

    def _show_all_devices(self):
        try:
            self._close_drawer()
        except Exception:
            pass
        """房间页「全部设备」：清掉所有筛选"""
        self._room_filter = None
        self._kind_dids = None
        self._kind_filter = None
        self._bucket_filter = None
        self._room_name = ""
        self._room_chip = ""
        try:
            self.win.page_devices.set_room_chip("")
        except Exception:
            pass
        self._online_only = False
        self._type_filter = None
        if self.win:
            self.win.page_devices.online_only.setChecked(False)
            self.win.page_devices.set_bucket_chip("")
            try:
                self.win.page_devices.set_room_label("")
                self.win.page_devices.set_type_filter("")
                self.win.page_devices.set_empty_placeholder(False)
                self.win.page_devices.set_room_mode(False)
            except Exception:
                pass
            self.win.switchTo(self.win.page_devices)
            try:
                self.win.navigationInterface.setCurrentItem("设备")
            except Exception:
                pass
            self._apply_view()

    # [已废弃] 旧 AcPanel 的状态回调，新 AcBody 不再调用；保留不删以防回滚：
#     def _apply_ac_state(self, payload):
#         if not self.win:
#             return
#         info = payload.get("ac")
#         if not info:
#             return
#         did, t, on = info[0], info[1], info[2]
#         for card in self.win.page_devices.cards():
#             if card.did == did:
#                 if isinstance(t, (int, float)):
#                     card.vals["temp"] = int(t)
#                     card.refresh_value()
#                 if on is not None:
#                     card.set_on(bool(on))
#                 break
#
#
    # ---------- 全局快捷键 ----------
    # [已废弃] 独立「快捷键」页已合并到场景页；保留不删以防回滚：
#     def _build_hotkeys_page(self):
#         if not self.win:
#             return
#         page = self.win.page_keys
#         for i in range(page.flow.count() - 1, -1, -1):
#             item = page.flow.takeAt(i)
#             w = item.widget() if hasattr(item, "widget") else item
#             if w is not None:
#                 w.deleteLater()
#         cfg = A.load_cfg()
#         page.hint.setText("点击右侧按钮后按键录制")
#         for action, combo in cfg["hotkeys"].items():
#             page.add_hotkey_row(A.ACTION_CN.get(action, action), combo,
#                                 lambda c, a=action: self._save_hotkey(a, c))
#
#     def _save_hotkey(self, action, combo):
#         cfg = A.load_cfg()
#         cfg["hotkeys"][action] = combo
#         A.save_cfg(cfg)
#         self._register_hotkeys()
#         if self.win:
#             try:
#                 from qfluentwidgets import InfoBar, InfoBarPosition
#                 InfoBar.success(APP_NAME, f"{A.ACTION_CN.get(action, action)} → {combo}",
#                                 duration=TOAST_MS, position=InfoBarPosition.TOP_RIGHT,
#                                 parent=self.win)
#             except Exception:
#                 pass
#
#
    def _register_hotkeys(self):
        """注册全局热键；没有启用项时连 keyboard 都不导入，避免低级键盘钩子。"""
        cfg = A.load_cfg()
        _enabled = bool(cfg.get("shortcuts_enabled", False))
        _cmd = str(cfg.get("command_hotkey") or "").strip()
        _scenes = {sid: combo for sid, combo in
                   (cfg.get("scene_hotkeys") or {}).items() if combo}
        _old = list(getattr(self, "_hk_handles", []) or [])
        self._hk_handles = []
        # 总开关关闭或没有任何热键：不解钩子之外的任何键盘 API，也不 import keyboard。
        if not _old and not (_enabled and (_cmd or _scenes)):
            return
        import keyboard
        for h in _old:
            try:
                keyboard.remove_hotkey(h)
            except Exception:
                pass
        if not _enabled:
            return
        def _safe_combo(combo):
            # 全局钩子只能用带 Ctrl/Alt/Win 的组合；像 Shift+Q 这种
            # 正常打字组合绝不能吞键注册，否则 Q 会打不出来。
            _parts = [p.strip().lower() for p in str(combo or "").split("+")
                      if p.strip()]
            _mods = ("ctrl", "control", "alt", "win", "windows", "meta")
            return any(p in _mods for p in _parts[:-1])
        try:
            cmd_combo = _cmd
            if cmd_combo and _safe_combo(cmd_combo):
                try:
                    h = keyboard.add_hotkey(
                        cmd_combo.lower(),
                        lambda: self.hk_bus.hit.emit("__cmd__"),
                        suppress=False)
                except TypeError:
                    h = keyboard.add_hotkey(
                        cmd_combo.lower(),
                        lambda: self.hk_bus.hit.emit("__cmd__"))
                self._hk_handles.append(h)
            elif cmd_combo:
                log.warning("已忽略不安全的全局热键（需带 Ctrl/Alt/Win）: %s", cmd_combo)
        except Exception as e:
            log.warning("口令快捷键注册失败：%s", e)
        for sid, combo in _scenes.items():
            if not _safe_combo(combo):
                log.warning("已忽略不安全的场景全局热键: %s", combo)
                continue
            try:
                try:
                    h = keyboard.add_hotkey(
                        combo.lower(), lambda s=sid: self.hk_bus.hit.emit(s),
                        suppress=False)
                except TypeError:
                    h = keyboard.add_hotkey(
                        combo.lower(), lambda s=sid: self.hk_bus.hit.emit(s))
                self._hk_handles.append(h)
            except Exception as e:
                log.warning("场景热键注册失败 %s=%s: %s", sid, combo, e)

    def _builder_items(self):
        import device_catalog as _DC
        import device_spec as _S
        CONTROL = {"light", "ac", "switch", "plug", "curtain", "fan"}
        items = []
        for d in self._devs:
            try:
                _cat, bucket, _ic = _DC.match(str(d.get("model") or ""),
                                              str(d.get("spec_type") or ""))
            except Exception:
                continue
            if bucket not in CONTROL:
                continue
            try:
                caps = _S.safe_parse(d)
                capinfo = {"brightness": bool(caps.brightness),
                           "color_temp": bool(caps.color_temp),
                           "target_temp": bool(caps.target_temp),
                           "position": bool(caps.target_position)}
            except Exception:
                capinfo = {}
            items.append((str(d.get("did")), str(d.get("name") or "设备"), capinfo))
        return items

    def _open_builder(self, scene=None):
        try:
            from PySide6.QtWidgets import QDialog, QVBoxLayout
            from build_page import BuildPage
            dlg = QDialog(self.win)
            dlg.setWindowTitle("新建场景")
            try:
                _av = self.app.primaryScreen().availableGeometry()
                dlg.resize(max(760, min(1080, _av.width() - 32)),
                           max(480, min(700, _av.height() - 40)))
            except Exception:
                dlg.resize(1080, 700)
            lay = QVBoxLayout(dlg)
            lay.setContentsMargins(0, 0, 0, 0)
            page = BuildPage(dlg)
            lay.addWidget(page)
            page.set_devices(self._builder_items())
            if scene and scene.get("local"):
                page.load_scene({
                    "id": str(scene.get("scene_id") or "").replace("local:", ""),
                    "name": scene.get("name"),
                    "actions": scene.get("actions") or [],
                })
            scene_n = len(getattr(self, "_scenes", []) or [])
            try:
                import scene_store
                scene_n += len(scene_store.all_scenes())
            except Exception:
                pass
            online = sum(1 for d in self._devs if A.is_online(d))
            page.set_stats(len(self._devs), online, scene_n,
                           int(getattr(self, "_rooms_count", 0)))
            page.sceneSaved.connect(self._on_local_scene_saved)
            page.sceneSaved.connect(lambda _i: dlg.accept())
            self._builder_dlg = dlg
            dlg.exec()
        except Exception:
            log.exception("新建场景面板打开失败")

    def _open_scene_detail(self, scene):
        try:
            from scene_detail import SceneDetail
            dlg = SceneDetail(scene, self._run_scene, self.win,
                              on_deleted=lambda: self._on_smart(self._scenes or []),
                              on_edit=lambda s: self._open_builder(s))
            dlg.exec()
        except Exception:
            log.exception("场景详情打开失败")

    def _run_scene(self, scene):
        """本地场景逐条执行；米家场景走云端。返回是否真正执行。"""
        if os.environ.get("JIAMI_READONLY") == "1":
            self._toast("只读保护已开启，场景不会执行")
            return False
        try:
            if not isinstance(scene, dict):
                return False
            if scene.get("local"):
                _scene_name = str(scene.get("name") or "本地场景")
                _actions = list(scene.get("actions") or [])
                if not _actions:
                    self._toast("场景没有可执行动作")
                    return False
                _skipped = []
                _ran = 0
                for act in _actions:
                    if not isinstance(act, dict):
                        _skipped.append("无效动作")
                        continue
                    did = str(act.get("did"))
                    name = str(act.get("name") or "")
                    key = str(act.get("key") or "on")
                    if not any(str(d.get("did")) == did for d in (self._devs or [])):
                        _skipped.append(name or did)
                        log.warning("场景引用的设备已不存在，跳过：%s (%s)", name, did)
                        continue
                    if act.get("kind") == "num":
                        try:
                            _raw = float(act.get("value") or 0)
                        except Exception:
                            log.warning("场景数值无效：%r", act.get("value"))
                            continue
                        # 温度保留小数（23.5℃），百分比/档位/模式仍取整
                        _kn = str(key).replace("_", "-").lower()
                        val = (_raw if ("temp" in _kn or "temperature" in _kn)
                               else int(_raw))
                        try:
                            _n_dev = next((d for d in (self._devs or [])
                                           if str(d.get("did")) == did), None)
                            if _n_dev is None or not A.is_online(_n_dev):
                                self._toast("%s 当前离线，场景动作已跳过" % (name or "设备"))
                                continue
                        except Exception:
                            pass
                        if self._network_device(did) and not self._ask_network_confirm(name, val > 0):
                            continue
                        if self._toggle_needs_confirm(did) and not self._ask_toggle_confirm(name, val > 0):
                            continue
                        def work(_d=did, _k=key, _v=val):
                            with self.service.lock:
                                return self.ctrl.set(_d, _k, _v)
                        _ran += 1
                        self.service._submit(
                            work,
                            lambda ok, _n=name: self._on_action_done("", _n, "已设置"),
                            lambda m, _n=name: self._on_action_failed("", _n, m),
                            timeout=10.0)
                    else:
                        if self._scene_toggle(did, name, key, act.get("value")):
                            _ran += 1
                if _ran == 0:
                    self._toast("场景没有可执行设备，未执行")
                    return False
                try:
                    self.events.add("scene", "提交场景", _scene_name, True)
                except Exception:
                    pass
                # 本地动作是异步下发的，这里只能确认“已提交”；
                # 真正成功/失败由 service.actionDone/actionFailed 回读。
                _done = "已提交：%s（%d 个动作）" % (_scene_name, _ran)
                if _skipped:
                    _done += "（跳过 %d 个已不存在设备）" % len(_skipped)
                self._toast(_done)
                return True
            else:
                self.service.run_scene(scene)
                return True
        except Exception:
            log.exception("执行场景失败")

    def _on_hotkey(self, sid):
        """全局热键触发对应场景；__cmd__ 表示唤出口令窗"""
        if str(sid) == "__cmd__":
            self._open_command_window()
            return
        pool = list(self._scenes or [])
        try:
            import scene_store
            pool += [{"scene_id": "local:" + str(it.get("id")),
                      "name": it.get("name"), "local": True,
                      "actions": it.get("actions") or []}
                     for it in scene_store.all_scenes()]
        except Exception:
            pass
        sc = next((x for x in pool
                   if str(x.get("scene_id") or x.get("id") or x.get("name")) == str(sid)),
                  None)
        if sc is not None:
            self._run_scene(sc)
        else:
            self._toast("快捷键对应的场景已不存在")

    def _save_scene_hotkey(self, scene, combo):
        """保存某个场景的热键（combo 为空表示清除）"""
        sid = str(scene.get("scene_id") or scene.get("id") or scene.get("name"))
        cfg = A.load_cfg()
        sh = dict(cfg.get("scene_hotkeys") or {})
        if combo:
            # 去重：同一个组合只能绑一个场景
            low = str(combo).strip().lower()
            for other in [k for k, v in sh.items()
                          if str(v or "").strip().lower() == low and k != sid]:
                sh.pop(other, None)
            sh[sid] = combo
        else:
            sh.pop(sid, None)
        cfg["scene_hotkeys"] = sh
        A.save_cfg(cfg)
        self._register_hotkeys()
        if self.win:
            try:
                from qfluentwidgets import InfoBar, InfoBarPosition
                text = f"{scene.get('name','场景')} → {combo}" if combo \
                    else f"{scene.get('name','场景')} 已清除热键"
                InfoBar.success(APP_NAME, text, duration=TOAST_MS,
                                position=InfoBarPosition.TOP_RIGHT, parent=self.win)
            except Exception:
                pass

    def _bulk_set(self, on: bool):
        """一键全开/全关。

        安全约束（重要）：
        - 只动 is_controllable 的设备（自动排除网关/路由器/光猫等受保护设备）
        - 只动在线设备（离线的一律跳过，避免无谓超时）
        """
        candidates = [d for d in self._devs
                      if A.bucket(d) in ("light", "switch")
                      and A.is_online(d)
                      and not A.is_protected(d)]
        # 只把“真的有真实 on 属性”的在线设备算进批量目标；
        # 未知型号/属性没同步的设备不再按品类猜着发。
        targets = []
        for d in candidates:
            did = str(d.get("did"))
            try:
                key = self.ctrl.on_key(did)
            except Exception:
                key = None
            if key:
                targets.append((did, str(key)))
        skipped = sum(1 for d in self._devs
                      if A.bucket(d) in ("light", "switch")) - len(targets)
        if not targets:
            self._toast("没有可批量控制的设备（缺少真实开关属性）")
            return
        if not self._ask_toggle_confirm("全部设备（%d 台）" % len(targets), bool(on)):
            return

        def work():
            with self.service.lock:
                ok = 0
                for did, key in targets:
                    try:
                        if self.ctrl.set(did, key, bool(on)):
                            ok += 1
                    except Exception as e:
                        log.warning("批量控制跳过 %s: %s", str(did)[-6:], e)
                return (ok, skipped + max(0, len(targets) - ok))

        def _done(res):
            n, skipped2 = res if isinstance(res, tuple) else (res, 0)
            tail = f"，跳过 {skipped2} 台（离线/受保护/不支持）" if skipped2 else ""
            self._on_action_done("", "全部设备",
                                 f"{'已开' if on else '已关'} {n} 台{tail}")

        self.service._submit(
            work, _done,
            lambda m: self._on_action_failed("", "全部设备", m),
            timeout=15.0)

    # ---------- 托盘 ----------

    # ---------- 桌面挂件 ----------
    def _widget_badge(self, dev, name=""):
        """挂件徽标用设备类别，不用设备名首字。"""
        try:
            b = A.bucket(dev or {})
        except Exception:
            b = ""
        m = {"light": "灯", "ac": "空", "switch": "开", "plug": "插",
             "curtain": "帘", "sensor": "感", "camera": "摄", "router": "路",
             "fan": "风", "speaker": "音", "watch": "表", "scale": "秤",
             "gateway": "网", "humidifier": "湿", "purifier": "净"}
        if b in m:
            return m[b]
        for ch, x in (("空调", "空"), ("窗帘", "帘"), ("插座", "插"), ("开关", "开"),
                      ("摄像", "摄"), ("传感", "感"), ("温", "感"), ("湿", "感"),
                      ("灯", "灯"), ("路由", "路"), ("音箱", "音"), ("体重", "秤")):
            if ch in str(name):
                return x
        return "设"

    def _widget_prop_meta(self, did, prop_key):
        """挂件控制面板需要的真实属性元数据（range / value_list）。

        service.PROPS 里只有 siid/piid，没有 range/value_list；以前拿它来
        找范围永远找不到，于是空调的枚举亮度被当成 1–100% 的滑杆。
        """
        if not prop_key:
            return None
        try:
            ctrl = getattr(self, "ctrl", None)
            if ctrl is not None:
                pl = ctrl.dev(str(did)).prop_list or {}
                if isinstance(pl, dict):
                    p = pl.get(prop_key)
                    if p is None:
                        _kn = str(prop_key).replace("_", "-").lower()
                        for _k, _v in pl.items():
                            if str(_k).replace("_", "-").lower() == _kn:
                                p = _v
                                break
                    if p is not None:
                        return p
        except Exception:
            pass
        try:
            return (((getattr(self.service, "PROPS", {}) or {}).get(str(did))
                     or {}).get(prop_key))
        except Exception:
            return None

    @staticmethod
    def _widget_meta_range_choices(prop):
        """返回 (数值范围, 枚举选项)。选项格式 [[value, 中文标签], ...]。"""
        _pr = getattr(prop, "range", None)
        if _pr is None and isinstance(prop, dict):
            _pr = prop.get("range")
        _vl = getattr(prop, "value_list", None)
        if _vl is None and isinstance(prop, dict):
            _vl = prop.get("value_list")
        choices, nums = [], []
        for _it in (_vl or []):
            _vv = _it.get("value") if isinstance(_it, dict) else _it
            try:
                _fv = float(_vv)
            except Exception:
                continue
            nums.append(_fv)
            _lab = ""
            if isinstance(_it, dict):
                _lab = str(_it.get("desc_zh_cn")
                           or _it.get("description") or "").strip()
            if not _lab or _lab.lower() == "null":
                _lab = ""
            _lab = {"auto": "自动", "low": "低亮", "medium": "中亮",
                    "high": "高亮", "off": "关闭", "on": "开启"}.get(
                        _lab.lower(), _lab)
            choices.append([int(_fv) if _fv.is_integer() else _fv, _lab])
        if _pr is None and len(nums) >= 2:
            _pr = [min(nums), max(nums)]
        rv = None
        if isinstance(_pr, (list, tuple)) and len(_pr) >= 2:
            try:
                rv = [float(_pr[0]), float(_pr[1])]
                if len(_pr) >= 3:
                    try:
                        _st = float(_pr[2])
                        if _st > 0:
                            rv.append(_st)
                    except Exception:
                        pass
            except Exception:
                rv = None
        if not (2 <= len(choices) <= 12):
            choices = []
        return rv, choices

    def _widget_catalog(self):
        """可选条目：可控设备（含联动组）+ 本地/云端场景"""
        devices, seen = [], set()
        try:
            for it in self._dashboard_controls():
                key = str(it.get("did"))
                if key in seen:
                    continue
                seen.add(key)
                name = str(it.get("name") or "设备")
                _onv = it.get("on")
                if isinstance(_onv, str):
                    _onv = _onv.strip().lower() in ("1", "true", "on", "yes")
                elif isinstance(_onv, (int, float)) and not isinstance(_onv, bool):
                    _onv = (_onv == 1)
                else:
                    _onv = bool(_onv)
                _sub_on = it.get("isOnline")
                if _sub_on is None:
                    _sub_on = it.get("online")
                sub = "在线" if _S.as_bool(_sub_on) else "离线"
                try:
                    vals = self.cache.get(key) or {}
                    sub = _DP.summary(vals, default=("已开启" if _onv else "在线"))
                except Exception:
                    pass
                dev0 = next((d for d in self._devs if str(d.get("did")) == key), None)
                badge = self._widget_badge(dev0, name)
                try:
                    if (dev0 is not None
                            and (A.is_protected(dev0) or A.bucket(dev0) == "router")):
                        sub = (sub + " · 网络设备").strip(" ·")
                except Exception:
                    pass
                props = dict(self.cache.get(key) or {})
                control = "none"
                caps = None
                bucket = ""
                ranges = {}
                choices = {}
                try:
                    import device_spec as _DS
                    dev = next((d for d in self._devs
                                if str(d.get("did")) == key), None)
                    caps = _DS.safe_parse(dev or {}, props)
                    bkt = A.bucket(dev or {})
                    bucket = str(bkt or "")
                    if bkt == "curtain" or caps.target_position:
                        control = "position"
                    elif (caps.has_power or caps.brightness or caps.color_temp
                          or caps.target_temp or caps.fan):
                        control = "power"
                    if caps.target_position and props.get("position") is not None:
                        sub = "%d%%" % int(float(props.get("position")))
                    for _rk, _pk in (("brightness", getattr(caps, "brightness", None)),
                                     ("color_temp", getattr(caps, "color_temp", None)),
                                     ("temp", getattr(caps, "target_temp", None)),
                                     ("position", getattr(caps, "target_position", None)),
                                     ("mode", "mode"),
                                     ("fan", getattr(caps, "fan", None) or "fan-level")):
                        if not _pk:
                            continue
                        _prop = self._widget_prop_meta(key, _pk)
                        _rv, _chs = self._widget_meta_range_choices(_prop)
                        if _rv:
                            ranges[_rk] = _rv
                        if _chs:
                            choices[_rk] = _chs
                except Exception:
                    control = ("power" if it.get("on") is not None else "none")
                    log.debug("挂件能力识别失败", exc_info=True)
                if (control == "none" and it.get("on") is not None
                        and (bool(getattr(caps, "has_power", False))
                             or bool(it.get("members")))):
                    control = "power"
                _online_v = it.get("isOnline")
                if _online_v is None:
                    _online_v = it.get("online")
                if _online_v is None and dev0 is not None:
                    _online_v = A.is_online(dev0)
                try:
                    _online_bool = (_S.as_bool(_online_v)
                                    if _online_v is not None else False)
                except Exception:
                    _online_bool = False
                devices.append({"kind": "device", "key": key, "did": key,
                                "name": name, "on": _onv,
                                "online": _online_bool,
                                "badge": badge, "sub": sub,
                                "control": control, "props": props,
                                "caps": {"has_power": (bool(getattr(caps, "has_power", None))
                                                      or (control == "power"
                                                          and it.get("on") is not None)),
                                         "brightness": bool(getattr(caps, "brightness", None)),
                                         "color_temp": bool(getattr(caps, "color_temp", None)),
                                         "target_temp": bool(getattr(caps, "target_temp", None)),
                                         "position": bool(getattr(caps, "target_position", None)),
                                         "fan": bool(getattr(caps, "fan", None)),
                                         "bucket": bucket},
                                "ranges": ranges, "choices": choices})
            # 总览控件里通常只有可控设备；把所有“只看”的设备（温湿度计、人体传感器等）
            # 也补进挂件清单，否则管理挂件里根本选不到。
            import device_spec as _DS2
            for dev in (self._devs or []):
                key = str(dev.get("did") or "")
                if not key or key in seen:
                    continue
                seen.add(key)
                name = str(dev.get("name") or "设备")
                props = dict(self.cache.get(key) or {})
                try:
                    caps = _DS2.safe_parse(dev, props)
                except Exception:
                    caps = None
                control = "none"
                bucket2 = ""
                try:
                    bkt2 = A.bucket(dev)
                    bucket2 = str(bkt2 or "")
                    if bkt2 == "curtain" or (caps and caps.target_position):
                        control = "position"
                    elif (caps and (caps.has_power or caps.brightness
                                    or caps.color_temp or caps.target_temp
                                    or caps.fan)):
                        control = "power"
                except Exception:
                    pass
                sub = _DP.summary(props, default=("在线" if dev.get("isOnline") else "离线"))
                try:
                    if A.is_protected(dev) or A.bucket(dev) == "router":
                        sub = (sub + " · 网络设备").strip(" ·")
                except Exception:
                    pass
                badge = self._widget_badge(dev, name)
                _onv2 = props.get("on")
                if isinstance(_onv2, str):
                    _onv2 = _onv2.strip().lower() in ("1", "true", "on", "yes")
                elif isinstance(_onv2, (int, float)) and not isinstance(_onv2, bool):
                    _onv2 = (_onv2 == 1)
                else:
                    _onv2 = bool(_onv2)
                ranges2 = {}
                choices2 = {}
                try:
                    for _rk, _pk in (("brightness", getattr(caps, "brightness", None)),
                                     ("color_temp", getattr(caps, "color_temp", None)),
                                     ("temp", getattr(caps, "target_temp", None)),
                                     ("position", getattr(caps, "target_position", None)),
                                     ("mode", "mode"),
                                     ("fan", getattr(caps, "fan", None) or "fan-level")):
                        if not _pk:
                            continue
                        _prop = self._widget_prop_meta(key, _pk)
                        _rv2, _chs2 = self._widget_meta_range_choices(_prop)
                        if _rv2:
                            ranges2[_rk] = _rv2
                        if _chs2:
                            choices2[_rk] = _chs2
                except Exception:
                    ranges2 = {}
                devices.append({"kind": "device", "key": key, "did": key,
                                "name": name, "on": _onv2,
                                "online": A.is_online(dev),
                                "badge": badge, "sub": sub,
                                "control": control, "props": props,
                                "caps": {"has_power": bool(getattr(caps, "has_power", None)),
                                         "brightness": bool(getattr(caps, "brightness", None)),
                                         "color_temp": bool(getattr(caps, "color_temp", None)),
                                         "target_temp": bool(getattr(caps, "target_temp", None)),
                                         "position": bool(getattr(caps, "target_position", None)),
                                         "fan": bool(getattr(caps, "fan", None)),
                                         "bucket": bucket2},
                                "ranges": ranges2, "choices": choices2})
        except Exception:
            log.debug("挂件设备清单失败", exc_info=True)
        scenes = []
        try:
            import scene_store
            for sc in scene_store.all_scenes():
                scenes.append({"kind": "scene", "key": "local:" + str(sc.get("id")),
                               "name": str(sc.get("name") or "本地场景"),
                               "badge": "场", "sub": "本地场景", "on": False})
        except Exception:
            pass
        for sc in (self._scenes or []):
            sid = str(sc.get("scene_id") or sc.get("id") or "")
            if not sid:
                continue
            scenes.append({"kind": "scene", "key": sid,
                           "name": str(sc.get("name") or "场景"),
                           "badge": "云", "sub": "米家云", "on": False})
        return devices, scenes

    def _widget_selected_items(self):
        devices, scenes = self._widget_catalog()
        cfg = A.load_cfg().get("widget_items") or {}
        want_d = [str(x) for x in (cfg.get("devices") or [])
                  if str(x) not in ("None", "null", "")]
        want_s = [str(x) for x in (cfg.get("scenes") or [])
                  if str(x) not in ("None", "null", "")]
        # 没选就是没选，绝不自动塞前四台设备
        dmap = {d["key"]: d for d in devices}
        smap = {s["key"]: s for s in scenes}
        out = [dmap[k] for k in want_d if k in dmap]
        out += [smap[k] for k in want_s if k in smap]
        return out

    def _refresh_widget(self):
        if self.widget is None:
            return
        try:
            items = self._widget_selected_items()
            _prev_items = list(getattr(self.widget, "_items", []) or [])
            # 后台刷新偶发少返回一个选中项时，不要把挂件设备数短暂从 6 掉到 5：
            # 按配置里的选中顺序用上一轮条目补齐，避免条上数字/竖排高度抽搐。
            try:
                _wi = A.load_cfg().get("widget_items") or {}
                _order = ([("device", str(x)) for x in (_wi.get("devices") or [])
                           if str(x) not in ("None", "null", "")]
                          + [("scene", str(x)) for x in (_wi.get("scenes") or [])
                             if str(x) not in ("None", "null", "")])
                _old = list(getattr(self.widget, "_items", []) or [])
                _oldmap = {(str(x.get("kind") or "device"), str(x.get("key") or "")): x
                           for x in _old}
                _newmap = {(str(x.get("kind") or "device"), str(x.get("key") or "")): x
                           for x in items}
                _merged = []
                _seen = set()
                for _kind, _key in _order:
                    _k = (_kind, _key)
                    _it = _newmap.get(_k) or _oldmap.get(_k)
                    if _it is not None and _k not in _seen:
                        _seen.add(_k)
                        _merged.append(_it)
                if _merged:
                    items = _merged
            except Exception:
                log.debug("挂件目录稳定补齐失败", exc_info=True)
            # 场景条目状态为空，保留 on=False
            for it in items:
                if it["kind"] == "device":
                    vals = self.cache.get(str(it["key"])) or {}
                    it["props"] = dict(vals)
                    if "on" in vals:
                        it["on"] = _S.as_bool(vals.get("on"))
                    if it.get("control") == "position" and vals.get("position") is not None:
                        it["on"] = float(vals.get("position")) > 0
                    if it.get("sub") not in ("离线",):
                        it["sub"] = _DP.summary(
                            vals,
                            default=("已开启" if it.get("on") else
                                     ("点击查看" if it.get("control") == "none" else "已关闭")))
            self.widget.set_items(items)
            try:
                if len(_prev_items) != len(items):
                    _wi = A.load_cfg().get("widget_items") or {}
                    _want_keys = {str(x) for x in (_wi.get("devices") or [])}
                    _have_keys = {str(x.get("key") or "") for x in items}
                    log.info("挂件设备数变化 %d→%d 配置选中=%d 缺失=%s",
                             len(_prev_items), len(items), len(_want_keys),
                             sorted(_want_keys - _have_keys)[:6])
            except Exception:
                pass
            self._refresh_device_card()
        except Exception:
            log.debug("挂件刷新失败", exc_info=True)

    def _startup_widget(self):
        """启动时恢复挂件；应用锁未解锁时交给解锁流程，避免叠第二个解锁框。"""
        try:
            if not self._ui_unlocked():
                return
            # 启动 1.5s 后设备列表可能还没到（云端 39 台实测常要 2-3s）。
            # 没设备时 _ensure_widget 会误判"没选设备"并自动弹管理窗；
            # 先等设备列表，最多约 15 秒，到了再正常显示挂件。
            if not getattr(self, "_devs", None):
                _tries = int(getattr(self, "_startup_widget_retry", 0))
                if _tries < 15:
                    self._startup_widget_retry = _tries + 1
                    QTimer.singleShot(1000, self._startup_widget)
                    return
            self._startup_widget_retry = 0
            self._ensure_widget(True)
            self._restore_device_card()
        except Exception:
            log.debug("启动恢复挂件失败", exc_info=True)

    def _ensure_widget(self, show=True):
        if show and getattr(self, "_game_mode", False):
            # 启动/手动显示时已经在全屏：记进待恢复快照，退出全屏再显示
            if isinstance(getattr(self, "_game_saved", None), dict):
                self._game_saved["widget"] = True
            log.info("检测到全屏应用，挂件显示已延后")
            return
        if show and not self._guard_unlocked():
            return
        if self.widget is None:
            self.widget = DesktopWidget(parent=None)
            self.widget.itemClicked.connect(self._on_widget_item)
            self.widget.itemOpen.connect(self._on_widget_open)
            # 属性小窗的电源/亮度/色温/温度/开合控制以前根本没接线，点了没反应。
            self.widget.itemCommand.connect(self._on_widget_command)
            self.widget.itemPosition.connect(self._on_widget_position)
            self.widget.manageRequested.connect(self._manage_widget)
            self.widget.hideRequested.connect(self._hide_widget)
            self.widget.exitRequested.connect(self.quit)
            self.widget.moved.connect(self._save_widget_pos)
            self.widget.orientationChanged.connect(self._save_widget_vertical)
            cfg = A.load_cfg().get("widget_items") or {}
            self.widget.set_layout_opts(
                bool(cfg.get("vertical")),
                bool(cfg.get("autohide", True)),
                bool(cfg.get("hover_expand", True)),
                bool(cfg.get("click_expand", False)))
            self.widget.set_visual_opts(
                cfg.get("accent") or "blue", bool(cfg.get("glow", True)),
                cfg.get("density") or "standard")
            _pw = A.load_cfg().get("personalization") or {}
            self.widget.set_behavior_opts(
                bool(_pw.get("edge_snap", True)),
                int(_pw.get("edge_idle_sec") or 5),
                bool(_pw.get("detail_anim", True)))
            self._apply_widget_opacity(
                (A.load_cfg().get("personalization") or {}))
            pos = A.load_cfg().get("widget_pos") or []
            self._refresh_widget()
            try:
                if len(pos) == 2:
                    from PySide6.QtCore import QPoint as _QP
                    _px, _py = int(pos[0]), int(pos[1])
                    _scr = (self.app.screenAt(_QP(_px, _py))
                            or self.app.primaryScreen())
                    _av = _scr.availableGeometry()
                    _nx = max(_av.left(), min(_px, _av.right() - self.widget.width()))
                    _ny = max(_av.top(), min(_py, _av.bottom() - self.widget.height()))
                    self.widget.move(_nx, _ny)
                    if (_nx, _ny) != (_px, _py):
                        self._save_widget_pos(_nx, _ny)
                else:
                    scr = self.app.primaryScreen().availableGeometry()
                    self.widget.move(scr.right() - self.widget.width() - 40,
                                     scr.bottom() - self.widget.height() - 90)
            except Exception:
                pass
        if show:
            self._refresh_widget()
            if not self._widget_selected_items():
                # 以前这里静默 return：按钮点了完全没反应。
                # 没选设备时直接打开管理窗，并在托盘上方说明原因。
                self.widget.hide()
                self._toast("挂件里还没有设备：先选设备或场景")
                try:
                    from PySide6.QtCore import QTimer as _QT
                    _QT.singleShot(0, self._manage_widget)
                except Exception:
                    pass
                return
            if self.widget.isVisible():
                self.widget.raise_()
            else:
                try:
                    self.widget.show_faded()
                except Exception:
                    self.widget.show()
            try:
                self._update_tools()
            except Exception:
                pass

    def _save_widget_pos(self, x, y):
        try:
            cfg = A.load_cfg()
            cfg["widget_pos"] = [int(x), int(y)]
            A.save_cfg(cfg)
        except Exception:
            log.debug("保存挂件位置失败", exc_info=True)

    def _save_widget_vertical(self, vertical):
        try:
            cfg = A.load_cfg()
            wi = dict(cfg.get("widget_items") or {})
            wi["vertical"] = bool(vertical)
            cfg["widget_items"] = wi
            A.save_cfg(cfg)
            self._widget_cfg = wi
            self._toast("挂件已切换为%s" % ("竖向" if vertical else "横向"),
                        ok=True)
        except Exception:
            log.debug("保存挂件方向失败", exc_info=True)

    def _reset_window_geometry(self):
        try:
            if not self.win:
                return
            scr = self.app.primaryScreen()
            av = scr.availableGeometry() if scr else None
            if av is None:
                return
            w = min(1280, max(900, av.width() - 120))
            h = min(820, max(620, av.height() - 120))
            x = av.x() + (av.width() - w) // 2
            y = av.y() + (av.height() - h) // 2
            self.win.showNormal()
            self.win.setGeometry(x, y, w, h)
            self._save_window_geometry()
            try:
                _pg = getattr(self.win, "page_devices", None)
                if _pg is not None and hasattr(_pg, "reset_card_zoom"):
                    _pg.reset_card_zoom()
            except Exception:
                pass
            self._toast("窗口已恢复默认大小，卡片缩放已重置")
        except Exception:
            log.debug("重置窗口位置失败", exc_info=True)

    def _apply_shortcuts_enabled(self):
        try:
            on = bool(A.load_cfg().get("shortcuts_enabled", True))
            for sc in getattr(self, "_global_shortcuts", []) or []:
                sc.setEnabled(on)
        except Exception:
            log.debug("应用快捷键开关失败", exc_info=True)

    def _set_shortcuts_enabled(self, on):
        try:
            cfg = A.load_cfg()
            cfg["shortcuts_enabled"] = bool(on)
            A.save_cfg(cfg)
            self._apply_shortcuts_enabled()
            self._register_hotkeys()
            self._update_tools()
            self._toast("快捷键已开启" if on else "快捷键已关闭，界面按钮仍可用")
        except Exception:
            log.exception("切换快捷键开关失败")

    def _manual_refresh(self):
        try:
            if getattr(self.service, "is_refreshing", False):
                self._toast("正在刷新，请稍候")
                return
            try:
                _pg = getattr(self.win, "page_dashboard", None) if self.win else None
                if _pg is not None and not getattr(_pg, "_has_devices", False):
                    _pg.set_loading(True)
            except Exception:
                pass
            self.service.refresh()
            self._toast("正在刷新设备和场景…")
        except Exception:
            log.debug("手动刷新失败", exc_info=True)

    def _hide_to_tray(self):
        try:
            if self.win is not None:
                self.win.hide()
            self._tray_hint()
        except Exception:
            log.debug("隐藏到托盘失败", exc_info=True)

    def _hide_widget(self):
        if self.widget is not None:
            self.widget.hide()
        # 用户主动隐藏 = 下次启动也不要自动弹出来。
        # 同时清掉“全屏结束/解锁后恢复”两类运行期快照里的挂件标志，
        # 否则用户在游戏全屏或锁屏期间点了隐藏，恢复逻辑又把它放出来。
        for _snap_name in ("_game_saved", "_game_pending_restore"):
            _snap = getattr(self, _snap_name, None)
            if isinstance(_snap, dict):
                _snap["widget"] = False
        self._widget_was_visible_before_lock = False
        try:
            cfg = A.load_cfg()
            wi = dict(cfg.get("widget_items") or {})
            wi["auto_start"] = False
            wi["auto_start_migrated"] = True
            cfg["widget_items"] = wi
            A.save_cfg(cfg)
        except Exception:
            log.debug("保存挂件隐藏状态失败", exc_info=True)
        try:
            self._update_tools()
        except Exception:
            pass

    def _show_widget_remember(self):
        if not self._guard_unlocked():
            return
        try:
            cfg = A.load_cfg()
            wi = dict(cfg.get("widget_items") or {})
            wi["auto_start"] = True
            wi["auto_start_migrated"] = True
            cfg["widget_items"] = wi
            A.save_cfg(cfg)
        except Exception:
            log.debug("保存挂件显示状态失败", exc_info=True)
        self._ensure_widget(True)
        try:
            self._update_tools()
        except Exception:
            pass

    def _widget_auto_start(self):
        """挂件是否被用户允许随软件自动出现（缺省关闭）。"""
        try:
            wi = A.load_cfg().get("widget_items") or {}
            _v = wi.get("auto_start", False)
            if isinstance(_v, str):
                _on = _v.strip().lower() in ("1", "true", "on", "yes")
            else:
                _on = bool(_v)
            return bool(_on and (wi.get("devices") or wi.get("scenes")))
        except Exception:
            return False

    def _manage_widget(self, focus_devices=False):
        if not self._guard_unlocked():
            return
        _session_floats = []
        _initial_floats = list(A.load_cfg().get("desktop_floats") or [])
        try:
            devices, scenes = self._widget_catalog()
            cfg = A.load_cfg().get("widget_items") or {}
            opts = dict(cfg)
            try:
                opts["game_hide"] = bool((A.load_cfg().get("personalization") or {})
                                         .get("game_hide", False))
            except Exception:
                opts["game_hide"] = False
            _pg = getattr(self.win, "page_devices", None)
            opts["float_count"] = (len(getattr(self, "_desktop_floats", []) or [])
                                   + (1 if getattr(_pg, "_end_game", None) is not None else 0)
                                   + len(getattr(_pg, "_floats", []) or []))
            dlg = WidgetManager(devices, scenes,
                                cfg.get("devices") or [], cfg.get("scenes") or [],
                                rooms=self._rooms_list(),
                                opts=opts, parent=self.win)
            if focus_devices:
                try:
                    dlg.tabs.setCurrentIndex(0)
                except Exception:
                    pass
            self._widget_mgr = dlg
            dlg.floatAdd.connect(
                lambda kind: self._add_desktop_float(kind, _session_floats))
            dlg.floatClear.connect(self._clear_desktop_floats)
            try:
                _ok = dlg.exec()
            finally:
                self._widget_mgr = None
            if not _ok:
                # 管理窗里的“添加/清空”都是即时预览；取消恢复进入前快照。
                for _w in list(getattr(self, "_desktop_floats", []) or []):
                    try:
                        _w.close(); _w.deleteLater()
                    except Exception:
                        pass
                self._desktop_floats = []
                self._restore_desktop_float_records(_initial_floats)
            if _ok:
                data = dlg.result_data()
                data["auto_start_migrated"] = True
                _make_card = bool(data.pop("make_card", False))
                _gh = data.pop("game_hide", None)
                c = A.load_cfg()
                c["widget_items"] = data
                if _gh is not None:
                    _pers = dict(c.get("personalization") or {})
                    _pers["game_hide"] = bool(_gh)
                    c["personalization"] = _pers
                A.save_cfg(c)
                try:
                    self._check_game_mode()
                    self._update_tools()
                except Exception:
                    pass
                if self.widget is not None:
                    self.widget.set_layout_opts(
                        data.get("vertical", False),
                        data.get("autohide", True),
                        data.get("hover_expand", True),
                        data.get("click_expand", False))
                    self.widget.set_visual_opts(
                        data.get("accent") or "blue",
                        bool(data.get("glow", True)),
                        data.get("density") or "standard")
                # 单设备桌面卡也跟着同一主题色，不再只有控制小条变。
                try:
                    if getattr(self, "_device_card", None) is not None:
                        self._device_card.set_accent(data.get("accent") or "blue")
                except Exception:
                    pass
                if not (data.get("devices") or data.get("scenes")):
                    if self.widget is not None:
                        self.widget.hide()
                    self._toast("没有选择设备或场景，挂件已隐藏")
                elif not data.get("auto_start", False):
                    # “启动软件时自动显示挂件”没勾选时，保存后当前窗口也立即收起，
                    # 不再出现“取消勾选了却还一直挂在桌面上”的反直觉行为。
                    self._hide_widget()
                    self._toast("设置已保存，挂件已收起（不会随软件自动显示）", ok=True)
                else:
                    self._ensure_widget(True)
                    self._refresh_widget()
                if _make_card:
                    try:
                        _want = {str(x) for x in (data.get("devices") or [])
                                 if str(x) not in ("None", "null", "")}
                        _devs, _ = self._widget_catalog()
                        # 必须选可控设备；只读设备生成卡没有可用控件。
                        _item = next((d for d in _devs
                                      if str(d.get("did") or d.get("key")) in _want
                                      and str(d.get("control") or "none") in ("power", "position")),
                                     None)
                        if _item is not None:
                            self._add_device_card(_item)
                        else:
                            self._toast("没有可生成悬浮卡的可控设备")
                    except Exception:
                        log.debug("生成单设备悬浮卡失败", exc_info=True)
        except Exception:
            log.exception("管理挂件失败")

    def _float_add_pos(self, index, rect):
        from PySide6.QtCore import QPoint
        _off = (int(index) % 6) * 28
        _x = rect.center().x() - 130 + _off
        _y = rect.center().y() - 52 + _off
        _nx, _ny = self._clamp_float_pos(_x, _y, 260, 104)
        return QPoint(_nx, _ny)

    def _set_dashboard_style(self, style):
        try:
            style = "promo" if str(style) == "promo" else "classic"
            cfg = A.load_cfg(); cfg["dashboard_style"] = style; A.save_cfg(cfg)
            pg = getattr(self.win, "page_dashboard", None) if self.win else None
            if pg is not None:
                pg.set_style(style)
            self._toast("总览样式已切换")
        except Exception:
            log.exception("切换总览样式失败")

    def _open_device_card_picker(self):
        if not self._guard_unlocked():
            return
        try:
            devices, _scenes = self._widget_catalog()
            usable = [d for d in devices
                      if str(d.get("control") or "none") in ("power", "position")]
            if not usable:
                self._toast("没有可控制设备，先刷新设备列表")
                return
            from device_float import DeviceCardPicker
            dlg = DeviceCardPicker(usable, self.win)
            if dlg.exec() and dlg.selected_item():
                self._add_device_card(dlg.selected_item())
        except Exception:
            log.exception("打开设备悬浮卡选择失败")

    def _add_device_card(self, item, restore=False):
        try:
            from device_float import DeviceFloatCard
            if not isinstance(item, dict):
                return
            did = str(item.get("did") or item.get("key") or "")
            if not did:
                return
            old = getattr(self, "_device_card", None)
            if old is not None:
                try:
                    old.close(); old.deleteLater()
                except Exception:
                    pass
            w = DeviceFloatCard(item, None)
            try:
                w.set_accent((A.load_cfg().get("widget_items") or {}).get(
                    "accent") or "blue")
            except Exception:
                pass
            name = str(item.get("name") or "设备")
            w.powerRequested.connect(
                lambda on, k=did, n=name: self._on_widget_item("device", k, n, on))
            w.valueRequested.connect(
                lambda prop, val, k=did: self._on_widget_command("device", k, prop, val))
            # 不再连接 openRequested：单设备卡不允许跳主窗。
            w.powerRequested.connect(
                lambda _on, c=w: QTimer.singleShot(1100, self._refresh_device_card))
            w.valueRequested.connect(
                lambda _p, _v, c=w: QTimer.singleShot(1100, self._refresh_device_card))
            w.removed.connect(self._drop_device_card)
            w.moved.connect(self._save_device_card)
            rec = (A.load_cfg().get("device_float") or {}) if restore else {}
            if restore and isinstance(rec, dict) and rec.get("x") is not None:
                x, y = int(rec.get("x", 100)), int(rec.get("y", 100))
                nx, ny = self._clamp_float_pos(x, y, w.width(), w.height())
                w.move(nx, ny)
            else:
                scr = self.app.primaryScreen().availableGeometry()
                x = scr.right() - w.width() - 48
                y = scr.top() + 120
                nx, ny = self._clamp_float_pos(x, y, w.width(), w.height())
                w.move(nx, ny)
            self._device_card = w
            w.show(); w.raise_()
            if not restore:
                self._save_device_card()
        except Exception:
            log.exception("创建设备悬浮卡失败")

    def _save_device_card(self):
        try:
            w = getattr(self, "_device_card", None)
            if w is None:
                return
            did = str((w.item or {}).get("did") or (w.item or {}).get("key") or "")
            if not did:
                return
            cfg = A.load_cfg()
            cfg["device_float"] = {"did": did, "x": int(w.x()), "y": int(w.y())}
            A.save_cfg(cfg)
        except Exception:
            log.debug("保存设备悬浮卡失败", exc_info=True)

    def _drop_device_card(self):
        try:
            w = getattr(self, "_device_card", None)
            self._device_card = None
            if w is not None:
                try: w.close()
                except Exception: pass
                try: w.deleteLater()
                except Exception: pass
            cfg = A.load_cfg(); cfg["device_float"] = {}; A.save_cfg(cfg)
        except Exception:
            log.debug("移除设备悬浮卡失败", exc_info=True)

    def _restore_device_card(self):
        try:
            rec = A.load_cfg().get("device_float") or {}
            did = str(rec.get("did") or "")
            if not did or getattr(self, "_device_card", None) is not None:
                return
            devices, _ = self._widget_catalog()
            item = next((d for d in devices if str(d.get("did") or d.get("key")) == did), None)
            if item is not None:
                self._add_device_card(item, restore=True)
        except Exception:
            log.debug("恢复设备悬浮卡失败", exc_info=True)

    def _refresh_device_card(self):
        try:
            w = getattr(self, "_device_card", None)
            if w is None:
                return
            did = str((w.item or {}).get("did") or (w.item or {}).get("key") or "")
            devices, _ = self._widget_catalog()
            item = next((d for d in devices if str(d.get("did") or d.get("key")) == did), None)
            if item is not None:
                w.set_item(item)
        except Exception:
            pass

    def _open_device_widget(self):
        """直达设备控制挂件：已选设备就直接显示，否则打开管理器的设备页。"""
        if not self._guard_unlocked():
            return
        try:
            if self._widget_selected_items():
                # 这是用户主动“打开挂件”的入口，记住显示意愿；
                # 与工具页的「显示挂件」和「隐藏挂件」使用同一套状态。
                self._show_widget_remember()
            else:
                self._manage_widget(focus_devices=True)
        except Exception:
            log.exception("打开设备控制挂件失败")

    def _add_desktop_float(self, kind, session=None):
        try:
            from floating_game import FloatingGame
            from PySide6.QtCore import QPoint
            from PySide6.QtWidgets import QApplication
            scr = QApplication.primaryScreen().availableGeometry()
            _n = len(getattr(self, "_desktop_floats", []) or [])
            pos = self._float_add_pos(_n, scr)
            w = FloatingGame(str(kind), None, pos, desktop=True)
            w.moved.connect(self._save_desktop_floats)
            w.removed.connect(lambda _w=None, x=w: self._drop_desktop_float(x))
            w.show(); w.raise_()
            if not hasattr(self, "_desktop_floats"):
                self._desktop_floats = []
            self._desktop_floats.append(w)
            if session is not None:
                session.append(w)
            self._save_desktop_floats()
        except Exception:
            log.exception("添加桌面小部件失败")

    def _save_desktop_floats(self):
        try:
            arr = []
            for w in getattr(self, "_desktop_floats", []) or []:
                try:
                    _nx, _ny = self._clamp_float_pos(
                        w.x(), w.y(), w.width(), w.height())
                    if (_nx, _ny) != (w.x(), w.y()):
                        w.move(_nx, _ny)
                    arr.append({"variant": getattr(w, "variant", "status"),
                                "x": int(_nx), "y": int(_ny)})
                except Exception:
                    pass
            # 恢复失败的记录不能因为一次保存被抹掉。
            for _rec in list(getattr(self, "_failed_desktop_float_records", []) or []):
                if isinstance(_rec, dict):
                    arr.append(dict(_rec))
            cfg = A.load_cfg(); cfg["desktop_floats"] = arr; A.save_cfg(cfg)
        except Exception:
            pass

    def _clear_desktop_floats(self, persist=True):
        # 退登/会话重置也要收掉窗口，但绝不能因此把用户的悬浮层记录删掉。
        log.info("清理桌面小部件 persist=%s", persist)
        try:
            self.win.page_devices.clear_all_floats(notify=False)
        except Exception:
            pass
        for w in list(getattr(self, "_desktop_floats", []) or []):
            try:
                w.close(); w.deleteLater()
            except Exception:
                pass
        self._desktop_floats = []
        self._failed_desktop_float_records = []
        if persist:
            self._save_desktop_floats()

    def _drop_desktop_float(self, w):
        log.info("移除桌面小部件 variant=%s", getattr(w, "variant", "?"))
        try:
            if w in getattr(self, "_desktop_floats", []):
                self._desktop_floats.remove(w)
        except Exception:
            pass
        self._save_desktop_floats()

    def _clamp_float_pos(self, x, y, w, h):
        try:
            from PySide6.QtWidgets import QApplication as _QA
            from PySide6.QtCore import QPoint as _QP
            _scr = (_QA.screenAt(_QP(int(x), int(y)))
                    or _QA.primaryScreen())
            _av = _scr.availableGeometry()
            return (max(_av.left(), min(int(x), _av.right() - int(w))),
                    max(_av.top(), min(int(y), _av.bottom() - int(h))))
        except Exception:
            return int(x), int(y)

    def _restore_desktop_float_records(self, records):
        from floating_game import FloatingGame
        from PySide6.QtCore import QPoint
        if not hasattr(self, "_desktop_floats"):
            self._desktop_floats = []
        _failed = []
        for rec in list(records or []):
            if not isinstance(rec, dict):
                continue
            try:
                _px = int(rec.get("x", 100)); _py = int(rec.get("y", 100))
                w = FloatingGame(str(rec.get("variant") or "status"), None,
                                 QPoint(_px, _py), desktop=True)
                try:
                    _nx, _ny = self._clamp_float_pos(
                        _px, _py, w.width(), w.height())
                    w.move(_nx, _ny)
                except Exception:
                    pass
                w.moved.connect(self._save_desktop_floats)
                w.removed.connect(lambda _w=None, x=w: self._drop_desktop_float(x))
                if getattr(self, "_game_mode", False):
                    w.hide()
                    if not hasattr(self, "_game_floats_hidden"):
                        self._game_floats_hidden = []
                    self._game_floats_hidden.append(w)
                else:
                    w.show(); w.raise_()
                self._desktop_floats.append(w)
            except Exception:
                _failed.append(rec)
                log.warning("恢复桌面小部件失败 variant=%s",
                            rec.get("variant") if isinstance(rec, dict) else "?",
                            exc_info=True)
        self._failed_desktop_float_records = _failed
        # 恢复阶段禁止回写：调用方只在真正成功后才允许保存。
        return not _failed

    def _restore_desktop_floats(self):
        if getattr(self, "_desktop_restored", False):
            return
        if not self._ui_unlocked():
            return
        records = A.load_cfg().get("desktop_floats") or []
        if not records:
            self._desktop_restored = True
            return
        try:
            _ok = self._restore_desktop_float_records(records)
        except Exception:
            _ok = False
            log.warning("恢复桌面小部件异常", exc_info=True)
        if _ok:
            self._desktop_restored = True
            self._desktop_restore_attempts = 0
            return
        # 已成功的窗口保留；只重试失败记录，绝不回写配置。
        _retry = list(getattr(self, "_failed_desktop_float_records", []) or [])
        _n = int(getattr(self, "_desktop_restore_attempts", 0) or 0) + 1
        self._desktop_restore_attempts = _n
        if _n <= 3 and _retry:
            from PySide6.QtCore import QTimer as _QT
            _QT.singleShot(
                1000, lambda recs=_retry: self._retry_desktop_float_restore(recs))
        else:
            log.warning("桌面小部件恢复失败 3 次，保留配置等待下次启动")

    def _retry_desktop_float_restore(self, records):
        if getattr(self, "_desktop_restored", False):
            return
        try:
            _ok = self._restore_desktop_float_records(records)
        except Exception:
            _ok = False
            log.warning("重试恢复桌面小部件异常", exc_info=True)
        if _ok:
            self._desktop_restored = True
            self._desktop_restore_attempts = 0
            return
        _retry = list(getattr(self, "_failed_desktop_float_records", []) or [])
        _n = int(getattr(self, "_desktop_restore_attempts", 0) or 0) + 1
        self._desktop_restore_attempts = _n
        if _n <= 3 and _retry:
            from PySide6.QtCore import QTimer as _QT
            _QT.singleShot(
                1000, lambda recs=_retry: self._retry_desktop_float_restore(recs))

    def _rooms_list(self):
        try:
            import json
            cfg = A.load_cfg()
            rooms = cfg.get("rooms") or []
            if rooms:
                return [str(r) for r in rooms]
        except Exception:
            pass
        rs = []
        for d in self._devs:
            r = str(d.get("room") or "").strip()
            if r and r not in rs:
                rs.append(r)
        return rs

    def _on_widget_open(self, kind, key, name):
        """点挂件正文：先确保主窗可见，再打开设备控制面板，不切换开关。"""
        if kind == "scene":
            self._toast("场景请点右侧「执」按钮执行")
            return
        try:
            self._show_window()
        except Exception:
            log.debug("挂件唤出主窗失败", exc_info=True)
        self._open_by_did(str(key))

    def _on_widget_item(self, kind, key, name, on):
        if kind == "scene":
            self._run_scene_by_id(key)
            return
        # 窗帘/开合设备没有 on 属性，必须写 target-position；
        # 之前一律写 on，米家会直接抛“不支持的属性: on”。
        try:
            item = next((d for d in self._widget_catalog()[0]
                         if str(d.get("key")) == str(key)), None)
            if item is not None and str(item.get("control")) == "position":
                self._toggle_widget_position(key, name)
                return
        except Exception:
            pass
        # 挂件也是真实控制入口：先确认设备还在当前账号里
        try:
            _dev = next((d for d in self._devs
                         if str(d.get("did")) == str(key)), None)
            _item = next((d for d in self._widget_catalog()[0]
                          if str(d.get("key")) == str(key)), None)
            if _dev is None and _item is None:
                self._toast("%s 不在当前设备列表，控制已取消" % name)
                return
            if ((_dev is not None and not A.is_online(_dev))
                    or (_dev is None and _item is not None
                        and _item.get("online") is not None
                        and not A.is_online(_item))):
                self._toast("%s 当前离线，控制已取消" % name)
                return
        except Exception:
            pass
        # 挂件也是真实控制入口，必须尊重「二次确认」设置；
        # 需要确认时先把主窗叫出来，避免确认框落在隐藏窗口后面。
        if isinstance(on, str):
            on = on.strip().lower() in ("1", "true", "on", "yes")
        else:
            on = bool(on)
        self._on_dashboard_toggle(key, name, on)
        QTimer.singleShot(300, self._refresh_widget)

    def _on_widget_command(self, kind, key, prop, value):
        if kind != "device":
            return
        if os.environ.get("JIAMI_READONLY") == "1":
            self._toast("只读保护已开启，先到「工具」页关闭")
            return
        try:
            dev = next((d for d in self._devs
                        if str(d.get("did")) == str(key)), None) or {}
            item = {}
            try:
                item = next((d for d in self._widget_catalog()[0]
                             if str(d.get("key")) == str(key)), None) or {}
            except Exception:
                item = {}
            name = str(item.get("name") or dev.get("name") or "设备")
            if not dev and not item:
                self._toast("%s 不在当前设备列表，控制已取消" % name)
                return
            if ((dev and not A.is_online(dev))
                    or (not dev and item.get("online") is not None
                        and not A.is_online(item))):
                self._toast("%s 当前离线，控制已取消" % name)
                return
            if prop == "on":
                self._on_widget_item(kind, key, name, bool(value))
                return
            if prop == "position":
                self._on_widget_position(kind, key, int(value))
                return
            import device_spec as _DS
            caps = _DS.safe_parse(dev, self.cache.get(str(key)) or {})
            if prop == "brightness":
                real = str(getattr(caps, "brightness", "") or "brightness")
                _bl = "亮度 %d%%" % int(value)
                for _c in ((item.get("choices") or {}).get("brightness") or []):
                    if int(_c[0]) == int(value):
                        _bl = "亮度 %s" % (str(_c[1] or "") or str(_c[0]))
                        break
                label = "%s：%s" % (name, _bl)
            elif prop == "color_temp":
                real = str(getattr(caps, "color_temp", "") or "color-temperature")
                label = "%s：色温 %dK" % (name, int(value))
            elif prop == "fan":
                real = str(getattr(caps, "fan", "") or "fan-level")
                _fl = "风速 %s" % int(value)
                for _c in ((item.get("choices") or {}).get("fan") or []):
                    try:
                        if int(_c[0]) == int(value):
                            _fl = "风速 %s" % (
                                str(_c[1] or "") or str(_c[0]))
                            break
                    except Exception:
                        continue
                label = "%s：%s" % (name, _fl)
            else:
                real = str(getattr(caps, "target_temp", "") or "target_temperature")
                label = "%s：%.1f°C" % (name, float(value))
            _old_num = (self.cache.get(str(key)) or {}).get(real)
            if not hasattr(self, "_dashboard_fallback"):
                self._dashboard_fallback = {}
            self._dashboard_fallback[str(key)] = (_old_num, value, real)
            _cache0 = self.cache.setdefault(str(key), {})
            _cache0[real] = value
            # 界面读的是 worker 的短标签（fan/temp/color_temp）；同步写一份，
            # 否则滑杆拉完 900ms 刷新会先弹回旧值，直到云端下轮返回。
            _alias = {"temp": "temp", "fan": "fan",
                      "color_temp": "color_temp", "brightness": "brightness"
                      }.get(prop)
            if _alias:
                _cache0[_alias] = value
            try:
                import time as _t
                self._recent_writes[str(key)] = (real, value, _t.time())
            except Exception:
                pass
            self.service.toggle(str(key), name, real, value, label=label)
            self._toast("已提交：%s" % label)
            QTimer.singleShot(900, self._refresh_widget)
        except Exception:
            log.exception("挂件二级控制失败")
            self._toast("控制失败，请打开设备页重试")

    def _on_widget_position(self, kind, key, value):
        if kind != "device":
            return
        if os.environ.get("JIAMI_READONLY") == "1":
            self._toast("只读保护已开启，先到「工具」页关闭")
            return
        try:
            value = max(0, min(100, int(value)))
            _dev0 = next((d for d in self._devs
                          if str(d.get("did")) == str(key)), None)
            item = {}
            try:
                item = next((d for d in self._widget_catalog()[0]
                             if str(d.get("key")) == str(key)), None) or {}
            except Exception:
                item = {}
            if _dev0 is None and not item:
                self._toast("设备不在当前设备列表，控制已取消")
                return
            if ((_dev0 is not None and not A.is_online(_dev0))
                    or (_dev0 is None and item.get("online") is not None
                        and not A.is_online(item))):
                self._toast("设备当前离线，控制已取消")
                return
            name = str(item.get("name") or "窗帘")
            if self._toggle_needs_confirm(key):
                if not self._ask_toggle_confirm(name, value > 0):
                    return
            _old_pos = (self.cache.get(str(key)) or {}).get("target_position")
            if not hasattr(self, "_dashboard_fallback"):
                self._dashboard_fallback = {}
            self._dashboard_fallback[str(key)] = (_old_pos, value, "target_position")
            self.cache.setdefault(str(key), {})["target_position"] = value
            try:
                import time as _t
                self._recent_writes[str(key)] = ("target_position", value, _t.time())
            except Exception:
                pass
            self.service.toggle(str(key), name, "target_position", value)
            self._toast("%s：已提交开合 %d%%" % (name, value))
            QTimer.singleShot(900, self._refresh_widget)
        except Exception:
            log.exception("挂件位置控制失败")
            self._toast("开合控制失败")

    def _toggle_widget_position(self, did, name):
        if os.environ.get("JIAMI_READONLY") == "1":
            self._toast("只读保护已开启，先到「工具」页关闭")
            return
        try:
            _dev0 = next((d for d in self._devs
                          if str(d.get("did")) == str(did)), None)
            item = {}
            try:
                item = next((d for d in self._widget_catalog()[0]
                             if str(d.get("key")) == str(did)), None) or {}
            except Exception:
                item = {}
            if _dev0 is None and not item:
                self._toast("设备不在当前设备列表，控制已取消")
                return
            if ((_dev0 is not None and not A.is_online(_dev0))
                    or (_dev0 is None and item.get("online") is not None
                        and not A.is_online(item))):
                self._toast("%s 当前离线，控制已取消" % name)
                return
            vals = self.cache.get(str(did)) or {}
            cur = vals.get("position", vals.get("target_position", 0)) or 0
            target = 0 if float(cur) > 0 else 100
            if self._toggle_needs_confirm(did):
                if not self._ask_toggle_confirm(name, target > 0):
                    return
            _old_pos = (self.cache.get(str(did)) or {}).get("target_position")
            if not hasattr(self, "_dashboard_fallback"):
                self._dashboard_fallback = {}
            self._dashboard_fallback[str(did)] = (_old_pos, target, "target_position")
            self.cache.setdefault(str(did), {})["target_position"] = target
            try:
                import time as _t
                self._recent_writes[str(did)] = ("target_position", target, _t.time())
            except Exception:
                pass
            self.service.toggle(str(did), str(name), "target_position", target)
            self._toast("%s：已提交%s" % (name, "打开" if target else "关闭"))
            QTimer.singleShot(900, self._refresh_widget)
        except Exception:
            log.exception("窗帘挂件控制失败")
            self._toast("窗帘控制失败")

    def _run_scene_by_id(self, sid, quiet=False):
        try:
            sid = str(sid)
            if sid.startswith("local:"):
                import scene_store
                lid = sid.split(":", 1)[1]
                sc = next((x for x in scene_store.all_scenes()
                           if str(x.get("id")) == lid), None)
                if sc:
                    return self._run_scene(
                        {"scene_id": sid, "name": sc.get("name"),
                         "local": True, "actions": sc.get("actions") or []})
                if not quiet:
                    self._toast("场景已不存在，可能已被删除")
                return False
            sc = next((x for x in (self._scenes or [])
                       if str(x.get("scene_id") or x.get("id")) == sid), None)
            if sc:
                return self._run_scene(sc) is not False
            if not quiet:
                self._toast("场景已不存在，可能已被删除")
            return False
        except Exception:
            log.exception("执行场景失败")
            return False

    # ---------- 定时任务 ----------
    def _open_schedules(self):
        if not self._guard_unlocked():
            return
        try:
            devices = [{"did": d["key"], "name": d["name"]}
                       for d in self._widget_catalog()[0]]
            scenes = [{"id": s["key"], "name": s["name"]}
                      for s in self._widget_catalog()[1]]
            cfg = A.load_cfg()
            dlg = ScheduleDialog(cfg.get("schedules") or [], devices, scenes,
                                 parent=self.win)
            self._sched_dlg = dlg
            try:
                _ok = dlg.exec()
            finally:
                self._sched_dlg = None
            if _ok:
                data = dlg.result_data()
                cfg = A.load_cfg()
                cfg["schedules"] = data
                A.save_cfg(cfg)
                if getattr(self, "sched", None) is not None:
                    self.sched.set_schedules(data)
        except Exception:
            log.exception("定时任务窗口失败")

    def _schedule_retry(self, item, msg):
        try:
            sid = str(item.get("id") or "")
            if not sid:
                return
            sched = getattr(self, "sched", None)
            if sched is not None:
                try:
                    sched.last.pop(sid, None)
                    sched._last = {}
                except Exception:
                    pass
            cfg = A.load_cfg()
            cfg["sched_last"] = dict(getattr(sched, "last", {}) or {})
            A.save_cfg(cfg)
            warned = getattr(self, "_sched_retry_warned", None)
            if warned is None:
                warned = set()
                self._sched_retry_warned = warned
            if sid not in warned:
                warned.add(sid)
                self._toast(msg)
        except Exception:
            pass

    def _on_schedule_fire(self, item):
        try:
            try:
                c = A.load_cfg()
                c["sched_last"] = dict(getattr(self.sched, "last", {}) or {})
                A.save_cfg(c)
            except Exception:
                pass
            log.info("执行定时：%s %s -> %s", item.get("kind"),
                     item.get("target"), item.get("action"))
            kind = str(item.get("kind") or "device")
            target = str(item.get("target") or "")
            name = str(item.get("name") or "")
            action = str(item.get("action") or "on")
            if kind == "scene" or action == "run":
                if not self._run_scene_by_id(target, quiet=True):
                    self._schedule_retry(
                        item, "定时场景不存在，稍后重试")
                    return
                try:
                    _warned = getattr(self, "_sched_retry_warned", None)
                    if _warned is not None:
                        _warned.discard(str(item.get("id") or ""))
                except Exception:
                    pass
            else:
                if not any(str(d.get("did")) == target for d in (self._devs or [])):
                    self._schedule_retry(
                        item, "%s 已不在设备列表，定时稍后重试" % (name or target))
                    return
                if self._on_dashboard_toggle(
                        target, name, action == "on", confirm=False) is False:
                    self._schedule_retry(item, "定时控制未执行，稍后重试")
                    return
                try:
                    _warned = getattr(self, "_sched_retry_warned", None)
                    if _warned is not None:
                        _warned.discard(str(item.get("id") or ""))
                except Exception:
                    pass
        except Exception:
            log.exception("定时任务执行失败")
            try:
                self._schedule_retry(item, "定时执行异常，稍后重试")
            except Exception:
                pass

    def _palette_catalog(self):
        devs = []
        try:
            rooms = {str(d.get("did")): str(d.get("room") or "") for d in self._devs}
            for it in self._dashboard_controls():
                devs.append({"did": str(it.get("did")), "name": str(it.get("name")),
                             "room": rooms.get(str(it.get("did")), "")})
        except Exception:
            pass
        scenes = []
        try:
            import scene_store
            for sc in scene_store.all_scenes():
                scenes.append({"id": "local:" + str(sc.get("id")),
                               "name": str(sc.get("name") or "本地场景"), "local": True})
        except Exception:
            pass
        for sc in (self._scenes or []):
            sid = str(sc.get("scene_id") or sc.get("id") or "")
            if sid:
                scenes.append({"id": sid, "name": str(sc.get("name") or "场景"),
                               "local": False})
        return devs, scenes

    def _open_command_window(self):
        try:
            _lk = A.load_cfg().get("app_lock") or {}
            if _lk.get("enabled") and not getattr(self, "_unlocked", False):
                return
            if self._cmd_win is not None:
                try:
                    self._cmd_win.close()
                except Exception:
                    pass
            _va = bool(A.load_cfg().get("voice_auto", True))
            w = CommandWindow(self._palette_catalog, None, auto_voice=_va)
            w.chosen.connect(lambda kind, key, act: self._run_command(kind, key, act))
            self._cmd_win = w
            w.center_on(None)
            w.show()
            w.raise_()
            w.activateWindow()
        except Exception:
            log.exception("口令窗打开失败")

    def _set_voice_auto(self, on):
        try:
            cfg = A.load_cfg()
            cfg["voice_auto"] = bool(on)
            A.save_cfg(cfg)
            self._toast("口令台将自动开始语音" if on else "口令台改为手动开始语音")
        except Exception:
            log.exception("保存语音开关失败")

    def _set_command_hotkey(self, combo):
        try:
            _combo = str(combo or "").strip()
            if _combo.lower().replace(" ", "") == "shift+q":
                self._toast("Shift+Q 太常用；请用 Ctrl / Alt / Win 组合，例如 Ctrl+Alt+Q")
                try:
                    self.win.page_tools.set_command_hotkey(
                        A.load_cfg().get("command_hotkey") or "ctrl+alt+q")
                except Exception:
                    pass
                return
            cfg = A.load_cfg()
            cfg["command_hotkey"] = _combo
            A.save_cfg(cfg)
            self._register_hotkeys()
            try:
                self.win.page_tools.set_command_hotkey(str(combo or ""))
            except Exception:
                pass
        except Exception:
            log.exception("保存口令快捷键失败")

    def _cmd_finish(self, ok, text):
        try:
            w = getattr(self, "_cmd_win", None)
            if w is not None and w.isVisible():
                w.finish(bool(ok), str(text))
        except Exception:
            pass

    def _run_command(self, kind, key, action):
        try:
            if kind == "scene":
                if not self._run_scene_by_id(key):
                    self._cmd_finish(False, "场景不存在，未执行")
                    return
                QTimer.singleShot(1400, lambda: self._cmd_finish(
                    True, "场景已提交执行"))
            else:
                if self._on_dashboard_toggle(
                        key, "", action == "on", confirm=True) is False:
                    self._cmd_finish(False, "设备不在列表或控制被取消")
                    return
                QTimer.singleShot(300, self._refresh_widget)
        except Exception:
            log.exception("一句话命令执行失败")
            self._cmd_finish(False, "命令执行失败")

    def _feed_tools_commands(self, pg):
        try:
            now = __import__("time").time()
            if now - getattr(self, "_cmd_feed_ts", 0) < 60:
                return
            self._cmd_feed_ts = now
            pg.cmd.set_provider(self._palette_catalog)
            devs, scenes = self._palette_catalog()
            pg.cmd.set_commands(devs, scenes)
            pg.cmd.refresh()
        except Exception:
            log.debug("命令卡数据失败", exc_info=True)

    def _unlock_startup(self):
        try:
            if getattr(self, "_unlocked", False):
                return
            if getattr(self, "_unlock_dialog", None) is not None:
                return
            lock = A.load_cfg().get("app_lock") or {}
            if not lock.get("enabled"):
                self._unlocked = True
                return
            dlg = _LOCK.UnlockDialog(lock, self.win)
            self._unlock_dialog = dlg
            try:
                ok = dlg.show_centered()
            finally:
                self._unlock_dialog = None
            if ok:
                self._unlocked = True
                self._restore_widget_after_lock()
                QTimer.singleShot(800, self._maybe_onboarding)
            elif getattr(dlg, "forgot", False):
                if not self._reset_lock_relogin():
                    self.quit()
            else:
                self.quit()
        except Exception:
            log.exception("应用锁解锁失败")

    def _reset_lock_relogin(self):
        """忘记密码：清本地锁 + 清会话，回到扫码登录；不提供万能密码。"""
        try:
            from PySide6.QtWidgets import QMessageBox
            r = QMessageBox.question(
                self.win or None, "重置应用锁",
                "应用密码无法找回，只能清除本地密码并重新扫码登录。设备配置、房间、场景不会删除。继续重置吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return False
            cfg = A.load_cfg()
            cfg["app_lock"] = {"enabled": False}
            A.save_cfg(cfg)
            self._unlocked = True
            self.logout()
            return True
        except Exception:
            log.exception("重置应用锁失败")
            return False

    def _toggle_tray_dnd(self, checked):
        try:
            self._dnd_until = (__import__("time").time() + 1800) if checked else 0.0
            if checked:
                self._dnd_timer.start(1800 * 1000)
            else:
                self._dnd_timer.stop()
            self.tray.showMessage(
                "嘉米智控",
                "免打扰已开启 30 分钟" if checked else "免打扰已关闭",
                QSystemTrayIcon.MessageIcon.Information, 2500)
        except Exception:
            pass

    def _dnd_expired(self):
        try:
            self._dnd_until = 0.0
            if getattr(self, "_tray_dnd_action", None) is not None:
                self._tray_dnd_action.blockSignals(True)
                self._tray_dnd_action.setChecked(False)
                self._tray_dnd_action.blockSignals(False)
            self.tray.showMessage("嘉米智控", "免打扰已结束",
                                  QSystemTrayIcon.MessageIcon.Information, 2500)
        except Exception:
            pass

    def _open_observation(self):
        if not self._guard_unlocked():
            return
        try:
            page = getattr(self.win, "page_dashboard", None) if self.win else None
            if page is not None and getattr(page, "_has_devices", False):
                page._toggle_obs()
        except Exception:
            log.debug("快捷键打开观测失败", exc_info=True)

    def _lock_now(self):
        try:
            if not bool((A.load_cfg().get("app_lock") or {}).get("enabled")):
                self._toast("应用锁未开启：请到「工具 → 应用锁」设置密码")
                return
            self._unlocked = False
            self._widget_was_visible_before_lock = bool(
                self.widget is not None and self.widget.isVisible())
            if self.widget is not None:
                self.widget.hide()
            try:
                self._floats_locked_visible = []
                for _fw in list(getattr(self, "_desktop_floats", []) or []):
                    try:
                        if _fw.isVisible():
                            self._floats_locked_visible.append(_fw)
                            _fw.hide()
                    except Exception:
                        pass
            except Exception:
                self._floats_locked_visible = []
            try:
                if getattr(self, "_cmd_win", None) is not None:
                    self._cmd_win.close()
                    self._cmd_win = None
            except Exception:
                pass
            try:
                if getattr(self, "_widget_mgr", None) is not None:
                    self._widget_mgr.close()
                    self._widget_mgr = None
            except Exception:
                pass
            try:
                from PySide6.QtWidgets import QApplication as _QApp
                _modal = _QApp.activeModalWidget()
                if _modal is not None and _modal is not self.win:
                    _modal.close()
            except Exception:
                pass
            self._obs_locked_visible = False
            try:
                _pg = getattr(self.win, "page_dashboard", None) if self.win else None
                _ov = getattr(_pg, "_obs_overlay", None) if _pg else None
                if _ov is not None and _ov.isVisible():
                    self._obs_locked_visible = True
                    _ov.hide()
            except Exception:
                pass
            try:
                self._update_tools()
            except Exception:
                pass
            if self.win:
                self.win.hide()
            self._toast("已锁定：双击托盘图标解锁")
        except Exception:
            pass

    _AUTOSTART_NAME = "JiaMiControl"

    def _autostart_command(self):
        import sys as _sys
        exe = str(_sys.executable or "")
        if getattr(_sys, "frozen", False):
            # PyInstaller 打包的 exe 不接受也不依赖脚本路径；只需要带引号的 exe。
            return '"%s"' % exe
        if exe.lower().endswith("python.exe"):
            exe = exe[:-10] + "pythonw.exe"
        script = str(Path(__file__).resolve())
        return '\"%s\" \"%s\"' % (exe, script)

    def _autostart_enabled(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                val, _t = winreg.QueryValueEx(k, self._AUTOSTART_NAME)
                path = str(val or "").strip()
                if not path:
                    return False
                # 只判非空会把旧安装路径/已移动 exe 的残留也当“已开启”；要和当前 exe 对得上。
                try:
                    exe = self._autostart_command().split('"')[1]
                    return path.lower().startswith(('"%s"' % exe).lower())
                except Exception:
                    return True
        except Exception:
            return False

    def _set_game_hide(self, on):
        try:
            cfg = A.load_cfg()
            p = dict(cfg.get("personalization") or {})
            p["game_hide"] = bool(on)
            cfg["personalization"] = p
            A.save_cfg(cfg)
            if not bool(on) and getattr(self, "_game_mode", False):
                self._exit_game_mode()
            elif bool(on):
                self._check_game_mode()
            self._update_tools()
            self._toast("全屏守卫已%s" % ("开启" if on else "关闭"), ok=True)
        except Exception:
            log.exception("切换全屏守卫失败")

    def _set_auto_start(self, on):
        try:
            import winreg
            path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0,
                                    winreg.KEY_SET_VALUE) as k:
                if on:
                    winreg.SetValueEx(k, self._AUTOSTART_NAME, 0,
                                      winreg.REG_SZ, self._autostart_command())
                else:
                    try:
                        winreg.DeleteValue(k, self._AUTOSTART_NAME)
                    except FileNotFoundError:
                        pass
            self._update_tools()
            self._toast("已开启开机自启" if on else "已关闭开机自启")
        except Exception:
            log.exception("设置开机自启失败")
            self._toast("设置失败：没有权限写注册表", ok=False)
            self._update_tools()

    def _set_readonly(self, on):
        try:
            cfg = A.load_cfg()
            cfg["readonly_mode"] = bool(on)
            A.save_cfg(cfg)
            if on:
                os.environ["JIAMI_READONLY"] = "1"
            else:
                os.environ.pop("JIAMI_READONLY", None)
            self._update_tools()
            self._toast("只读保护已开启，所有控制将被拦截" if on else "只读保护已关闭")
        except Exception:
            log.exception("切换只读失败")

    def _set_app_lock(self, on):
        try:
            cfg = A.load_cfg()
            cur = cfg.get("app_lock") or {}
            if on:
                dlg = _LOCK.SetPasswordDialog(self.win)
                pw = ""
                if dlg.show_centered():
                    pw = dlg.password()
                if not pw:
                    self._update_tools()
                    return
                rec = _LOCK.make_hash(pw)
                rec["enabled"] = True
                rec["mode"] = dlg.mode() if hasattr(dlg, "mode") else "launch"
                cfg["app_lock"] = rec
            else:
                if not cur.get("enabled"):
                    self._update_tools()
                    return
                dlg = _LOCK.UnlockDialog(cur, self.win, title="关闭应用锁",
                                         sub="输入当前密码", cancel_text="取消",
                                         allow_forgot=False)
                if not dlg.show_centered():
                    self._update_tools()
                    return
                cfg["app_lock"] = {"enabled": False}
            A.save_cfg(cfg)
            self._update_tools()
            self._toast("应用锁已开启" if on else "应用锁已关闭")
        except Exception:
            log.exception("应用锁设置失败")

    def _set_lock_mode(self, mode):
        try:
            mode = "close" if str(mode) == "close" else "launch"
            cfg = A.load_cfg()
            cur = cfg.get("app_lock") or {}
            if not cur.get("enabled"):
                self._update_tools()
                return
            cur["mode"] = mode
            cfg["app_lock"] = cur
            A.save_cfg(cfg)
            self._toast("锁定时机：" + ("每次关闭窗口" if mode == "close" else "退出应用后"))
        except Exception:
            log.exception("切换锁定时机失败")

    def _change_password(self):
        try:
            cfg = A.load_cfg()
            cur = cfg.get("app_lock") or {}
            if cur.get("enabled"):
                dlg = _LOCK.UnlockDialog(cur, self.win, title="修改应用密码",
                                         sub="先输入当前密码", cancel_text="取消",
                                         allow_forgot=False)
                if not dlg.show_centered():
                    return
            dlg = _LOCK.SetPasswordDialog(self.win, title="修改应用密码",
                                          sub="输入新密码",
                                          mode=str(cur.get("mode") or "launch"))
            if not dlg.show_centered() or not dlg.password():
                return
            rec = _LOCK.make_hash(dlg.password())
            rec["enabled"] = True
            rec["mode"] = dlg.mode() if hasattr(dlg, "mode") else str(cur.get("mode") or "launch")
            cfg["app_lock"] = rec
            A.save_cfg(cfg)
            self._toast("应用密码已更新")
        except Exception:
            log.exception("修改密码失败")

    def _bind_tools(self):
        try:
            # 左下角品牌名（深色模式下面那个「嘉米智控」）也能打开关于与安全面板。
            self.win.aboutRequested.connect(self._open_about)
            pg = getattr(self.win, "page_tools", None) if self.win else None
            if pg is None:
                return
            pg.widgetShow.connect(lambda: (self._show_widget_remember(),
                                        self._update_tools()))
            pg.widgetHide.connect(lambda: (self._hide_widget(), self._update_tools()))
            pg.widgetManage.connect(self._manage_widget)
            pg.deviceWidgetRequested.connect(self._open_device_widget)
            pg.deviceCardRequested.connect(self._open_device_card_picker)
            pg.dashboardStyleChanged.connect(self._set_dashboard_style)
            pg.schedulesOpen.connect(self._open_schedules)
            pg.readonlyToggled.connect(self._set_readonly)
            pg.lockToggled.connect(self._set_app_lock)
            pg.autoStartToggled.connect(self._set_auto_start)
            pg.gameHideToggled.connect(self._set_game_hide)
            pg.shortcutsToggled.connect(self._set_shortcuts_enabled)
            pg.lockModeChanged.connect(self._set_lock_mode)
            pg.diagnoseRequested.connect(self._open_diagnose)
            pg.recordsRequested.connect(self._open_records)
            pg.dataFolderRequested.connect(self._open_data_folder)
            pg.logFileRequested.connect(self._open_log_file)
            pg.backupRequested.connect(self._backup_config)
            pg.sponsorRequested.connect(self._open_sponsor)
            pg.aboutRequested.connect(self._open_about)
            pg.personalizeRequested.connect(self._open_personalize)
            pg.demoRequested.connect(self._open_demo)
            pg.passwordChange.connect(self._change_password)
            pg.cmd.run.connect(self._run_command)
            pg.cmd.hotkeyChanged.connect(self._set_command_hotkey)
            pg.cmd.voiceAutoChanged.connect(self._set_voice_auto)
            try:
                pg.cmd.set_voice_auto(bool(A.load_cfg().get("voice_auto", True)))
            except Exception:
                pass
            try:
                _hk0 = (A.load_cfg().get("command_hotkey") or "")
                pg.cmd.set_hotkey(_hk0)
                pg.set_command_hotkey(_hk0)
            except Exception:
                pass
            _pers = (A.load_cfg().get("personalization") or {})
            pg.set_personalization(_pers)
            try:
                self.win.apply_personalization(_pers)
            except Exception:
                pass
            pg.cmd.set_provider(self._palette_catalog)
            devs, scenes = self._palette_catalog()
            pg.cmd.set_commands(devs, scenes)
            pg.cmd.refresh()
            self._update_tools()
            QTimer.singleShot(1200, self._update_tools)
        except Exception:
            log.exception("工具页接线失败")

    def _is_online(self, did):
        for d in self._devs:
            if str(d.get("did")) == str(did):
                return A.is_online(d)
        return False

    def _next_schedule_text(self):
        try:
            import time as _t
            items = (self.sched.schedules if getattr(self, "sched", None) else []) or []
            if not items:
                return ""
            now = _t.localtime()
            best = None
            for s in items:
                hh, mm = (str(s.get("time") or "00:00").split(":") + ["0"])[:2]
                minute = int(hh) * 60 + int(mm)
                rep = str(s.get("repeat") or "daily")
                for add in range(0, 8):
                    t = _t.localtime(_t.time() + add * 86400)
                    if add == 0 and t.tm_hour * 60 + t.tm_min >= minute:
                        continue
                    if rep == "weekday" and t.tm_wday >= 5:
                        continue
                    if rep == "once" and str(s.get("date") or "") != _t.strftime("%Y-%m-%d", t):
                        continue
                    when = _t.strftime("%H:%M", t) if add == 0 else (
                        "明天 " + _t.strftime("%H:%M", t) if add == 1
                        else _t.strftime("%m-%d %H:%M", t))
                    if best is None or (add, minute) < best[0]:
                        best = ((add, minute), when)
                    break
            return best[1] if best else ""
        except Exception:
            return ""

    def _update_tools(self):
        try:
            pg = getattr(self.win, "page_tools", None) if self.win else None
            if pg is None:
                return
            vis = bool(self.widget is not None and self.widget.isVisible())
            _cfg = A.load_cfg()
            n = len((_cfg.get("schedules") or []))
            self._feed_tools_commands(pg)
            _lock = (_cfg.get("app_lock") or {})
            _lock_on = bool(_lock.get("enabled"))
            try:
                if getattr(self, "_tray_lock_action", None) is not None:
                    self._tray_lock_action.setEnabled(_lock_on)
            except Exception:
                pass
            pg.set_status(widget_visible=vis, schedules=n,
                          readonly=(os.environ.get("JIAMI_READONLY") == "1"),
                          devices=len(self._devs),
                          online=sum(1 for d in self._devs if A.is_online(d)),
                          next_text=self._next_schedule_text(),
                          lock_enabled=_lock_on,
                          lock_mode=str(_lock.get("mode") or "launch"),
                          offline=sum(1 for d in self._devs if not A.is_online(d)),
                          auto_start=self._autostart_enabled(),
                          widget_auto=self._widget_auto_start(),
                          shortcuts_enabled=bool((A.load_cfg().get("shortcuts_enabled", True))))
        except Exception:
            log.debug("工具页状态刷新失败", exc_info=True)

    def _ensure_tray(self):
        if self.tray is not None or not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon_path = Path(__file__).with_name("assets") / "app.ico"
        icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon()
        self.tray = QSystemTrayIcon(icon, self.app)
        menu = QMenu()
        menu.addAction("显示嘉米智控").triggered.connect(self._show_window)
        menu.addAction("观测模式").triggered.connect(self._open_observation)
        menu.addAction("刷新设备").triggered.connect(self._manual_refresh)
        menu.addAction("调整外观…").triggered.connect(self._open_personalize)
        menu.addAction("显示桌面挂件").triggered.connect(self._show_widget_remember)
        menu.addAction("管理挂件…").triggered.connect(self._manage_widget)
        menu.addAction("定时任务…").triggered.connect(self._open_schedules)
        menu.addAction("隐藏挂件（下次启动不显示）").triggered.connect(self._hide_widget)
        self._tray_dnd_action = menu.addAction("免打扰 30 分钟")
        self._tray_dnd_action.setCheckable(True)
        self._tray_dnd_action.triggered.connect(self._toggle_tray_dnd)
        self._tray_lock_action = menu.addAction("锁定应用")
        self._tray_lock_action.triggered.connect(self._lock_now)
        menu.addSeparator()
        menu.addAction("退出").triggered.connect(self.quit)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("嘉米智控 · 米家设备桌面控制端")
        self.tray.activated.connect(
            lambda r: self._show_window() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    def _tray_hint(self):
        """第一次收进托盘：弹气泡告诉用户程序还在；close 模式同时上锁。"""
        cfg = A.load_cfg()
        try:
            _lk = cfg.get("app_lock") or {}
            if _lk.get("enabled") and str(_lk.get("mode") or "launch") == "close":
                self._unlocked = False
        except Exception:
            pass
        if cfg.get("tray_hint_shown"):
            return
        cfg["tray_hint_shown"] = True
        A.save_cfg(cfg)
        try:
            if self.tray is not None:
                self.tray.showMessage("嘉米智控仍在运行",
                                      "窗口已收进右下角托盘，双击图标即可恢复；右键可退出。",
                                      QSystemTrayIcon.MessageIcon.Information, 6000)
        except Exception:
            log.debug("托盘气泡失败")
        if self.win:
            try:
                from qfluentwidgets import InfoBar, InfoBarPosition
                InfoBar.info(APP_NAME,
                             "已最小化到右下角托盘，双击图标可恢复窗口",
                             duration=4200, position=InfoBarPosition.TOP_RIGHT,
                             parent=self.win)
            except Exception:
                pass

    def activate(self):
        """从托盘 / 再次双击快捷方式时把窗口叫回来"""
        try:
            if self.win:
                self.win.page_devices.end_drag()
        except Exception:
            pass
        target = self.win or getattr(self, "login", None)
        if target is None:
            return
        try:
            # 关键：最小化的窗口 isVisible() 仍然是 True，
            # 之前用 isVisible 判断会跳过 showNormal，导致怎么点都唤不回来
            from PySide6.QtCore import Qt as _Qt
            if target.isMinimized() or not target.isVisible():
                target.setWindowState(
                    (target.windowState() & ~_Qt.WindowState.WindowMinimized)
                    | _Qt.WindowState.WindowActive)
                target.showNormal()
            target.show()
            target.raise_()
            target.activateWindow()
            if target is self.win:
                self.win.page_devices.set_loading(True)
                QTimer.singleShot(160, self._hide_loading)
        except Exception:
            log.exception("唤醒窗口失败")

    def _restore_floats_after_lock(self):
        try:
            if not getattr(self, "_desktop_restored", False):
                QTimer.singleShot(0, self._restore_desktop_floats)
            if getattr(self, "_game_mode", False):
                # 锁定期间用户又进了全屏：锁屏前可见的浮窗先并进全屏隐藏队列，
                # 等退出全屏再恢复，别在游戏上面弹出来。
                _pending = list(getattr(self, "_game_floats_hidden", []) or [])
                for _fw in list(getattr(self, "_floats_locked_visible", []) or []):
                    if _fw not in _pending:
                        _pending.append(_fw)
                self._game_floats_hidden = _pending
                self._floats_locked_visible = []
                self._restore_obs_after_lock()
                return
            if getattr(self, "_game_floats_hidden", None):
                self._restore_game_floats()
            for _fw in list(getattr(self, "_floats_locked_visible", []) or []):
                try:
                    if self._ui_unlocked():
                        _fw.show()
                        _fw.raise_()
                except Exception:
                    pass
            self._floats_locked_visible = []
            self._restore_obs_after_lock()
        except Exception:
            pass

    def _restore_obs_after_lock(self):
        if not getattr(self, "_obs_locked_visible", False):
            return
        self._obs_locked_visible = False
        if getattr(self, "_game_mode", False):
            if isinstance(getattr(self, "_game_saved", None), dict):
                self._game_saved["obs"] = True
            return
        if not self._ui_unlocked():
            return

        def _reopen():
            try:
                page = getattr(self.win, "page_dashboard", None) if self.win else None
                ov = getattr(page, "_obs_overlay", None) if page else None
                if page is not None and ov is not None and not ov.isVisible():
                    page._toggle_obs()
            except Exception:
                log.debug("解锁后恢复观测失败", exc_info=True)

        QTimer.singleShot(0, _reopen)

    def _restore_widget_after_lock(self):
        if getattr(self, "_game_pending_restore", None):
            # 全屏待恢复优先，避免这里再 ensure 一次导致双次显示/双提示
            self._widget_was_visible_before_lock = False
            QTimer.singleShot(0, self._restore_after_fullscreen)
            try:
                self._update_tools()
            except Exception:
                pass
            self._restore_floats_after_lock()
            return
        _was = bool(getattr(self, "_widget_was_visible_before_lock", False))
        self._widget_was_visible_before_lock = False
        _wanted = _was
        if not _wanted:
            try:
                # 与启动判断共用同一套解析（含字符串 "false" 之类的手改配置）。
                _wanted = bool(self._widget_auto_start())
            except Exception:
                _wanted = False
        if getattr(self, "_game_mode", False):
            # 全屏期间不能真 show；把“解锁后应恢复”写进待恢复快照，
            # 退出全屏时由 _restore_after_fullscreen 统一恢复。
            if _wanted and isinstance(getattr(self, "_game_saved", None), dict):
                self._game_saved["widget"] = True
            try:
                self._update_tools()
            except Exception:
                pass
            self._restore_floats_after_lock()
            return
        try:
            if _wanted:
                self._ensure_widget(True)
            self._update_tools()
        except Exception:
            log.debug("解锁后恢复挂件失败", exc_info=True)
        self._restore_floats_after_lock()

    def _show_window(self):
        try:
            lock = (A.load_cfg().get("app_lock") or {})
            if lock.get("enabled") and not getattr(self, "_unlocked", False):
                if getattr(self, "_unlock_dialog", None) is not None:
                    try:
                        self._unlock_dialog.raise_()
                        self._unlock_dialog.activateWindow()
                    except Exception:
                        pass
                    return
                dlg = _LOCK.UnlockDialog(lock, self.win)
                self._unlock_dialog = dlg
                try:
                    ok = dlg.show_centered()
                finally:
                    self._unlock_dialog = None
                if not ok:
                    if getattr(dlg, "forgot", False):
                        if not self._reset_lock_relogin() and self.win:
                            self.win.hide()
                    return
                self._unlocked = True
                self._restore_widget_after_lock()
        except Exception:
            log.debug("解锁检查失败", exc_info=True)
        self.activate()
        self._ensure_window_visible()
        # Qt 有时把“系统最小化”当成仍然可见，showNormal 不会生效；
        # 第二次双击快捷方式/点托盘时，必须从 Win32 层恢复一次。
        try:
            if sys.platform == "win32" and self.win is not None:
                import ctypes
                hwnd = int(self.win.winId())
                u = ctypes.windll.user32
                if u.IsIconic(hwnd) or not u.IsWindowVisible(hwnd):
                    u.ShowWindow(hwnd, 9)      # SW_RESTORE
                u.SetForegroundWindow(hwnd)
        except Exception:
            log.debug("Win32 恢复窗口失败", exc_info=True)
        self._on_window_activated()

    # ---------- 退出 ----------
    def logout(self, confirm=True):
        """退登闭环：停表 → 关所有弹窗 → 清 keyring → 清内存 → 弹回扫码"""
        # 退登只清米家账号凭据和内存状态；config.json、布局、挂件、
        # 定时、应用锁、onboarding_version 都保留，重新扫码后继续用。
        if confirm:
            try:
                from PySide6.QtWidgets import QMessageBox
                r = QMessageBox.question(
                    self.win, "退出登录",
                    "退出会清除本机的新手引导进度，重新扫码登录后会重新进入引导。\n"
                    "设备布局、个性化、挂件、定时任务和应用锁仍保留。\n\n确定退出登录？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No)
                if r != QMessageBox.StandardButton.Yes:
                    return
            except Exception:
                pass
        self.timer.stop()                       # 停所有定时刷新
        self.service.is_refreshing = False
        self._pending.clear()
        # 关掉所有弹窗/抽屉/遮罩，避免引用已销毁窗口
        self._close_drawer()
        self._mask = None
        self._close_all_popups()
        try:
            if getattr(self, "_panel", None) is not None:
                self._panel.shutdown()
                self._panel = None
        except Exception:
            pass
        A.clear_auth(self.api)                  # keyring + 内存 token + HTTP Cookie 三清
        # 重建一套干净对象，杜绝残留会话让二维码登录"秒登回去"
        try:
            self.api = A.make_api()
            self.ctrl = A.Controller(self.api)
            try:
                import device_spec as _spec
                _spec.bind_controller(self.ctrl)
            except Exception:
                pass
            self.service.api = self.api
            self.service.ctrl = self.ctrl
            self.service.PROPS.clear()
            self.service.DEVS.clear()
            self.service._devices_fp = None
            self._devs = []
            self._known_dids = set()
            self._specs_seeded = False
            self.cache.clear()
            for _attr, _empty in (
                    ("_recent_writes", {}),
                    ("_dashboard_fallback", {}),
                    ("_type_fallback", {}),
                    ("_sched_retry_warned", set()),
                    ("_slider_busy", set())):
                try:
                    getattr(self, _attr).clear()
                except Exception:
                    try:
                        setattr(self, _attr, _empty)
                    except Exception:
                        pass
            self._mass_baseline_online = 0
            self._room_filter = None
            self._kind_dids = None
            self._kind_filter = None
            self._online_only = False
            self._type_filter = None
            self.layout = __import__("layout_store").LayoutStore()
            self.link_groups = self._normalize_groups(A.load_cfg().get("link_groups"))
        except Exception:
            log.exception("退登重建状态失败")
        self._unlocked = False
        # 退登时必须把挂件、悬浮小部件、口令窗、引导层一起收掉；
        # 只 hide 主窗会留下桌面设备卡，二维码后面还能看到“设备界面”。
        try:
            if self.widget is not None:
                self.widget.hide()
                self.widget.deleteLater()
                self.widget = None
            if self._cmd_win is not None:
                self._cmd_win.close()
                self._cmd_win = None
            # 只收窗口，不写配置；否则退登会把桌面时钟记录抹成 []。
            self._clear_desktop_floats(persist=False)
            self._desktop_restored = False
            old_ob = getattr(self, "_onboarding", None)
            if old_ob is not None:
                old_ob.close()
                self._onboarding = None
        except Exception:
            log.debug("退登清理挂件失败", exc_info=True)
        if self.win:
            self.win.hide()
            self.win.setEnabled(False)
            self.win.setWindowOpacity(0.0)
            self.win.deleteLater()
            self.win = None
            # 让 hide/deleteLater 立刻落到屏幕上，再弹二维码
            try:
                self.app.processEvents()
            except Exception:
                pass
        # 用户要求：退出登录后重新扫码，要重新走新手引导。
        try:
            cfg = A.load_cfg()
            cfg["onboarding_version"] = 0
            A.save_cfg(cfg)
            self._suppress_onboarding = False
        except Exception:
            log.debug("重置引导进度失败", exc_info=True)
        try:
            if getattr(self, "login", None) is not None:
                self.login.close()
                self.login = None
        except Exception:
            pass
        self.show_login()

    def quit(self):
        try:
            self._game_timer.stop()
        except Exception:
            pass
        self._save_window_geometry()
        try:
            if self.widget is not None:
                self.widget.hide()
                self.widget.deleteLater()
                self.widget = None
            if self._cmd_win is not None:
                self._cmd_win.close()
                self._cmd_win = None
            if getattr(self, "_widget_mgr", None) is not None:
                self._widget_mgr.close()
                self._widget_mgr = None
            _modal = QApplication.activeModalWidget()
            if _modal is not None and _modal is not self.win:
                _modal.close()
        except Exception:
            pass
        self.timer.stop()
        try:
            self.api.auth_data = {}
        except Exception:
            pass
        if self.tray:
            self.tray.hide()
        self.app.quit()


class SingleInstanceGuard:
    """单实例 + 唤醒：第二次双击快捷方式时，把已有窗口叫回前台。

    只用 QLockFile 会出现"双击没反应"：新进程检测到锁就退出，
    而旧进程还缩在托盘里，用户以为软件坏了。
    这里加一条本地 socket 通道，新进程通知老进程 show 一下。
    """

    NAME = "jiami_control_ipc"

    def __init__(self, on_activate=None):
        from PySide6.QtNetwork import QLocalServer, QLocalSocket
        self.on_activate = on_activate
        self.server = None
        self.ok = False

        # 先试探有没有人在跑
        sock = QLocalSocket()
        sock.connectToServer(self.NAME)
        if sock.waitForConnected(1200):
            try:
                sock.write(b"show")
                sock.flush()
                sock.waitForBytesWritten(400)
            except Exception:
                log.debug("唤醒消息发送失败")
            sock.disconnectFromServer()
            log.info("已有实例在运行 → 请求唤醒窗口")
            return

        QLocalServer.removeServer(self.NAME)
        self.server = QLocalServer()
        if not self.server.listen(self.NAME):
            log.warning("单实例通道监听失败：%s", self.server.errorString())
            return
        self.server.newConnection.connect(self._on_conn)
        self.ok = True

    def _on_conn(self):
        try:
            conn = self.server.nextPendingConnection()
            if conn is None:
                return
            conn.readyRead.connect(lambda c=conn: self._read(c))
            conn.disconnected.connect(conn.deleteLater)
        except Exception:
            log.exception("处理唤醒连接失败")

    def _read(self, conn):
        try:
            conn.readAll()
        except Exception:
            pass
        if self.on_activate:
            try:
                self.on_activate()      # 把窗口叫回前台
            except Exception:
                log.exception("唤醒窗口失败")

    def release(self):
        try:
            if self.server is not None:
                self.server.close()
        except Exception:
            pass


_SINGLE_LOCK = None


def main():
    enable_high_dpi()
    # 单实例：多开会让小米刷新 token 互相作废，直接把登录踢掉
    # 单实例由下面的 QLocalServer/QLocalSocket 统一处理：
    # 旧版 QLockFile 抢锁失败会直接 return，第二个进程根本没机会唤醒窗口。
    app = QApplication(sys.argv)
    try:
        _ip = (Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
               / "assets" / "app.ico")
        if _ip.exists():
            app.setWindowIcon(QIcon(str(_ip)))
    except Exception:
        pass
    # 品牌主色：更深的蓝，选中态/开关/链接在浅色下更清楚
    try:
        from qfluentwidgets import setThemeColor, isDarkTheme as _idt
        setThemeColor("#60A5FA" if _idt() else "#1D4ED8")
    except Exception:
        pass
    # 全局字体：Microsoft YaHei UI（深色背景下锐利不发虚）
    try:
        from PySide6.QtGui import QFontDatabase
        fams = set(QFontDatabase.families())
        pick = next((n for n in ("Microsoft YaHei UI", "Microsoft YaHei",
                                 "Noto Sans CJK SC", "Source Han Sans SC",
                                 "Segoe UI", "Arial") if n in fams), None)
        if pick:
            f = app.font()
            f.setFamily(pick)
            app.setFont(f)
    except Exception:
        pass
    setup_logging()
    _enable_faulthandler()
    install_excepthook()
    # 应用保存的主题
    try:
        from qfluentwidgets import setTheme, Theme
        cfg = A.load_cfg()
        setTheme(Theme.DARK if cfg.get("theme") == "dark" else Theme.LIGHT)
    except Exception:
        pass
    # 统一 tooltip 配色，避免鼠标停在卡片上出现系统主题黑块
    try:
        from qfluentwidgets import isDarkTheme as _idt2
        if _idt2():
            _tip_css = ("QToolTip{background:#1E2228;color:#F2F5FA;"
                        "border:1px solid #3A404C;padding:6px 8px;}")
        else:
            _tip_css = ("QToolTip{background:#FFFFFF;color:#111827;"
                        "border:1px solid #E5E7EB;padding:6px 8px;}")
        app.setStyleSheet((app.styleSheet() or "") + _tip_css)
    except Exception:
        pass
    holder = {}
    guard = SingleInstanceGuard(
        on_activate=lambda: (holder.get("app") and holder["app"]._show_window()))
    if not guard.ok:
        # 已在运行：直接退出，绝不多开抢会话
        log.warning("检测到另一个嘉米智控实例，本次退出")
        try:
            from qfluentwidgets import InfoBar, InfoBarPosition
        except Exception:
            pass
        app.quit()
        return
    flow = App(app)
    holder["app"] = flow
    flow.start()
    try:
        code = app.exec()
    finally:
        guard.release()
    sys.exit(code)


if __name__ == "__main__":
    main()
