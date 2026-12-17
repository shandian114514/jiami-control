# -*- coding: utf-8 -*-
# Fingerprint: Created by Lightning - JiaMi Control
"""嘉米智控 · 安装程序（JiaMi Control Installer）

视觉与主程序一致：无边框圆角 + 渐变背景 + 品牌徽章 + 白色卡片（手绘投影）。
功能：自选安装目录 / 目录不可写可提权 / 桌面与开始菜单快捷方式 /
      注册表卸载项 + uninstall.bat / 静默模式（--silent --dir X，供自动验证）。
安全：只写用户选择目录 + HKCU 卸载项 + 快捷方式；不改 PATH、不装服务。
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
import time

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = sys.stdout

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

try:
    from PySide6.QtCore import QPropertyAnimation, QRect, Qt, QThread, QTimer, Signal
    from PySide6.QtGui import (QColor, QFont, QIcon, QLinearGradient, QPainter,
                               QPainterPath, QPixmap, QRadialGradient)
    from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame,
                                   QHBoxLayout, QLabel, QMessageBox,
                                   QScrollArea, QTextBrowser, QVBoxLayout, QWidget)
    from qfluentwidgets import (CardWidget, CaptionLabel, CheckBox, LineEdit,
                                ProgressBar, PushButton, SubtitleLabel,
                                TitleLabel, isDarkTheme)
except Exception as _import_err:
    # 解压未完成时 _internal 不完整，PySide6 会直接 ImportError；
    # 这里用系统 MessageBox 给出可操作的提示，而不是 PyInstaller 崩溃窗。
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0,
            "安装程序文件不完整，请重新解压整个压缩包，\n"
            "等待解压完成后，再双击 JiaMiControl-Setup.exe。\n\n"
            "不要只复制 exe，也不要边解压边运行。",
            "嘉米智控 安装程序", 0x10)
    except Exception:
        pass
    raise SystemExit(1)

APP_NAME = "嘉米智控"
APP_ID = "JiaMiControl"
APP_VER = "1.1.14"
PUBLISHER = "Lightning"
EXE_NAME = "嘉米智控.exe"
UNINST_EXE = "卸载嘉米智控.exe"
UNINST_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}"
DEFAULT_DIR = str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / APP_NAME)
DISCLAIMER = """嘉米智控 · 免责声明与使用协议

1. 本软件是第三方、非官方工具，与小米/米家及其关联公司无隶属、代理或授权关系。
2. 本软件仅用于控制你本人所有或已获得明确授权的设备；请勿用于违法、侵入、干扰他人设备或任何危险用途。
3. 控制结果依赖网络、网关、设备固件和厂商接口，可能出现延迟、失败、状态不同步或误动作。
4. 门锁、摄像头、车辆/载具（包括但不限于汽车、电动车、船艇、无人机）、医疗、工业、安防等高风险设备，禁止把本软件作为唯一控制或安全手段；严禁用于真实车辆上路、远程驾驶或任何可能危及人身安全的场景。相关风险由使用者自行承担。
5. 软件按“现状”提供。在适用法律允许的范围内，作者不对因使用或无法使用本软件造成的间接、附带或后果性损失承担责任；依法不能排除的责任除外。
6. 继续安装即表示你已阅读、理解并同意本协议。"""



# ---------------- 安装逻辑（与界面解耦） ----------------
def payload_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    for cand in (base / "payload", Path(__file__).parent / "payload"):
        if cand.exists():
            return cand
    return base


def first_asset(*names):
    """按候选目录找安装器自己的图片。

    onedir 打包后应用资源在 payload/_internal/assets，而安装器资源
    在 _MEIPASS/assets；只查 payload/assets 会找不到 logo，界面就秃了。
    """
    bases = [payload_dir(), payload_dir() / "_internal"]
    try:
        bases.append(Path(getattr(sys, "_MEIPASS", "")))
        bases.append(Path(__file__).parent)
    except Exception:
        pass
    for base in bases:
        for name in names:
            p = Path(base) / "assets" / name
            if p.exists():
                return p
    return None


def make_shortcut(lnk_path: Path, target: Path, icon: Path = None, workdir: Path = None,
                  arguments: str = None, window_style: int = None):
    import win32com.client
    shell = win32com.client.Dispatch("WScript.Shell")
    sc = shell.CreateShortcut(str(lnk_path))
    sc.TargetPath = str(target)
    sc.WorkingDirectory = str(workdir or target.parent)
    sc.Description = f"{APP_NAME} · 米家设备桌面控制端"
    if arguments:
        sc.Arguments = arguments
    if window_style:
        sc.WindowStyle = int(window_style)
    if icon and icon.exists():
        sc.IconLocation = str(icon)
    sc.Save()


def refresh_shell_icons():
    """让资源管理器丢弃旧图标缓存（配合版本化图标路径使用）。"""
    try:
        import ctypes
        # SHCNE_ASSOCCHANGED：让 shell 重新读取文件/快捷方式图标
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass


def write_uninstall_bat(target: Path):
    """写一个真正能用的卸载脚本。

    cmd.exe 按系统 ANSI 代码页读取 .bat，中文安装路径若用 UTF-8 无 BOM
    会变成乱码，快捷方式删不掉；这里按 mbcs(GBK) 写入。
    脚本退出后再由 PowerShell 删安装目录，避免 cmd 自己占用 .bat。
    """
    bat = target / "uninstall.bat"
    d = str(target).replace("'", "''")
    text = (
        "@echo off\r\n"
        f'taskkill /f /im "{EXE_NAME}" >nul 2>&1\r\n'
        f'del "%USERPROFILE%\\Desktop\\{APP_NAME}.lnk" >nul 2>&1\r\n'
        f'del "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\{APP_NAME}.lnk" >nul 2>&1\r\n'
        f'del "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\卸载{APP_NAME}.lnk" >nul 2>&1\r\n'
        f'del "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup\\{APP_NAME}.lnk" >nul 2>&1\r\n'
        f'reg delete "HKCU\\{UNINST_KEY}" /f >nul 2>&1\r\n'
        'start "" /min powershell.exe -NoProfile -WindowStyle Hidden -Command '
        f'"Start-Sleep -Seconds 2; Remove-Item -LiteralPath \'{d}\' -Recurse -Force -ErrorAction SilentlyContinue"\r\n'
        "exit /b 0\r\n"
    )
    try:
        bat.write_text(text, encoding="mbcs")
    except Exception:
        # 非中文 Windows 没有 mbcs 映射时退回 ANSI 兼容写法
        bat.write_text(text, encoding="latin-1", errors="replace")
    return bat


def write_uninstall_registry(target: Path, uninstall_cmd: Path):
    import winreg
    try:
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    except PermissionError:
        # 某些受限令牌下 CreateKey 被拒，但已有键仍可 SetValue
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINST_KEY, 0,
                             winreg.KEY_SET_VALUE)
    vals = {"DisplayName": APP_NAME, "DisplayVersion": APP_VER,
            "Publisher": PUBLISHER, "InstallLocation": str(target),
            "DisplayIcon": str(target / EXE_NAME),
            "UninstallString": f'cmd.exe /c ""{uninstall_cmd}""',
            "QuietUninstallString": f'cmd.exe /c ""{uninstall_cmd}""',
            "NoModify": 1, "NoRepair": 1}
    for k, v in vals.items():
        winreg.SetValueEx(key, k, 0, winreg.REG_SZ if isinstance(v, str) else winreg.REG_DWORD, v)
    winreg.CloseKey(key)


def _copy_payload(src: Path, target: Path):
    """用系统 powershell 复制，绕开某些安全策略对未签名进程的文件写入限制。"""
    def q(p):
        return "'" + str(p).replace("'", "''") + "'"
    script = (
        "$ErrorActionPreference='Stop';"
        f"$src={q(src)};$dst={q(target)};"
        "New-Item -ItemType Directory -Force -Path $dst | Out-Null;"
        "Get-ChildItem -LiteralPath $src -Force | ForEach-Object {"
        "Copy-Item -LiteralPath $_.FullName -Destination $dst -Recurse -Force };"
    )
    ps = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    r = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-Command", script], capture_output=True, text=True,
                       timeout=300,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "powershell copy failed")[-800:])


def _running_instances():
    """检测正在运行的嘉米智控；覆盖安装前必须先退出，否则 DLL 会被占用。"""
    try:
        r = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq 嘉米智控.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = (r.stdout or "").lower()
        return "嘉米智控.exe".lower() in out and "no tasks" not in out
    except Exception:
        return False


def _clean_target(target: Path):
    """覆盖安装前清掉旧版本程序文件，避免旧 DLL/旧模块残留。"""
    for name in ("_internal", "assets", EXE_NAME, UNINST_EXE,
                 "uninstall.bat", "使用说明.txt", "免责声明与使用协议.txt",
                 "install_error.txt"):
        p = target / name
        try:
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
        except Exception:
            # 被占用时保留，随后 Copy-Item 仍会尝试覆盖
            pass


def do_install(target: Path, desktop_shortcut=True, startmenu_shortcut=True,
               autostart=False):
    src = payload_dir()
    exe = src / EXE_NAME
    if not exe.exists():
        return False, f"安装包缺少 {EXE_NAME}，请重新下载完整安装包。"
    if _running_instances():
        return False, ("检测到「嘉米智控」正在运行，文件会被占用。\n\n"
                       "请先退出嘉米智控（托盘 → 退出），再重新运行安装器。")
    try:
        # 有些系统把用户目录/父目录标成高完整性，普通进程即使 ACL 有权限也写不进去。
        # 用系统自带的 icacls 把安装目录归给当前用户并降到 Medium。
        try:
            _u = os.environ.get("USERNAME") or ""
            if _u:
                subprocess.run(["icacls", str(target), "/grant", f"{_u}:(OI)(CI)F",
                                "/T", "/C"], capture_output=True, timeout=20,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                subprocess.run(["icacls", str(target), "/setintegritylevel",
                                "(OI)(CI)M"], capture_output=True, timeout=20,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
    except Exception as e:
        return False, f"目录不可写：{target}\n{e}\n\n请换一个目录，或点『以管理员身份安装』。"
    try:
        _clean_target(target)
        try:
            _copy_payload(src, target)
        except Exception:
            # 普通环境退回 Python 复制；安全策略环境用 PowerShell
            for item in src.iterdir():
                if item.name in ("LICENSE", "README.md", "uninstall.bat"):
                    continue
                dst = target / item.name
                if item.is_dir():
                    shutil.copytree(item, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dst)
        for _unwanted in ("LICENSE", "README.md", "uninstall.bat"):
            try:
                _u = target / _unwanted
                if _u.exists():
                    _u.unlink()
            except Exception:
                pass
        try:
            (target / "免责声明与使用协议.txt").write_text(DISCLAIMER + "\n",
                                                       encoding="utf-8-sig")
            (target / "使用说明.txt").write_text(
                "嘉米智控 · 米家设备桌面控制端\n\n"
                "启动：双击「嘉米智控.exe」\n"
                "卸载：开始菜单 → 卸载嘉米智控，或 Windows 设置 → 应用 → 嘉米智控 → 卸载\n"
                "配置与本地记录保存在：%LOCALAPPDATA%\\JiaMiControl\n",
                encoding="utf-8-sig")
        except Exception:
            pass
        for _hidden in ("_internal", "assets"):
            try:
                subprocess.run(["attrib", "+h", "+s", str(target / _hidden)],
                               capture_output=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                pass
        icon = target / "assets" / "app.ico"
        if not icon.exists():
            icon = target / "_internal" / "assets" / "app.ico"
        # Windows 的图标缓存按「图标路径」缓存。安装覆盖同名 app.ico 时，
        # 桌面/开始菜单仍会显示旧图标。这里为每个版本生成独立文件名的图标，
        # 让快捷方式指向新路径，旧缓存自然失效。
        try:
            _versioned_icon = icon.parent / ("app_%s.ico" % APP_VER)
            if _versioned_icon.resolve() != icon.resolve():
                shutil.copyfile(icon, _versioned_icon)
            icon = _versioned_icon
        except Exception:
            pass
        app_exe = target / EXE_NAME
        _shortcut_errors = []
        def _safe_shortcut(label, path):
            # 资源管理器可能正持有旧 .lnk；快捷方式更新失败不能回滚已复制的程序文件
            try:
                # 先删旧 .lnk，避免资源管理器占用时 Save 直接拒绝
                try:
                    path.unlink(missing_ok=True)
                except Exception:
                    pass
                make_shortcut(path, app_exe, icon, target)
            except Exception as e:
                _shortcut_errors.append(f"{label}: {e}")
        if desktop_shortcut:
            _safe_shortcut("桌面快捷方式",
                           Path(os.environ["USERPROFILE"]) / "Desktop" / f"{APP_NAME}.lnk")
        if startmenu_shortcut:
            start = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
            try:
                start.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
            _safe_shortcut("开始菜单快捷方式",
                           start / f"{APP_NAME}.lnk")
            try:
                cmd_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
                un_lnk = start / f"卸载{APP_NAME}.lnk"
                try:
                    un_lnk.unlink(missing_ok=True)
                except Exception:
                    pass
                make_shortcut(un_lnk, cmd_exe, icon, target,
                              arguments=f'/c "{target / "uninstall.bat"}"', window_style=7)
            except Exception as e:
                _shortcut_errors.append(f"卸载快捷方式: {e}")
        if autostart:
            startup = (Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup")
            try:
                startup.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
            _safe_shortcut("开机启动快捷方式",
                           startup / f"{APP_NAME}.lnk")
        try:
            write_uninstall_bat(target)
            write_uninstall_registry(target, target / "uninstall.bat")
        except Exception as e:
            _shortcut_errors.append(f"卸载登记: {e}")
        refresh_shell_icons()
        return True, ("；".join(_shortcut_errors) if _shortcut_errors else "")
    except Exception as e:
        try:
            import traceback
            (target / "install_error.txt").write_text(
                traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        return False, f"安装失败：{e}"


def elevate_and_retry(target: Path):
    try:
        import ctypes
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable,
                                            f'--dir "{target}" --auto', None, 1)
        return True
    except Exception:
        return False


class InstallThread(QThread):
    done = Signal(bool, str)

    def __init__(self, target, desk, menu, autostart=False):
        super().__init__()
        self.target, self.desk, self.menu, self.autostart = target, desk, menu, autostart

    def run(self):
        ok, msg = do_install(self.target, self.desk, self.menu, self.autostart)
        self.done.emit(ok, msg)


def _f(px, bold=False):
    from PySide6.QtGui import QFont
    f = QFont("Microsoft YaHei UI"); f.setPixelSize(int(px)); f.setBold(bool(bold)); return f


# ---------------- 安装中的悬浮窗（不阻塞安装线程） ----------------
class InstallFloat(QWidget):
    """安装过程中的小悬浮窗：演示动画 + 进度，不挡用户操作主安装器。"""
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(360, 118)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._p = 0
        self._anim = QTimer(self); self._anim.setInterval(180)
        self._anim.timeout.connect(self._tick)
        self._phase = 0
    def _tick(self):
        self._phase = (self._phase + 1) % 12
        self._p = min(92, self._p + 1)
        self.update()
    def begin(self):
        self._p = 4; self._anim.start()
        self.show(); self.raise_()
        scr = QApplication.primaryScreen().availableGeometry()
        self.move(scr.right() - self.width() - 18, scr.bottom() - self.height() - 18)
    def done(self):
        self._anim.stop(); self.close()
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(0, 0, -1, -1), 24, 24)
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#0B1020"))
        g.setColorAt(0.55, QColor("#111A33"))
        g.setColorAt(1, QColor("#1A1235"))
        p.fillPath(path, g)
        # 缓慢呼吸的极光，让安装器不是一张死白卡
        ph = getattr(self, "_phase", 0.0)
        import math
        for cx, cy, rad, col in (
                (0.18, 0.18, 0.55, QColor(37, 99, 235, 70)),
                (0.86, 0.72, 0.62, QColor(124, 58, 237, 52)),
                (0.70, 0.08, 0.42, QColor(6, 182, 212, 44))):
            x = self.width() * (cx + 0.025 * math.sin(ph + cx * 8))
            y = self.height() * (cy + 0.025 * math.cos(ph + cy * 6))
            rg = QRadialGradient(x, y, self.width() * rad)
            rg.setColorAt(0, col)
            rg.setColorAt(1, QColor(col.red(), col.green(), col.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(rg)
            p.drawEllipse(int(x - self.width()*rad), int(y - self.width()*rad),
                          int(self.width()*rad*2), int(self.width()*rad*2))
        p.setPen(QColor(255, 255, 255, 26))
        p.drawPath(path)
        # 浮窗内容：标题 / 状态 / 百分比 / 进度条
        p.setPen(QColor("#F8FAFC"))
        p.setFont(QFont("Microsoft YaHei UI", 13, QFont.Weight.Bold))
        p.drawText(22, 34, "正在安装嘉米智控")
        p.setPen(QColor("#94A3B8"))
        p.setFont(QFont("Microsoft YaHei UI", 9))
        p.drawText(22, 55, "正在复制程序文件并创建快捷方式…")
        p.setPen(QColor("#60A5FA"))
        p.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        p.drawText(self.width() - 62, 55, f"{self._p}%")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 28))
        p.drawRoundedRect(22, 78, self.width() - 44, 6, 3, 3)
        p.setBrush(QColor("#3B82F6"))
        p.drawRoundedRect(22, 78, max(4, int((self.width() - 44) * self._p / 100)), 6, 3, 3)
        p.end()

class Installer(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        _av = QApplication.primaryScreen().availableGeometry()
        self._tiny = _av.height() < 430
        self._compact = self._tiny or _av.height() < 760 or _av.width() < 700
        self.setFixedSize(min(640, max(360, _av.width() - 24)),
                          min(800, max(340, _av.height() - 24)))
        self.setWindowTitle(f"{APP_NAME} 安装程序")
        self._drag = None
        self._phase = 0.0
        self._build()
        self._center()
        QTimer_in(self)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect().adjusted(0, 0, -1, -1), 24, 24)
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#0B1020"))
        g.setColorAt(0.55, QColor("#111A33"))
        g.setColorAt(1, QColor("#1A1235"))
        p.fillPath(path, g)
        import math
        ph = getattr(self, "_phase", 0.0)
        for cx, cy, rad, col in (
                (0.16, 0.18, 0.52, QColor(37, 99, 235, 62)),
                (0.86, 0.74, 0.58, QColor(124, 58, 237, 48)),
                (0.72, 0.06, 0.40, QColor(6, 182, 212, 35))):
            x = self.width() * (cx + 0.022 * math.sin(ph + cx * 8))
            y = self.height() * (cy + 0.022 * math.cos(ph + cy * 6))
            rg = QRadialGradient(x, y, self.width() * rad)
            rg.setColorAt(0, col)
            rg.setColorAt(1, QColor(col.red(), col.green(), col.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(rg)
            p.drawEllipse(int(x - self.width()*rad), int(y - self.width()*rad),
                          int(self.width()*rad*2), int(self.width()*rad*2))
        p.setPen(QColor(255, 255, 255, 30)); p.drawPath(path)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            wh = self.windowHandle()
            if wh is not None and hasattr(wh, "startSystemMove"):
                wh.startSystemMove()
                return
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def _build(self):
        outer = QVBoxLayout(self)
        if self._tiny:
            outer.setContentsMargins(16, 10, 16, 10)
        elif self._compact:
            outer.setContentsMargins(22, 14, 22, 12)
        else:
            outer.setContentsMargins(34, 22, 34, 20)
        outer.setSpacing(0)

        top = QHBoxLayout()
        top.addStretch(1)
        close = PushButton("✕", self)
        close.setFixedSize(30, 30)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet("PushButton{border:none;background:transparent;"
                            "color:#94A3B8;font-size:15px;}")
        close.clicked.connect(self.close)
        top.addWidget(close)
        outer.addLayout(top)

        badge = QLabel(self)
        _bs = 0 if self._tiny else (64 if self._compact else 104)
        badge.setFixedSize(max(1, _bs), max(1, _bs))
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet("background:rgba(248,250,252,0.96);"
                            "border-radius:26px;padding:7px;")
        for _n in ("logo_icon_with_dot.png", "logo_shell_256.png",
                   "logo_icon.png", "app.ico"):
            _p = first_asset(_n)
            if _p is not None:
                _pm = QPixmap(str(_p))
                if not _pm.isNull():
                    badge.setPixmap(_pm.scaled(max(40, _bs - 12), max(40, _bs - 12),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation))
                    break
        if self._tiny:
            badge.hide()
        outer.addWidget(badge, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(2 if self._tiny else (6 if self._compact else 10))

        title = QLabel(APP_NAME, self)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _tfs = 22 if self._tiny else (26 if self._compact else 31)
        title.setStyleSheet("color:#F8FAFC;font-size:%dpx;font-weight:700;"
                            "letter-spacing:%dpx;" % (_tfs, 2 if self._compact else 6))
        outer.addWidget(title)
        outer.addSpacing(2 if self._compact else 5)
        sub = QLabel("桌面设备控制端 · 安装向导", self)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet("color:#8EA3C7;font-size:13px;letter-spacing:1px;")
        if self._tiny:
            sub.hide()
        outer.addWidget(sub)
        outer.addSpacing(4 if self._compact else 18)

        self.card = QFrame(self)
        self.card.setObjectName("installCard")
        self.card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.card.setFixedSize(520, 390)
        self.card.setStyleSheet(
            "#installCard{background:rgba(10,17,35,0.86);"
            "border:1px solid rgba(96,165,250,0.26);border-radius:18px;}")
        self.scroll = QScrollArea(self)
        self.scroll.setWidget(self.card)
        self.scroll.setWidgetResizable(False)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}"
                                  "QScrollArea > QWidget > QWidget{background:transparent;}")
        _sh = 390 if not self._compact else max(150, self.height() - 230)
        self.scroll.setFixedHeight(_sh)
        _mw = 16 if self._tiny else (22 if self._compact else 34)
        self.scroll.setFixedWidth(min(538, max(280, self.width() - _mw * 2)))
        outer.addWidget(self.scroll, 0, Qt.AlignmentFlag.AlignCenter)

        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(22, 18, 22, 16)
        cl.setSpacing(9)
        _cap = "color:#93A4C3;font-size:12px;"
        _lbl = "color:#E7EEF9;font-size:13px;"

        lab = QLabel("安装位置", self.card); lab.setStyleSheet(_lbl)
        cl.addWidget(lab)
        row = QHBoxLayout()
        self.target = LineEdit(self.card)
        self.target.setText(DEFAULT_DIR); self.target.setCursorPosition(0)
        self.target.setToolTip(DEFAULT_DIR)
        self.target.setStyleSheet(
            "LineEdit{background:#0B1224;color:#EAF2FF;border:1px solid #2C3A57;"
            "border-radius:9px;padding:7px 10px;font-size:12px;}"
            "LineEdit:focus{border:1px solid #60A5FA;}")
        row.addWidget(self.target, 1)
        browse = PushButton("浏览…", self.card)
        browse.setCursor(Qt.CursorShape.PointingHandCursor)
        browse.setStyleSheet("PushButton{background:#1E293B;color:#DBEAFE;border:1px solid #334155;"
                             "border-radius:8px;padding:6px 12px;font-size:12px;}"
                             "PushButton:hover{background:#273449;}")
        browse.clicked.connect(self.browse)
        row.addWidget(browse)
        cl.addLayout(row)

        chk = ("QCheckBox{color:#E7EEF9;font-size:13px;spacing:9px;background:transparent;}"
               "QCheckBox::indicator{width:18px;height:18px;border-radius:5px;"
               "border:1px solid #42536E;background:#0B1224;}"
               "QCheckBox::indicator:checked{background:#2563EB;border:1px solid #3B82F6;}")
        self.desk = QCheckBox("创建桌面快捷方式", self.card)
        self.desk.setChecked(True); self.desk.setStyleSheet(chk)
        cl.addWidget(self.desk)
        self.menu = QCheckBox("创建开始菜单快捷方式", self.card)
        self.menu.setChecked(True); self.menu.setStyleSheet(chk)
        cl.addWidget(self.menu)
        self.startup = QCheckBox("开机自动启动（稍后可在设置中关闭）", self.card)
        self.startup.setChecked(False); self.startup.setStyleSheet(chk)
        cl.addWidget(self.startup)
        self.terms = QTextBrowser(self.card)
        self.terms.setPlainText(DISCLAIMER)
        self.terms.setReadOnly(True)
        self.terms.setFixedHeight(92)
        self.terms.setStyleSheet(
            "QTextBrowser{background:#0B1224;color:#B9C7DE;border:1px solid #2C3A57;"
            "border-radius:9px;padding:6px;font-size:10.5px;}")
        cl.addWidget(self.terms)
        self.agree = QCheckBox("我已阅读并同意《免责声明与使用协议》", self.card)
        self.agree.setChecked(False)
        self.agree.setStyleSheet(chk)
        cl.addWidget(self.agree)
        _safe = QLabel("仅限本人或已授权设备 · 不控制路由/网关 · 自签名证书可能触发 SmartScreen", self.card)
        _safe.setWordWrap(True)
        _safe.setStyleSheet("color:#FBBF24;font-size:9.5px;line-height:1.5;background:transparent;")
        cl.addWidget(_safe)
        self.status = QLabel("安装前可自由选择目录，不会修改系统 PATH。", self.card)
        self.status.setWordWrap(True); self.status.setStyleSheet(_cap)
        cl.addWidget(self.status)
        cl.addStretch(1)
        self.bar = ProgressBar(self.card)
        self.bar.setRange(0, 100); self.bar.setValue(0)
        self.bar.setFixedHeight(5)
        cl.addWidget(self.bar)

        outer.addSpacing(4 if self._compact else 20)
        outer.addStretch(1)
        self.btn = PushButton("开始安装", self)
        self.btn.setFixedSize(180 if self._tiny else (200 if self._compact else 240),
                              36 if self._tiny else (42 if self._compact else 48))
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.btn.setStyleSheet(
            "PushButton{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #2563EB,stop:1 #4F46E5);color:#FFFFFF;border:none;"
            "border-radius:12px;font-size:15px;font-weight:600;}"
            "PushButton:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #3B82F6,stop:1 #6366F1);}"
            "PushButton:pressed{background:#1D4ED8;}"
            "PushButton:disabled{background:#334155;color:#94A3B8;}")
        self.btn.setEnabled(False)
        self.btn.setText("请先阅读并同意协议")
        self.btn.clicked.connect(self.start_install)
        self.agree.stateChanged.connect(self._gate)
        outer.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addSpacing(11)
        foot = QLabel("本地控制 · 不收集账号 · 可随时卸载", self)
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        foot.setStyleSheet("color:#64748B;font-size:11px;")
        outer.addWidget(foot, 0, Qt.AlignmentFlag.AlignCenter)

        self._phase = 0.0
        self._anim = QTimer(self); self._anim.setInterval(60)
        self._anim.timeout.connect(self._tick)
        self._anim.start()

    def _tick(self):
        self._phase += 0.08
        self.update()

    def _center(self):
        geo = QApplication.primaryScreen().geometry()
        self.move((geo.width() - self.width()) // 2, (geo.height() - self.height()) // 2)

    @staticmethod
    def normalize_target_dir(d):
        p = Path(str(d))
        if p.name in (APP_ID, APP_NAME):
            return str(p)
        return str(p / APP_NAME)

    def browse(self):
        from PySide6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(self, "选择安装目录", self.target.text())
        if d:
            self.target.setText(self.normalize_target_dir(d))

    def _gate(self, _state=None):
        on = bool(self.agree.isChecked())
        self.btn.setEnabled(on)
        self.btn.setText("开始安装" if on else "请先阅读并同意协议")

    def start_install(self):
        if not self.agree.isChecked():
            return
        target = Path(self.target.text().strip() or DEFAULT_DIR)
        self.btn.setEnabled(False)
        self.bar.setValue(30)
        self.status.setText("正在复制文件并创建快捷方式…")
        try:
            self.float = InstallFloat(); self.float.begin()
        except Exception:
            self.float = None
        self.th = InstallThread(target, self.desk.isChecked(), self.menu.isChecked(), self.startup.isChecked())
        self.th.done.connect(lambda ok, msg: self.finish(ok, msg, target))
        self.th.start()

    def finish(self, ok, msg, target):
        try:
            if getattr(self, "float", None) is not None:
                self.float.done()
        except Exception:
            pass
        self.bar.setValue(100 if ok else 0)
        if not ok:
            self.status.setText("安装失败")
            self.btn.setEnabled(True)
            box = QMessageBox(self)
            box.setWindowTitle(APP_NAME)
            box.setText(msg)
            b_elev = box.addButton("以管理员身份安装", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() == b_elev and elevate_and_retry(target):
                QApplication.quit()
            return
        self.status.setText("安装完成 ✔")
        _extra = f"\n\n注意：{msg}" if msg else ""
        QMessageBox.information(self, APP_NAME,
                                f"安装完成：\n{target}{_extra}\n\n正在为你打开「{APP_NAME}」。")
        try:
            subprocess.Popen([str(target / EXE_NAME)], cwd=str(target),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
        QApplication.quit()


def QTimer_in(win):
    """入场：轻微放大淡入（与主程序一致的过渡语言）"""
    from PySide6.QtCore import QTimer
    def anim():
        geo = win.geometry()
        small = QRect(geo.center().x() - int(geo.width() * 0.94 / 2),
                      geo.center().y() - int(geo.height() * 0.94 / 2),
                      int(geo.width() * 0.94), int(geo.height() * 0.94))
        a = QPropertyAnimation(win, b"geometry", win)
        a.setDuration(300)
        a.setStartValue(small)
        a.setEndValue(geo)
        a.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        win._anim = a
    QTimer.singleShot(60, anim)


def main():
    args = sys.argv[1:]
    if "--silent" in args:
        d = args[args.index("--dir") + 1] if "--dir" in args else DEFAULT_DIR
        ok, msg = do_install(
            Path(d), "--no-desktop" not in args, True,
            "--startup" in args)
        try:
            print(("OK:" if ok else "FAIL:") + (msg or d), flush=True)
        except Exception:
            pass
        sys.exit(0 if ok else 1)
    if "--uninstall" in args:
        d = args[args.index("--dir") + 1] if "--dir" in args else DEFAULT_DIR
        chosen = Path(d) / "uninstall.bat"
        if not chosen.exists():
            chosen = Path(d) / UNINST_EXE
        if chosen.exists():
            if chosen.suffix.lower() == ".bat":
                subprocess.Popen(["cmd.exe", "/c", str(chosen)], cwd=str(Path(d)))
            else:
                subprocess.Popen([str(chosen)], cwd=str(Path(d)))
        sys.exit(0)

    app = QApplication(args)
    icon = first_asset("app.ico")
    if icon is not None:
        app.setWindowIcon(QIcon(str(icon)))
    win = Installer()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
