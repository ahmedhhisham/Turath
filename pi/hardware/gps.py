"""GPS NEO-6M على منفذ السيريال + قراءة NMEA بـ pynmea2.

بيشتغل في ثريد لوحده، والتطبيق بياخد آخر موقع معروف. لو الحساس مش متوصل
أو مفيش فيكس، position() بترجع None والنافيجيشن بيتحوّل للوضع اليدوي.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional, Tuple

from .base import Component, try_import


class GPS(Component):
    name = "gps"

    def __init__(self, cfg: Any, log: Any):
        super().__init__(cfg, log)
        self.port = cfg.get("gps.port", "/dev/serial0")
        self.baud = int(cfg.get("gps.baud", 9600))
        self._serial = None
        self._pynmea2 = None
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._fix: Optional[Dict[str, Any]] = None
        self.sentences = 0

    def start(self) -> bool:
        if not bool(self.cfg.get("gps.enabled", True)):
            return self._fail("GPS مقفول في الإعدادات", "info")
        self._pynmea2 = try_import("pynmea2")
        if self._pynmea2 is None:
            return self._fail("مكتبة pynmea2 مش متسطبة")
        serial_mod = try_import("serial")
        if serial_mod is None:
            return self._fail("مكتبة pyserial مش متسطبة")
        try:
            self._serial = serial_mod.Serial(self.port, self.baud, timeout=1)
        except Exception as exc:  # noqa: BLE001
            return self._fail(f"مش قادر أفتح {self.port}: {exc}")

        self._running = True
        self._thread = threading.Thread(target=self._loop, name="gps", daemon=True)
        self._thread.start()
        return self._ok(f"{self.port} @ {self.baud}")

    def stop(self) -> None:
        self._running = False
        try:
            if self._serial:
                self._serial.close()
        except Exception:  # noqa: BLE001
            pass
        self.available = False

    def _loop(self) -> None:
        while self._running and self._serial is not None:
            try:
                raw = self._serial.readline()
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
                continue
            if not raw:
                continue
            try:
                sentence = self._pynmea2.parse(raw.decode("ascii", "ignore"), check=False)
            except Exception:  # noqa: BLE001 - سطر NMEA تالف بيتخطى
                continue
            self.sentences += 1
            kind = getattr(sentence, "sentence_type", "")
            if kind not in ("GGA", "RMC"):
                continue
            lat = getattr(sentence, "latitude", None)
            lon = getattr(sentence, "longitude", None)
            if lat is None or lon is None:
                continue
            with self._lock:
                self._fix = {
                    "lat": float(lat),
                    "lon": float(lon),
                    "quality": int(getattr(sentence, "gps_qual", 0) or 0),
                    "sats": int(getattr(sentence, "num_sats", 0) or 0),
                    "hdop": float(getattr(sentence, "horizontal_dil", 0) or 0),
                    "ts": time.time(),
                }

    # ---------------------------------------------------------------- read
    def fix(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            return dict(self._fix) if self._fix else None

    def position(self, max_age_s: float = 5.0) -> Optional[Tuple[float, float]]:
        fix = self.fix()
        if not fix:
            return None
        if fix["quality"] <= 0:
            return None
        if time.time() - fix["ts"] > max_age_s:
            return None
        return fix["lat"], fix["lon"]

    def has_fix(self) -> bool:
        return self.position() is not None

    def status(self) -> Dict[str, Any]:
        info = super().status()
        fix = self.fix()
        info["sentences"] = self.sentences
        info["fix"] = None if not fix else {
            "lat": round(fix["lat"], 6),
            "lon": round(fix["lon"], 6),
            "sats": fix["sats"],
            "quality": fix["quality"],
        }
        return info
