# -*- coding: utf-8 -*-
"""语音输入：始终使用 Windows 当前默认输入设备。

录音用 ffmpeg（与 Win+H 同一个默认端点），识别用系统 System.Speech。
识别结果只回填输入框，绝不会自动执行任何设备命令。
"""
from __future__ import annotations

import array
import json
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
import winreg

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

log = logging.getLogger("jiami.voice")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _hide_process_window(proc):
    try:
        proc.setCreateProcessArgumentsModifier(
            lambda args: setattr(args, "flags",
                                 int(getattr(args, "flags", 0)) | 0x08000000))
    except Exception:
        pass

# 默认麦克风解析要跑一次 PowerShell + Core Audio，进程内缓存，后续口令台直接复用
_MIC_CACHE = None
_MIC_CHOSEN = None

_PS = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Continue'
try {
  Add-Type -AssemblyName System.Speech
  $ri = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.Name -eq 'zh-CN' } | Select-Object -First 1
  if ($ri -ne $null) { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($ri) }
  else { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine }
  $r.SetInputToDefaultAudioDevice()
  $r.InitialSilenceTimeout = [TimeSpan]::FromSeconds(5)
  $r.BabbleTimeout = [TimeSpan]::FromSeconds(3)
  $r.EndSilenceTimeout = [TimeSpan]::FromSeconds(1.2)
  $g = New-Object System.Speech.Recognition.DictationGrammar
  $r.LoadGrammar($g)
  $res = $r.Recognize([TimeSpan]::FromSeconds(5))
  if ($res -ne $null) {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    [Console]::Out.WriteLine("CONF=" + $res.Confidence)
    $res.Text
  }
} catch { [Console]::Error.WriteLine($_.Exception.Message) }
"""


_PS_LIVE = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Continue'
try {
  Add-Type -AssemblyName System.Speech
  $ri = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.Name -eq 'zh-CN' } | Select-Object -First 1
  if ($ri -ne $null) { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($ri) }
  else { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine }
  $r.SetInputToDefaultAudioDevice()
  $r.InitialSilenceTimeout = [TimeSpan]::FromSeconds(5)
  $r.BabbleTimeout = [TimeSpan]::FromSeconds(3)
  $r.EndSilenceTimeout = [TimeSpan]::FromSeconds(1.2)
  $names = Get-Content -Raw -Encoding UTF8 "__PHRASES__" | ConvertFrom-Json
  if ($names -ne $null -and @($names).Count -gt 0) {
    $choices = New-Object System.Speech.Recognition.Choices
    foreach ($n in @($names)) { $choices.Add([string]$n) }
    $gb = New-Object System.Speech.Recognition.GrammarBuilder
    $gb.Culture = $r.RecognizerInfo.Culture
    $gb.Append($choices)
    $r.LoadGrammar((New-Object System.Speech.Recognition.Grammar($gb)))
  }
  $r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
  $global:jiami_done = $false
  Register-ObjectEvent -InputObject $r -EventName SpeechHypothesized -Action {
    try {
      [Console]::Out.WriteLine("PARTIAL=" + $Event.SourceEventArgs.Result.Text)
      [Console]::Out.Flush()
    } catch {}
  } | Out-Null
  Register-ObjectEvent -InputObject $r -EventName SpeechRecognized -Action {
    try {
      [Console]::Out.WriteLine("FINAL=" + $Event.SourceEventArgs.Result.Text)
      [Console]::Out.WriteLine("CONF=" + $Event.SourceEventArgs.Result.Confidence)
      [Console]::Out.Flush()
      $global:jiami_done = $true
    } catch {}
  } | Out-Null
  [Console]::Out.WriteLine("READY")
  [Console]::Out.Flush()
  $r.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
  $deadline = (Get-Date).AddSeconds(8)
  while (-not $global:jiami_done -and (Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 80
  }
  $r.RecognizeAsyncStop()
} catch { [Console]::Error.WriteLine($_.Exception.Message) }
"""

_PS_CHOICES = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Continue'
try {
  Add-Type -AssemblyName System.Speech
  $names = Get-Content -Raw -Encoding UTF8 "__PHRASES__" | ConvertFrom-Json
  $ri = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.Name -eq 'zh-CN' } | Select-Object -First 1
  if ($ri -ne $null) { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($ri) }
  else { $r = New-Object System.Speech.Recognition.SpeechRecognitionEngine }
  $r.SetInputToWaveFile("__WAV__")
  $r.InitialSilenceTimeout = [TimeSpan]::FromSeconds(2)
  $r.BabbleTimeout = [TimeSpan]::FromSeconds(3)
  $r.EndSilenceTimeout = [TimeSpan]::FromSeconds(1.2)
  $choices = New-Object System.Speech.Recognition.Choices
  foreach ($n in $names) { $choices.Add([string]$n) }
  $gb = New-Object System.Speech.Recognition.GrammarBuilder
  $gb.Culture = $r.RecognizerInfo.Culture
  $gb.Append($choices)
  $g = New-Object System.Speech.Recognition.Grammar($gb)
  $r.LoadGrammar($g)
  # 同时挂听写语法：用户说的不是设备全名、或带口音时仍能回填文字
  $r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
  [Console]::Out.WriteLine("READY")
  [Console]::Out.Flush()
  $res = $r.Recognize([TimeSpan]::FromSeconds(6))
  if ($res -ne $null) {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    [Console]::Out.WriteLine("CONF=" + $res.Confidence)
    $res.Text
  }
} catch { [Console]::Error.WriteLine($_.Exception.Message) }
"""


def _mic_state_path():
    base = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                        "JiaMiControl")
    return os.path.join(base, "voice_mic.json")


def _load_saved_mic():
    try:
        with open(_mic_state_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return str(data.get("mic") or ""), float(data.get("ts") or 0)
    except Exception:
        return "", 0.0


def _save_mic(name):
    try:
        os.makedirs(os.path.dirname(_mic_state_path()), exist_ok=True)
        with open(_mic_state_path(), "w", encoding="utf-8") as f:
            json.dump({"mic": str(name or ""), "ts": time.time()}, f,
                      ensure_ascii=False)
    except Exception:
        pass


class VoiceListener(QObject):
    textReady = Signal(str)
    partial = Signal(str)
    failed = Signal(str)
    ready = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._proc = None
        self._busy = False
        self._tmp = None
        self._wav = None
        self._stage = None
        self._phrases = []
        self._buf = ""
        self._mic_cache = None
        self._ready_sent = False
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.timeout.connect(self._live_timeout)
        self._final_text = ""
        self._last_partial = ""
        self._conf = None
        self.mic_note = ""

    def busy(self):
        return self._busy

    def _system_mic(self):
        """每次语音启动都重新问 Windows 当前默认输入设备。

        不能永久缓存：耳麦断开后 Windows 会把默认设备切到系统麦克风，
        但旧代码仍拿着已断开的耳麦名称，导致 Win+H 能识别、软件不能。
        """
        ff = shutil.which("ffmpeg")
        if not ff:
            return None, None
        try:
            script = os.path.join(os.path.dirname(__file__), "default_mic.ps1")
            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass", "-File", script],
                capture_output=True, text=True, encoding="utf-8",
                errors="ignore", timeout=12, creationflags=_NO_WINDOW)
            gid = (r.stdout or "").strip().splitlines()[-1].strip()
            if not gid.startswith("{0.0.1"):
                return ff, None
            name = None
            try:
                key = (r"Software\Microsoft\Speech\AudioInput\TokenEnums\MMAudioIn"
                       + "\\" + gid)
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                    name = winreg.QueryValueEx(k, "DeviceName")[0]
            except Exception:
                pass
            log.info("Windows 当前默认麦克风：%s (%s)", name, gid)
            return ff, name
        except Exception:
            log.exception("读取 Windows 默认麦克风失败")
            return ff, None

    def start(self, phrases=None):
        global _MIC_CHOSEN
        if self._busy:
            return
        self._busy = True
        self._phrases = list(phrases or [])
        self._ready_sent = False
        self._buf = ""
        self._final_text = ""
        self._last_partial = ""
        self._conf = None
        log.info("语音识别启动 phrases=%s", len(self._phrases))
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.processEvents()      # 先把“正在检查麦克风”画出来
        except Exception:
            pass
        # 优先实时识别：边说话边出字，不再录满 5 秒才回填
        if self._start_live(phrases):
            self._live_timer.start(4000)
            return
        ff, mic = self._system_mic()
        if ff:
            self.mic_note = ""
            try:
                # 2 分钟内复用已验证可用的设备，避免每次说话前都探测 3 秒，
                # 用户刚说完却还没开始录音。
                _cached = _MIC_CHOSEN
                if _cached and time.time() - _cached[2] < 120:
                    mic = _cached[1]
                else:
                    _saved, _saved_ts = _load_saved_mic()
                    if (_saved and time.time() - _saved_ts < 3 * 86400
                            and _saved in self._list_audio_inputs(ff)):
                        mic = _saved
                        log.info("复用上次可用麦克风：%s", mic)
                    elif mic:
                        # 先探测默认麦克风是否真的有声音；耳麦硬件静音时它会录出纯静音。
                        mic = self._pick_working_mic(ff, mic)
                    else:
                        _names = self._list_audio_inputs(ff)
                        mic = _names[0] if _names else None
                if mic:
                    _MIC_CHOSEN = (ff, mic, time.time())
                    self._begin_record(ff, mic)
                    return
            except Exception:
                log.exception("麦克风探测失败，继续尝试默认设备")
                if mic:
                    try:
                        self._begin_record(ff, mic)
                        return
                    except Exception:
                        log.exception("默认麦克风录音启动失败")
            self._busy = False
            self.failed.emit("没有可用麦克风，请检查 Windows 麦克风权限/静音，或直接输入")
            return
        # 只有系统缺少 ffmpeg 时才回退 System.Speech 默认设备
        self._start_default(phrases)

    def _begin_record(self, ff, mic):
        self._cleanup_wav()
        fd, wav = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        self._wav = wav
        self._proc = QProcess(self)
        _hide_process_window(self._proc)   # ffmpeg 是控制台程序，pythonw 下隐藏控制台
        self._proc.finished.connect(self._record_done)
        self._proc.errorOccurred.connect(self._err)
        self._proc.setProgram(ff)
        self._proc.setArguments([
            "-hide_banner", "-loglevel", "error", "-f", "dshow",
            "-i", "audio=" + str(mic), "-t", "5",
            "-ac", "1", "-ar", "16000", "-y", wav])
        self._stage = "record"
        self._proc.start()
        log.info("开始录音 5 秒：%s", mic)
        self.ready.emit()

    def _list_audio_inputs(self, ff):
        try:
            r = subprocess.run(
                [ff, "-hide_banner", "-f", "dshow", "-list_devices", "true",
                 "-i", "dummy"],
                capture_output=True, text=True, encoding="utf-8",
                errors="ignore", timeout=8, creationflags=_NO_WINDOW)
            text = (r.stderr or "") + "\n" + (r.stdout or "")
            names = []
            for line in text.splitlines():
                if "(audio)" not in line or '"' not in line:
                    continue
                name = line.split('"')[1].strip()
                if name and name not in names:
                    names.append(name)
            return names
        except Exception:
            log.debug("枚举麦克风失败", exc_info=True)
            return []

    @staticmethod
    def _wav_db(path):
        try:
            with wave.open(path, "rb") as w:
                frames = w.readframes(w.getnframes())
            if not frames:
                return -120.0
            a = array.array("h")
            a.frombytes(frames[:len(frames) - (len(frames) % 2)])
            if sys.byteorder == "big":
                a.byteswap()
            if not a:
                return -120.0
            rms = math.sqrt(sum(float(x) * x for x in a) / len(a))
            return 20.0 * math.log10(max(rms, 1.0) / 32768.0)
        except Exception:
            return -120.0

    def _probe_mic(self, ff, mic, seconds=1.5):
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            subprocess.run(
                [ff, "-hide_banner", "-loglevel", "error", "-f", "dshow",
                 "-i", "audio=" + str(mic), "-t", str(seconds),
                 "-ac", "1", "-ar", "16000", "-y", path],
                capture_output=True, timeout=8, creationflags=_NO_WINDOW)
            db = self._wav_db(path)
            log.info("麦克风探测：%s -> %.1f dB", mic, db)
            return db
        except Exception:
            return -120.0
        finally:
            try:
                os.unlink(path)
            except Exception:
                pass

    def _pick_working_mic(self, ff, default):
        # 只探测默认麦克风；它如果是耳麦硬件静音，会录出接近 -90dB 的纯静音。
        default_db = self._probe_mic(ff, default, 1.5)
        if default_db > -80.0:
            log.info("选用默认麦克风：%s（%.1f dB）", default, default_db)
            return default
        names = []
        for n in self._list_audio_inputs(ff):
            low = n.lower()
            if n == default or any(k in low for k in (
                    "steam streaming", "virtual", "xreal")):
                continue
            names.append(n)
        if names:
            best = names[0]
            self.mic_note = "默认麦克风没声音，已自动切换到：%s" % best
            log.warning(self.mic_note)
            return best
        self.mic_note = "默认麦克风没有声音，请检查耳机静音开关或 Windows 输入音量"
        log.warning(self.mic_note)
        return default

    def _start_live(self, phrases):
        try:
            _fd, _path = tempfile.mkstemp(suffix=".json")
            with os.fdopen(_fd, "w", encoding="utf-8") as _f:
                json.dump(list(phrases or []), _f, ensure_ascii=False)
            self._tmp = _path
            _script = _PS_LIVE.replace("__PHRASES__", _path.replace("\\", "/"))
            self._proc = QProcess(self)
            _hide_process_window(self._proc)
            self._proc.readyReadStandardOutput.connect(self._on_out)
            self._proc.finished.connect(self._done)
            self._proc.errorOccurred.connect(self._err)
            self._buf = ""
            self._final_text = ""
            self._last_partial = ""
            self._conf = None
            self._ready_sent = False
            self._stage = "live"
            self._proc.setProgram("powershell.exe")
            self._proc.setArguments(["-NoProfile", "-NonInteractive",
                                     "-Command", _script])
            self._proc.start()
            log.info("实时语音识别启动")
            return True
        except Exception:
            log.exception("实时语音识别启动失败")
            return False

    def _start_default(self, phrases):
        try:
            self._proc = QProcess(self)
            _hide_process_window(self._proc)
            self._proc.readyReadStandardOutput.connect(self._on_out)
            self._proc.finished.connect(self._done)
            self._proc.errorOccurred.connect(self._err)
            self._buf = ""
            self._final_text = ""
            self._last_partial = ""
            self._conf = None
            self._ready_sent = False
            self._stage = "default"
            self._proc.setProgram("powershell.exe")
            self._proc.setArguments(["-NoProfile", "-NonInteractive",
                                     "-Command", _PS])
            self._proc.start()
            if not self._ready_sent:
                self._ready_sent = True
                self.ready.emit()
        except Exception as e:
            self._busy = False
            self.failed.emit(str(e))

    def _record_done(self, code, _status):
        try:
            if code == 0 and self._wav and os.path.exists(self._wav) \
                    and os.path.getsize(self._wav) > 1000:
                fd, path = tempfile.mkstemp(suffix=".json")
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(self._phrases, f, ensure_ascii=False)
                self._tmp = path
                self._start_wav_recognize(self._wav)
                return
        except Exception:
            pass
        self._busy = False
        self._cleanup_tmp()
        self._cleanup_wav()
        self.failed.emit("麦克风录音失败，直接输入也可以")

    def _start_wav_recognize(self, wav):
        try:
            script = (_PS_CHOICES.replace("__PHRASES__", self._tmp.replace("\\", "/"))
                      .replace("__WAV__", wav.replace("\\", "/")))
            self._proc = QProcess(self)
            _hide_process_window(self._proc)
            self._proc.readyReadStandardOutput.connect(self._on_out)
            self._proc.finished.connect(self._done)
            self._proc.errorOccurred.connect(self._err)
            self._buf = ""
            self._stage = "recognize"
            self._proc.setProgram("powershell.exe")
            self._proc.setArguments(["-NoProfile", "-NonInteractive",
                                     "-Command", script])
            self._proc.start()
        except Exception as e:
            self._busy = False
            self.failed.emit(str(e))

    def _on_out(self):
        try:
            chunk = bytes(self._proc.readAllStandardOutput()).decode("utf-8", "ignore")
            self._buf += chunk
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                line = line.strip()
                if not line:
                    continue
                if line == "READY":
                    if not self._ready_sent:
                        self._ready_sent = True
                        self._live_timer.stop()
                        log.info("语音识别引擎就绪")
                        self.ready.emit()
                elif line.startswith("PARTIAL="):
                    text = line[8:].strip()
                    if text and text != self._last_partial:
                        self._last_partial = text
                        self.partial.emit(text)
                elif line.startswith("FINAL="):
                    self._final_text = line[6:].strip()
                elif line.startswith("CONF="):
                    try:
                        self._conf = float(line[5:])
                    except Exception:
                        pass
        except Exception:
            pass

    def _done(self, code, _status):
        if self._stage == "stopped":
            self._busy = False
            self._cleanup_tmp()
            self._cleanup_wav()
            return
        if self._stage == "live" and not self._ready_sent:
            log.warning("实时语音启动失败，回退系统识别")
            self._live_fallback()
            return
        self._live_timer.stop()
        self._busy = False
        out = (self._final_text or self._last_partial or "").strip()
        conf = self._conf
        if not out:
            kept = []
            for _line in (self._buf or "").splitlines():
                _line = _line.strip()
                if not _line or _line == "READY":
                    continue
                if _line.startswith("PARTIAL="):
                    out = _line[8:].strip()
                    continue
                if _line.startswith("FINAL="):
                    out = _line[6:].strip()
                    continue
                if _line.startswith("CONF="):
                    try:
                        conf = float(_line[5:])
                    except Exception:
                        pass
                    continue
                kept.append(_line)
            if not out:
                out = "\n".join(kept).strip()
        if conf is not None and conf < 0.01:
            log.info("语音置信度过低：%.2f，忽略：%s", conf, out[:40])
            out = ""
        err = ""
        try:
            err = bytes(self._proc.readAllStandardError()).decode(
                "utf-8", "ignore").strip()
        except Exception:
            pass
        self._cleanup_tmp()
        self._cleanup_wav()
        if out:
            log.info("语音识别结果：%s", out[:80])
            self.textReady.emit(out)
        elif err:
            log.warning("语音识别错误：%s", err[-300:])
            self.failed.emit("没听到声音，请再说一次")
        elif code not in (0, None):
            self.failed.emit("语音识别启动失败，请直接输入")
        else:
            self.failed.emit("没听清，请再说一次，或直接输入")

    def _live_timeout(self):
        if self._stage != "live" or self._ready_sent:
            return
        log.warning("实时语音 4 秒未就绪，回退系统识别")
        self._live_fallback()

    def _live_fallback(self):
        try:
            self._live_timer.stop()
        except Exception:
            pass
        try:
            if self._proc is not None:
                self._proc.finished.disconnect(self._done)
        except Exception:
            pass
        try:
            if self._proc is not None:
                self._proc.errorOccurred.disconnect(self._err)
        except Exception:
            pass
        try:
            if self._proc is not None:
                self._proc.kill()
        except Exception:
            pass
        self._stage = "fallback"
        self.mic_note = "实时识别没就绪，已回退系统识别"
        self._start_default(self._phrases)

    def _err(self, _err):
        _MIC_CHOSEN = None
        if self._stage == "stopped":
            self._busy = False
            return
        if self._stage == "live" and not self._ready_sent:
            log.warning("实时语音进程错误，回退系统识别")
            self._live_fallback()
            return
        self._busy = False
        self._cleanup_tmp()
        self._cleanup_wav()
        self.failed.emit("语音不可用，直接输入也可以")

    def stop(self):
        try:
            self._live_timer.stop()
        except Exception:
            pass
        self._stage = "stopped"
        try:
            if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
                self._proc.kill()
                self._proc.waitForFinished(300)
        except Exception:
            pass
        self._busy = False
        self._cleanup_tmp()
        self._cleanup_wav()

    def _cleanup_tmp(self):
        try:
            if self._tmp and os.path.exists(self._tmp):
                os.unlink(self._tmp)
        except Exception:
            pass
        self._tmp = None

    def _cleanup_wav(self):
        try:
            if self._wav and os.path.exists(self._wav):
                os.unlink(self._wav)
        except Exception:
            pass
        self._wav = None
