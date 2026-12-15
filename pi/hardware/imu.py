"""IMU: MPU6050 (ميل/تسارع) + بوصلة GY-271 (اتجاه) على I2C.

GY-271 بيتوفر بنسختين: HMC5883L على 0x1E، أو QMC5883L على 0x0D.
الكود بيجرّب الاتنين لوحده. لو الحساس مش متوصل، heading() بترجع None
والنافيجيشن بيمشي على GPS بس.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any, Dict, Optional, Tuple

from .base import Component, try_import

HMC5883L = 0x1E
QMC5883L = 0x0D


class IMU(Component):
    name = "imu"

    def __init__(self, cfg: Any, log: Any):
        super().__init__(cfg, log)
        self.bus_num = int(cfg.get("imu.bus", 1))
        self.mpu_addr = int(cfg.get("imu.mpu6050_addr", 0x68))
        self.compass_addr = int(cfg.get("imu.compass_addr", QMC5883L))
        self.declination = float(cfg.get("imu.declination_deg", 4.5))
        self._bus = None
        self._compass_kind = ""
        self._lock = threading.Lock()
        self._heading: Optional[float] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> bool:
        if not bool(self.cfg.get("imu.enabled", True)):
            return self._fail("IMU مقفول في الإعدادات", "info")
        smbus2 = try_import("smbus2")
        if smbus2 is None:
            return self._fail("مكتبة smbus2 مش متسطبة (sudo apt install python3-smbus)")
        try:
            self._bus = smbus2.SMBus(self.bus_num)
        except Exception as exc:  # noqa: BLE001
            return self._fail(f"I2C bus {self.bus_num} مش متاح: {exc}")

        found = []
        if self._init_mpu():
            found.append("MPU6050")
        if self._init_compass():
            found.append(f"بوصلة {self._compass_kind}")
        if not found:
            return self._fail("مفيش MPU6050 ولا بوصلة على I2C")

        self._running = True
        self._thread = threading.Thread(target=self._loop, name="imu", daemon=True)
        self._thread.start()
        return self._ok(" + ".join(found))

    def stop(self) -> None:
        self._running = False
        try:
            if self._bus:
                self._bus.close()
        except Exception:  # noqa: BLE001
            pass
        self.available = False

    # ------------------------------------------------------------ init chips
    def _init_mpu(self) -> bool:
        try:
            self._bus.write_byte_data(self.mpu_addr, 0x6B, 0x00)  # wake up
            time.sleep(0.05)
            self._bus.read_byte_data(self.mpu_addr, 0x75)
            return True
        except Exception:  # noqa: BLE001
            return False

    def _init_compass(self) -> bool:
        for addr in (self.compass_addr, QMC5883L, HMC5883L):
            try:
                if addr == HMC5883L:
                    self._bus.write_byte_data(HMC5883L, 0x00, 0x70)  # 8 avg, 15 Hz
                    self._bus.write_byte_data(HMC5883L, 0x01, 0x20)  # gain
                    self._bus.write_byte_data(HMC5883L, 0x02, 0x00)  # continuous
                    self._compass_kind = "HMC5883L"
                else:
                    self._bus.write_byte_data(QMC5883L, 0x0A, 0x01)  # soft reset
                    self._bus.write_byte_data(QMC5883L, 0x0B, 0x01)  # 200Hz, 8G, OSR512
                    self._bus.write_byte_data(QMC5883L, 0x09, 0x01)  # continuous
                    self._compass_kind = "QMC5883L"
                time.sleep(0.05)
                if self._read_mag() is not None:
                    self.compass_addr = addr
                    return True
            except Exception:  # noqa: BLE001
                continue
        self._compass_kind = ""
        return False

    def _read_mag(self) -> Optional[Tuple[float, float, float]]:
        try:
            if self._compass_kind == "HMC5883L":
                data = self._bus.read_i2c_block_data(HMC5883L, 0x03, 6)
                x = _int16(data[0], data[1])
                z = _int16(data[2], data[3])
                y = _int16(data[4], data[5])
            else:
                data = self._bus.read_i2c_block_data(QMC5883L, 0x00, 6)
                x = _int16(data[1], data[0])
                y = _int16(data[3], data[2])
                z = _int16(data[5], data[4])
            if x == 0 and y == 0:
                return None
            return float(x), float(y), float(z)
        except Exception:  # noqa: BLE001
            return None

    def _read_accel(self) -> Optional[Tuple[float, float, float]]:
        try:
            data = self._bus.read_i2c_block_data(self.mpu_addr, 0x3B, 6)
            scale = 16384.0  # ±2g
            return (
                _int16(data[0], data[1]) / scale,
                _int16(data[2], data[3]) / scale,
                _int16(data[4], data[5]) / scale,
            )
        except Exception:  # noqa: BLE001
            return None

    # ---------------------------------------------------------------- loop
    def _loop(self) -> None:
        while self._running:
            mag = self._read_mag() if self._compass_kind else None
            if mag:
                x, y, _z = mag
                heading = math.degrees(math.atan2(y, x))
                heading = (heading + self.declination) % 360.0
                with self._lock:
                    self._heading = round(heading, 1)
            time.sleep(0.1)

    # ---------------------------------------------------------------- read
    def heading(self) -> Optional[float]:
        """الاتجاه بالدرجات: 0 = شمال، 90 = شرق."""
        with self._lock:
            return self._heading

    def tilt(self) -> Optional[Dict[str, float]]:
        accel = self._read_accel()
        if not accel:
            return None
        ax, ay, az = accel
        pitch = math.degrees(math.atan2(-ax, math.sqrt(ay * ay + az * az)))
        roll = math.degrees(math.atan2(ay, az))
        return {"pitch": round(pitch, 1), "roll": round(roll, 1)}

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info["compass"] = self._compass_kind or None
        info["heading"] = self.heading()
        return info


def _int16(msb: int, lsb: int) -> int:
    value = (msb << 8) | lsb
    return value - 65536 if value > 32767 else value
