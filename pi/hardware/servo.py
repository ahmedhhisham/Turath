"""سيرفو الرأس: بان (يمين/شمال) وتِلت (فوق/تحت) - 2 × MG90S.

بيشتغل بـ gpiozero (لو متسطّب) أو عن طريق الـESP32، وإلا بيتعلّم إنه مش متاح.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .base import Component, clamp, try_import


class PanTilt(Component):
    name = "servos"

    def __init__(self, cfg: Any, log: Any, link: Optional[Any] = None):
        super().__init__(cfg, log)
        self.link = link
        self.enabled = bool(cfg.get("servos.enabled", True))
        pan = cfg.section("servos").get("pan", {})
        tilt = cfg.section("servos").get("tilt", {})
        self.pan_range = (float(pan.get("min", 20)), float(pan.get("max", 160)))
        self.tilt_range = (float(tilt.get("min", 30)), float(tilt.get("max", 150)))
        self.pan_center = float(pan.get("center", 90))
        self.tilt_center = float(tilt.get("center", 90))
        self.pan_pin = pan.get("pin", 12)
        self.tilt_pin = tilt.get("pin", 33)
        self.pan = self.pan_center
        self.tilt = self.tilt_center
        self._pan_dev = None
        self._tilt_dev = None
        self._mode = "none"

    def start(self) -> bool:
        if not self.enabled:
            return self._fail("السيرفو مقفول في الإعدادات", "info")

        wanted = str(self.cfg.get("servos.backend", "auto")).lower()

        if wanted in ("auto", "gpio"):
            servo = self._make_gpio_servos()
            if servo:
                self._mode = "gpio"
                self.center()
                return self._ok(f"gpio pan={self.pan_pin} tilt={self.tilt_pin}")

        if wanted in ("auto", "esp32") and self.link is not None and getattr(self.link, "available", False):
            self._mode = "esp32"
            self.center()
            return self._ok("عن طريق ESP32")

        return self._fail("مفيش طريقة للتحكم في السيرفو (gpiozero مش متسطبة ولا ESP32 متوصل)")

    def _make_gpio_servos(self) -> bool:
        gpiozero = try_import("gpiozero")
        if gpiozero is None:
            return False
        # pigpio أدق في السيرفو من PWM البرمجي، بنجرّبه الأول
        pigpio_factory = try_import("gpiozero.pins.pigpio")
        if pigpio_factory is not None:
            try:
                import pigpio  # noqa: F401

                gpiozero.Device.pin_factory = pigpio_factory.PiGPIOFactory()
                self.log.info("باستخدام pigpio للسيرفو")
            except Exception as exc:  # noqa: BLE001
                self.log.debug("pigpio مش شغال: %s", exc)
        try:
            self._pan_dev = gpiozero.Servo(
                self.pan_pin, min_pulse_width=0.5 / 1000, max_pulse_width=2.4 / 1000
            )
            self._tilt_dev = gpiozero.Servo(
                self.tilt_pin, min_pulse_width=0.5 / 1000, max_pulse_width=2.4 / 1000
            )
            return True
        except Exception as exc:  # noqa: BLE001
            self.log.warning("مش قادر أظبط السيرفو على GPIO: %s", exc)
            return False

    def stop(self) -> None:
        self.center()
        for device in (self._pan_dev, self._tilt_dev):
            try:
                if device is not None:
                    device.close()
            except Exception:  # noqa: BLE001
                pass
        self._pan_dev = self._tilt_dev = None
        self.available = False

    # --------------------------------------------------------------- motion
    def look(self, pan: float, tilt: float) -> None:
        self.pan = clamp(float(pan), *self.pan_range)
        self.tilt = clamp(float(tilt), *self.tilt_range)
        if self._mode == "gpio":
            try:
                # gpiozero.Servo.value من -1 لـ 1
                self._pan_dev.value = _to_unit(self.pan)
                self._tilt_dev.value = _to_unit(self.tilt)
            except Exception as exc:  # noqa: BLE001
                self.log.debug("فشل تحريك السيرفو: %s", exc)
        elif self._mode == "esp32":
            try:
                self.link.servos(self.pan, self.tilt)
            except Exception as exc:  # noqa: BLE001
                self.log.debug("فشل أمر السيرفو للـESP32: %s", exc)

    def center(self) -> None:
        self.look(self.pan_center, self.tilt_center)

    def sweep(self) -> None:
        """لفة سريعة يمين وشمال - بتستخدم في البحث عن الزائر أو المكان."""
        for pan in (self.pan_range[0], self.pan_range[1], self.pan_center):
            self.look(pan, self.tilt_center)

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info.update({"mode": self._mode, "pan": round(self.pan), "tilt": round(self.tilt)})
        return info


def _to_unit(angle: float) -> float:
    """درجات 0..180 -> قيمة gpiozero -1..1."""
    return (clamp(angle, 0.0, 180.0) - 90.0) / 90.0
