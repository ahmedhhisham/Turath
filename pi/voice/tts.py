"""كلام الروبوت: espeak-ng (offline) أو gTTS (أونلاين، صوته أحلى).

لو مفيش أي واحد منهم، speak() بترجع False والتطبيق بيكمّل بصمت
(والنص بيتكتب على الشاشة عشان الزائر يقراه).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
from typing import Any, Dict, Optional

from ..hardware.base import Component, try_import

_ARABIC = re.compile(r"[\u0600-\u06FF]")


class TextToSpeech(Component):
    name = "tts"

    def __init__(self, cfg: Any, log: Any):
        super().__init__(cfg, log)
        self.engine = str(cfg.get("tts.engine", "espeak")).lower()
        self.voice_ar = str(cfg.get("tts.espeak_voice_ar", "ar"))
        self.voice_en = str(cfg.get("tts.espeak_voice_en", "en"))
        self.rate = str(int(cfg.get("tts.rate", 145)))
        self.gtts_fallback = bool(cfg.get("tts.gtts_fallback", True))
        self._lock = threading.Lock()
        self._espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        self._player = shutil.which("mpg123") or shutil.which("ffplay") or shutil.which("aplay")
        self._gtts = try_import("gtts")

    def start(self) -> bool:
        engines = []
        if self._espeak:
            engines.append("espeak")
        if self._gtts is not None and self._player:
            engines.append("gtts")
        if not engines:
            return self._fail("مفيش espeak ولا gTTS - الروبوت هيسكت (النص على الشاشة بس)", "warning")
        if self.engine not in engines:
            self.engine = engines[0]
        return self._ok(" + ".join(engines))

    def speak(self, text: str, language: Optional[str] = None) -> bool:
        text = (text or "").strip()
        if not text:
            return False
        language = language or ("ar" if _ARABIC.search(text) else "en")
        with self._lock:
            if self.engine == "gtts" and self._gtts is not None:
                if self._speak_gtts(text, language):
                    return True
            if self._espeak:
                return self._speak_espeak(text, language)
            if self.gtts_fallback and self._gtts is not None:
                return self._speak_gtts(text, language)
        return False

    def _speak_espeak(self, text: str, language: str) -> bool:
        voice = self.voice_ar if language.startswith("ar") else self.voice_en
        command = [self._espeak, "-v", voice, "-s", self.rate, text]
        try:
            result = subprocess.run(command, capture_output=True, timeout=120)
            return result.returncode == 0
        except Exception as exc:  # noqa: BLE001
            self.log.warning("فشل espeak: %s", exc)
            return False

    def _speak_gtts(self, text: str, language: str) -> bool:
        if self._gtts is None or not self._player:
            return False
        path = ""
        try:
            tts = self._gtts.gTTS(text=text, lang="ar" if language.startswith("ar") else "en")
            handle, path = tempfile.mkstemp(suffix=".mp3", prefix="turath_tts_")
            os.close(handle)
            tts.save(path)
            player = os.path.basename(self._player)
            if player == "mpg123":
                command = [self._player, "-q", path]
            elif player == "ffplay":
                command = [self._player, "-nodisp", "-autoexit", "-loglevel", "quiet", path]
            else:
                command = [self._player, path]
            result = subprocess.run(command, capture_output=True, timeout=120)
            return result.returncode == 0
        except Exception as exc:  # noqa: BLE001 - غالبًا مفيش نت
            self.log.warning("فشل gTTS: %s", exc)
            return False
        finally:
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info["engine"] = self.engine
        return info
