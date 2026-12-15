"""التحكم في الموتورات عن طريق درايفر BTS7960 (واحد لكل ناحية).

تلات طرق تشغيل، بيتختاروا تلقائيًا حسب اللي متوصل:
  esp32 : الباي يبعت الأوامر للـESP32 (المسار الأساسي في خطة التوصيل)
  gpio  : الباي يوصّل BTS7960 على بيداته مباشرة (خطة بديلة)
  none  : مفيش موتورات (تشغيل على اللابتوب للتجربة) - بيطبع الأوامر بس

فيه حارس أمان: لو مفيش أمر جديد خلال safety.drive_timeout_s الموتورات بتقف.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Optional

from .base import Component, clamp, try_import


class _Backend:
    name = "none"

    def set(self, left: float, right: float) -> None:  # -1..1
        raise NotImplementedError

    def close(self) -> None:
        pass


class _NoneBackend(_Backend):
    name = "none"

    def __init__(self, log: Any):
        self.log = log
        self._last = (0.0, 0.0)

    def set(self, left: float, right: float) -> None:
        # بنطبع بس عند التغيير عشان اللوج مايتغرقش
        if abs(left - self._last[0]) > 0.05 or abs(right - self._last[1]) > 0.05:
            self._last = (left, right)
            self.log.debug("موتورات (وهمي): left=%.2f right=%.2f", left, right)


class _Esp32Backend(_Backend):
    name = "esp32"

    def __init__(self, link: Any):
        self.link = link

    def set(self, left: float, right: float) -> None:
        self.link.drive(left * 100.0, right * 100.0)

    def close(self) -> None:
        self.link.stop_motors()


class _GpioBackend(_Backend):
    name = "gpio"

    def __init__(self, cfg: Any, log: Any):
        gpiozero = try_import("gpiozero")
        if gpiozero is None:
            raise RuntimeError("gpiozero مش متسطبة (sudo apt install python3-gpiozero)")
        self.log = log
        pwm_hz = int(cfg.get("motors.pwm_hz", 1000))
        left = cfg.section("motors").get("left", {})
        right = cfg.section("motors").get("right", {})
        self._pins = []
        for side in (left, right):
            for key in ("rpwm", "lpwm", "en"):
                self._pins.append(side[key])
        self.l_rpwm = gpiozero.PWMOutputDevice(left["rpwm"], frequency=pwm_hz, initial_value=0)
        self.l_lpwm = gpiozero.PWMOutputDevice(left["lpwm"], frequency=pwm_hz, initial_value=0)
        self.r_rpwm = gpiozero.PWMOutputDevice(right["rpwm"], frequency=pwm_hz, initial_value=0)
        self.r_lpwm = gpiozero.PWMOutputDevice(right["lpwm"], frequency=pwm_hz, initial_value=0)
        self.l_en = gpiozero.DigitalOutputDevice(left["en"], initial_value=True)
        self.r_en = gpiozero.DigitalOutputDevice(right["en"], initial_value=True)

    @staticmethod
    def _side(rpwm: Any, lpwm: Any, value: float) -> None:
        if value >= 0:
            rpwm.value = value
            lpwm.value = 0.0
        else:
            rpwm.value = 0.0
            lpwm.value = -value

    def set(self, left: float, right: float) -> None:
        self._side(self.l_rpwm, self.l_lpwm, left)
        self._side(self.r_rpwm, self.r_lpwm, right)

    def close(self) -> None:
        try:
            self.set(0.0, 0.0)
            for device in (self.l_rpwm, self.l_lpwm, self.r_rpwm, self.r_lpwm):
                device.close()
            self.l_en.close()
            self.r_en.close()
        except Exception:  # noqa: BLE001
            pass


class MotorController(Component):
    name = "motors"

    def __init__(self, cfg: Any, log: Any, link: Optional[Any] = None):
        super().__init__(cfg, log)
        self.link = link
        self._backend: _Backend = _NoneBackend(self.log)
        self._lock = threading.RLock()
        self.max_speed = float(cfg.get("safety.max_speed", 0.7))
        self.invert_left = bool(cfg.get("motors.invert_left", False))
        self.invert_right = bool(cfg.get("motors.invert_right", False))
        self.timeout_s = float(cfg.get("safety.drive_timeout_s", 1.0))
        self._last_cmd = 0.0
        self._current = (0.0, 0.0)
        self._watchdog: Optional[threading.Thread] = None
        self._running = False

    # ---------------------------------------------------------------- start
    def start(self) -> bool:
        wanted = str(self.cfg.get("motors.backend", "auto")).lower()
        tried = []

        if wanted in ("auto", "esp32") and self.link is not None and getattr(self.link, "available", False):
            self._backend = _Esp32Backend(self.link)
            tried.append("esp32")

        if self._backend.name == "none" and wanted in ("auto", "gpio"):
            try:
                self._backend = _GpioBackend(self.cfg, self.log)
                tried.append("gpio")
            except Exception as exc:  # noqa: BLE001
                self.log.debug("GPIO مش متاح: %s", exc)

        if self._backend.name == "none":
            self._backend = _NoneBackend(self.log)

        self._running = True
        self._watchdog = threading.Thread(target=self._watch, name="motor-watchdog", daemon=True)
        self._watchdog.start()

        if self._backend.name == "none":
            return self._fail("مفيش موتورات متوصلة - أوامر بتتطبع بس (وضع تجربة)", "warning")
        return self._ok(f"backend={self._backend.name} (جرّبت: {', '.join(tried) or 'لا شيء'})")

    def stop(self) -> None:
        self._running = False
        with self._lock:
            try:
                self._backend.set(0.0, 0.0)
            except Exception:  # noqa: BLE001
                pass
            self._backend.close()
        self.available = False

    # --------------------------------------------------------------- drive
    def drive(self, left: float, right: float) -> None:
        """left/right من -1 لـ 1. بيقفل على max_speed وبيطبّق العكس لو مظبوط."""
        left = clamp(float(left), -1.0, 1.0) * self.max_speed
        right = clamp(float(right), -1.0, 1.0) * self.max_speed
        if self.invert_left:
            left = -left
        if self.invert_right:
            right = -right
        with self._lock:
            self._current = (left, right)
            self._last_cmd = time.time()
            try:
                self._backend.set(left, right)
            except Exception as exc:  # noqa: BLE001
                self.log.warning("فشل أمر الموتور: %s", exc)

    def stop_now(self) -> None:
        with self._lock:
            self._current = (0.0, 0.0)
            self._last_cmd = time.time()
            try:
                self._backend.set(0.0, 0.0)
            except Exception:  # noqa: BLE001
                pass

    # مناورة بسيطة
    def forward(self, speed: float = 0.5) -> None:
        self.drive(speed, speed)

    def backward(self, speed: float = 0.5) -> None:
        self.drive(-speed, -speed)

    def turn_left(self, speed: float = 0.4) -> None:
        self.drive(-speed, speed)

    def turn_right(self, speed: float = 0.4) -> None:
        self.drive(speed, -speed)

    # ------------------------------------------------------------- watchdog
    def _watch(self) -> None:
        while self._running:
            time.sleep(0.1)
            if self.timeout_s <= 0:
                continue
            with self._lock:
                stale = (time.time() - self._last_cmd) > self.timeout_s
                moving = abs(self._current[0]) > 0.01 or abs(self._current[1]) > 0.01
                if stale and moving:
                    self._current = (0.0, 0.0)
                    try:
                        self._backend.set(0.0, 0.0)
                    except Exception:  # noqa: BLE001
                        pass
                    self.log.debug("حارس الأمان: وقّف الموتورات (مفيش أمر جديد)")

    def status(self) -> dict:
        info = super().status()
        info["backend"] = self._backend.name
        info["left"] = round(self._current[0], 2)
        info["right"] = round(self._current[1], 2)
        return info
