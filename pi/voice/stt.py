"""سماع الزائر: تسجيل 8 ثواني بـarecord + تفريغ بـwhisper.cpp (offline).

كل خطوة ممكن تفشل لوحدها:
  - مفيش مايك        -> listen_once() بترجع None
  - whisper مش مبني  -> بترجع None (والزرار على الشاشة بيعمل نفس الشغل)
التطبيق بيكمّل عادي في الحالتين.
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import tempfile
import time
from typing import Any, Dict, Optional

from ..hardware.base import Component


class SpeechToText(Component):
    name = "stt"

    def __init__(self, cfg: Any, log: Any):
        super().__init__(cfg, log)
        self.record_s = float(cfg.get("voice.record_s", 8))
        self.device = str(cfg.get("voice.alsa_device", "default"))
        self.language = str(cfg.get("voice.language", "auto"))
        self.whisper_cli = self._find_whisper(cfg.get("voice.whisper_cli", ""))
        self.whisper_model = self._find_model(cfg.get("voice.whisper_model", ""))
        self._arecord = shutil.which("arecord")

    # ------------------------------------------------------------------ start
    def start(self) -> bool:
        if not bool(self.cfg.get("voice.enabled", True)):
            return self._fail("الصوت مقفول في الإعدادات", "info")
        problems = []
        if not self._arecord:
            problems.append("arecord مش موجود (sudo apt install alsa-utils)")
        if not self.whisper_cli:
            problems.append("whisper-cli مش موجود")
        if not self.whisper_model:
            problems.append("ملف موديل whisper مش موجود")
        if problems:
            return self._fail(" + ".join(problems) + " - هتستخدم أزرار الشاشة بدل الصوت")
        return self._ok(f"{os.path.basename(self.whisper_cli)} + {os.path.basename(self.whisper_model)}")

    def _find_whisper(self, configured: str) -> str:
        candidates = [configured] if configured else []
        candidates += [
            os.path.expanduser("~/whisper.cpp/build/bin/whisper-cli"),
            os.path.expanduser("~/whisper.cpp/build/bin/main"),
            "/usr/local/bin/whisper-cli",
            "/usr/bin/whisper-cli",
        ]
        for path in candidates:
            if path and os.path.exists(path) and os.access(path, os.X_OK):
                return path
        return shutil.which("whisper-cli") or shutil.which("whisper") or ""

    def _find_model(self, configured: str) -> str:
        candidates = [configured] if configured else []
        candidates += glob.glob(os.path.expanduser("~/whisper.cpp/models/ggml-*.bin"))
        for path in candidates:
            if path and os.path.exists(path):
                return path
        return ""

    # ----------------------------------------------------------------- record
    def record(self, path: str, seconds: Optional[float] = None) -> bool:
        if not self._arecord:
            return False
        seconds = seconds or self.record_s
        command = [
            self._arecord,
            "-q",
            "-D", self.device,
            "-f", "S16_LE",
            "-r", "16000",
            "-c", "1",
            "-d", str(int(seconds)),
            path,
        ]
        try:
            result = subprocess.run(command, capture_output=True, timeout=seconds + 5)
            return result.returncode == 0 and os.path.getsize(path) > 1000
        except Exception as exc:  # noqa: BLE001
            self.log.warning("فشل التسجيل: %s", exc)
            return False

    # ------------------------------------------------------------ transcribe
    def transcribe(self, path: str) -> str:
        if not self.whisper_cli or not self.whisper_model:
            return ""
        command = [
            self.whisper_cli,
            "-m", self.whisper_model,
            "-f", path,
            "-l", self.language,
            "-nt",   # من غير طوابع زمنية
            "-np",   # من غير رسائل إضافية
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=90)
            if result.returncode != 0:
                # نسخة whisper قديمة مابتعرفش -np: بنعيد من غير الفلاجز الزيادة
                result = subprocess.run(
                    [self.whisper_cli, "-m", self.whisper_model, "-f", path],
                    capture_output=True, text=True, timeout=90,
                )
        except Exception as exc:  # noqa: BLE001
            self.log.warning("فشل whisper: %s", exc)
            return ""
        text = (result.stdout or "").strip()
        if not text:
            self.log.debug("whisper رجع فاضي (stderr: %s)", (result.stderr or "")[:200])
        return " ".join(text.split())

    def listen_once(self) -> Optional[str]:
        """بيسجّل ويفرّغ. بيرجع النص أو None لو حاجة مش متاحة."""
        if not self.available:
            return None
        handle, path = tempfile.mkstemp(suffix=".wav", prefix="turath_")
        os.close(handle)
        try:
            self.log.info("بسمع %s ثانية...", int(self.record_s))
            started = time.time()
            if not self.record(path):
                return None
            self.log.debug("التسجيل خلص في %.1f ثانية", time.time() - started)
            text = self.transcribe(path)
            if text:
                self.log.info("سمعت: %s", text)
            return text or None
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info["whisper"] = self.whisper_cli or None
        return info
