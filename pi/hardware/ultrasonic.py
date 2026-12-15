"""3 حساسات HC-SR04 (أمامي/شمال/يمين).

مصدر القراءة بيتحدد تلقائيًا:
  esp32 : الباي بياخد القراءات من تيليمتري الـESP32
  gpio  : الباي بيقرا الحساسات مباشرة (لازم مقاومة 1k/2k على خط الإيكو)
  none  : مفيش قراءات - بنفترض إن الطريق فاضي وبنكمّل
"""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

from .base import Component, try_import

SIDES = ("front", "left", "right")


class DistanceSensors(Component):
    name = "ultrasonic"

    def __init__(self, cfg: Any, log: Any, link: Optional[Any] = None):
        super().__init__(cfg, log)
        self.link = link
        self.max_distance_m = float(cfg.get("ultrasonic.max_distance_m", 3.0))
        self.pins = cfg.section("ultrasonic").get("sensors", {})
        self._devices: Dict[str, Any] = {}
        self._mode = "none"
        self._last: Dict[str, Optional[float]] = {side: None for side in SIDES}

    def start(self) -> bool:
        wanted = str(self.cfg.get("ultrasonic.backend", "auto")).lower()

        if wanted in ("auto", "gpio"):
            if self._make_gpio():
                self._mode = "gpio"
                return self._ok("3 حساسات على GPIO")

        if wanted in ("auto", "esp32") and self.link is not None and getattr(self.link, "available", False):
            self._mode = "esp32"
            return self._ok("عن طريق ESP32")

        return self._fail("مفيش حساسات مسافة - هل الطريق فاضي على طول", "warning")

    def _make_gpio(self) -> bool:
        gpiozero = try_import("gpiozero")
        if gpiozero is None:
            return False
        try:
            for side in SIDES:
                pins = self.pins.get(side, {})
                self._devices[side] = gpiozero.DistanceSensor(
                    echo=pins["echo"], trigger=pins["trigger"], max_distance=self.max_distance_m
                )
            return True
        except Exception as exc:  # noqa: BLE001
            self.log.warning("مش قادر أظبط حساسات المسافة: %s", exc)
            self._devices.clear()
            return False

    def stop(self) -> None:
        for device in self._devices.values():
            try:
                device.close()
            except Exception:  # noqa: BLE001
                pass
        self._devices.clear()
        self.available = False

    # ---------------------------------------------------------------- read
    def read(self) -> Dict[str, Optional[float]]:
        """بيرجع المسافات بالسنتيمتر لكل ناحية. None = مفيش قراءة."""
        if self._mode == "esp32":
            values = self.link.ultrasonic() if self.link else None
            if values:
                self._last = {side: _clean(values.get(side)) for side in SIDES}
            return dict(self._last)

        if self._mode == "gpio":
            for side, device in self._devices.items():
                try:
                    meters = device.distance
                    self._last[side] = None if meters is None else round(float(meters) * 100.0, 1)
                except Exception:  # noqa: BLE001 - قراءة فاشلة مايوقفش اللوب
                    self._last[side] = None
            return dict(self._last)

        return {side: None for side in SIDES}

    def front_cm(self) -> Optional[float]:
        return self.read().get("front")

    def min_cm(self) -> Optional[float]:
        values = [value for value in self.read().values() if value is not None]
        return min(values) if values else None

    def is_blocked(self, threshold_cm: float = 25.0) -> bool:
        front = self.front_cm()
        return front is not None and front < threshold_cm


def _clean(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0 or number > 400:  # قراءة HC-SR04 الخارجة عن المدى معناها "مفيش حاجة"
        return None
    return round(number, 1)
