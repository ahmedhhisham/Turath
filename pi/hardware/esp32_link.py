"""الرابط بين الباي والـESP32: بروتوكول نصي سطر بسطر على USB/سيريال.

البروتوكول (سطر = أمر، آخر السطر \\n، كل الردود بتبدأ بـ OK أو ERR):

  من الباي للـESP32:
    PING                     -> OK PONG turath-esp32 1
    M <left> <right>         -> OK M        (نسبة -100..100 لكل ناحية)
    STOP                     -> OK STOP
    SERVO <pan> <tilt>       -> OK SERVO    (درجات 0..180)
    US                       -> OK US <front_cm> <left_cm> <right_cm>
    ENC                      -> OK ENC <e0> <e1> <e2> <e3>
    RESETENC                 -> OK RESETENC

  من الـESP32 للباي (تيليمتري كل 100 مللي ثانية):
    T <us_f> <us_l> <us_r> <e0> <e1> <e2> <e3>

لو الـESP32 وقف أو السلك اتفصل، الباي بيكمّل من غير موتورات (أو من GPIO مباشرة).
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Any, Dict, List, Optional

from .base import Component, try_import


class Esp32Link(Component):
    name = "esp32"

    def __init__(self, cfg: Any, log: Any):
        super().__init__(cfg, log)
        self.port = cfg.get("esp32.port", "/dev/ttyUSB0")
        self.baud = int(cfg.get("esp32.baud", 115200))
        self.timeout = float(cfg.get("esp32.timeout_s", 0.3))
        self._serial = None
        self._lock = threading.RLock()
        self._reader: Optional[threading.Thread] = None
        self._running = False
        self.telemetry: Dict[str, Any] = {"us": None, "enc": None, "ts": 0.0}
        self._replies: "queue.Queue[str]" = queue.Queue()

    # ---------------------------------------------------------------- start
    def start(self) -> bool:
        serial_mod = try_import("serial")
        if serial_mod is None:
            return self._fail("مكتبة pyserial مش متسطبة")
        try:
            self._serial = serial_mod.Serial(
                self.port, self.baud, timeout=self.timeout, write_timeout=self.timeout
            )
        except Exception as exc:  # noqa: BLE001 - المنفذ مش موجود؟ نكمّل من غيره
            return self._fail(f"مش قادر أفتح {self.port}: {exc}")

        # لازم ثريد القراءة يبدأ الأول، لأنه هو اللي بيستقبل الردود
        self._running = True
        self._reader = threading.Thread(target=self._read_loop, name="esp32-reader", daemon=True)
        self._reader.start()
        time.sleep(0.1)

        reply = self.send("PING")
        if not reply.startswith("OK PONG"):
            self._running = False
            try:
                self._serial.close()
            except Exception:  # noqa: BLE001
                pass
            self._serial = None
            return self._fail("الـESP32 مش بيرد على PING")

        return self._ok(f"{self.port} @ {self.baud}")

    def stop(self) -> None:
        self._running = False
        self.send("STOP")
        try:
            if self._serial:
                self._serial.close()
        except Exception:  # noqa: BLE001
            pass
        self._serial = None
        self.available = False

    # ----------------------------------------------------------------- io
    def send(self, command: str) -> str:
        """بيبعت أمر ويستنى الرد (OK/ERR). بيرجع "" لو السيريال مش متاح أو مفيش رد.

        كل القراءة بتحصل في ثريد واحد، فمفيش سطرين بيتخانقوا على نفس البافر.
        """
        if self._serial is None:
            return ""
        while not self._replies.empty():
            try:
                self._replies.get_nowait()
            except queue.Empty:
                break
        with self._lock:
            try:
                self._serial.write((command.strip() + "\n").encode("ascii", "ignore"))
                self._serial.flush()
            except Exception as exc:  # noqa: BLE001 - فقدان الاتصال مايوقفش التطبيق
                self.log.warning("السيريال فصل: %s", exc)
                self.available = False
                return ""
        try:
            return self._replies.get(timeout=self.timeout)
        except queue.Empty:
            self.log.debug("مفيش رد على الأمر: %s", command)
            return ""

    def _read_loop(self) -> None:
        while self._running and self._serial is not None:
            try:
                raw = self._serial.readline()
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
                continue
            if not raw:
                continue
            line = raw.decode("ascii", "ignore").strip()
            if not line:
                continue
            if line.startswith("T "):
                parts = line[2:].split()
                if len(parts) < 7:
                    continue
                try:
                    values = [float(part) for part in parts[:7]]
                except ValueError:
                    continue
                self.telemetry = {
                    "us": {"front": values[0], "left": values[1], "right": values[2]},
                    "enc": values[3:7],
                    "ts": time.time(),
                }
                continue
            if line.startswith("OK") or line.startswith("ERR"):
                self._replies.put(line)

    # -------------------------------------------------------------- actions
    def drive(self, left: float, right: float) -> bool:
        """left/right من -100 لـ 100."""
        reply = self.send(f"M {int(round(left))} {int(round(right))}")
        return reply.startswith("OK")

    def stop_motors(self) -> bool:
        return self.send("STOP").startswith("OK")

    def servos(self, pan: float, tilt: float) -> bool:
        return self.send(f"SERVO {int(pan)} {int(tilt)}").startswith("OK")

    def ultrasonic(self) -> Optional[Dict[str, float]]:
        # التيليمتري بتوصل 10 مرات في الثانية، فمش محتاجين نسأل كل مرة
        if self.telemetry.get("us") and self.telemetry_age() < 0.5:
            return dict(self.telemetry["us"])
        reply = self.send("US")
        if reply.startswith("OK US"):
            parts = reply.split()[2:5]
            try:
                return {"front": float(parts[0]), "left": float(parts[1]), "right": float(parts[2])}
            except (ValueError, IndexError):
                return None
        return self.telemetry.get("us")

    def encoders(self) -> Optional[List[float]]:
        if self.telemetry.get("enc") and self.telemetry_age() < 0.5:
            return list(self.telemetry["enc"])
        reply = self.send("ENC")
        if reply.startswith("OK ENC"):
            try:
                return [float(part) for part in reply.split()[2:6]]
            except ValueError:
                return None
        return self.telemetry.get("enc")

    def telemetry_age(self) -> float:
        return time.time() - float(self.telemetry.get("ts") or 0.0)
