"""قراءة الإعدادات من config.json مع قيم افتراضية لو الملف ناقص أو فيه مفتاح غلط."""
from __future__ import annotations

import json
import os
from typing import Any, Dict


DEFAULTS: Dict[str, Any] = {
    "robot": {
        "name": "تراث",
        "language": "ar",
        "loop_hz": 5,
        "log_dir": "logs",
        "data_dir": "data",
        "autostart_tour": False,
    },
    "safety": {
        "drive_timeout_s": 1.0,
        "max_speed": 0.7,
        "obstacle_stop_cm": 25,
        "estop_pin": 22,
    },
    "motors": {
        "backend": "auto",
        "pwm_hz": 1000,
        "invert_left": False,
        "invert_right": False,
        "left": {"rpwm": 5, "lpwm": 6, "en": 16},
        "right": {"rpwm": 26, "lpwm": 27, "en": 17},
    },
    "esp32": {"port": "/dev/ttyUSB0", "baud": 115200, "timeout_s": 0.3, "telemetry_hz": 10},
    "servos": {
        "enabled": True,
        "backend": "auto",
        "pan": {"pin": 12, "min": 20, "max": 160, "center": 90},
        "tilt": {"pin": 13, "min": 30, "max": 150, "center": 90},
    },
    "ultrasonic": {
        "backend": "auto",
        "max_distance_m": 3.0,
        "sensors": {
            "front": {"trigger": 23, "echo": 24},
            "left": {"trigger": 25, "echo": 8},
            "right": {"trigger": 7, "echo": 21},
        },
    },
    "gps": {"enabled": True, "port": "/dev/serial0", "baud": 9600, "fix_timeout_s": 30},
    "imu": {
        "enabled": True,
        "bus": 1,
        "mpu6050_addr": 0x68,
        "compass_addr": 0x0D,
        "declination_deg": 4.5,
    },
    "camera": {"backend": "auto", "width": 1280, "height": 720, "warmup_s": 2},
    "landmark": {
        "enabled": True,
        "model": "models/model.tflite",
        "labels": "models/labels.txt",
        "input_size": 224,
        "threshold": 0.55,
    },
    "crowd": {
        "enabled": True,
        "model": "models/yolov8n_ncnn_model",
        "imgsz": 416,
        "frames": 5,
        "threshold_people": 5,
        "check_interval_s": 10,
    },
    "voice": {
        "enabled": True,
        "record_s": 8,
        "alsa_device": "default",
        "whisper_cli": "",
        "whisper_model": "",
        "language": "auto",
    },
    "tts": {
        "engine": "espeak",
        "espeak_voice_ar": "ar",
        "espeak_voice_en": "en",
        "rate": 145,
        "gtts_fallback": True,
    },
    "nav": {
        "waypoint_radius_m": 2.0,
        "speed": 0.45,
        "turn_speed": 0.4,
        "use_compass": True,
        "gps_required": False,
    },
    "db": {"path": "data/turath.db"},
    "photo": {
        "enabled": True,
        "host": "0.0.0.0",
        "port": 8080,
        "public_base_url": "",
        "photos_dir": "data/photos",
        "countdown_s": 5,
        "qr_size": 10,
    },
}


def _deep_merge(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Config:
    """وصول للإعدادات بنقط: cfg.get("motors.backend", "auto")."""

    def __init__(self, data: Dict[str, Any] | None = None, path: str = ""):
        self.data = _deep_merge(DEFAULTS, data or {})
        self.path = path

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def section(self, name: str) -> Dict[str, Any]:
        value = self.get(name, {})
        return value if isinstance(value, dict) else {}

    def resolve(self, dotted: str, default: str = "") -> str:
        """مسارات الملفات بتتحسب من مكان config.json لو المسار نسبي."""
        value = self.get(dotted, default)
        if not value:
            return default
        if os.path.isabs(value):
            return value
        root = os.path.dirname(os.path.abspath(self.path)) if self.path else os.getcwd()
        return os.path.join(root, value)


def load(path: str | None = None) -> Config:
    """يقرأ config.json. لو الملف مش موجود أو بايظ بيرجع الافتراضي بدل ما يقع."""
    if path is None:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(here, "config.json")
    data: Dict[str, Any] = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception as exc:  # noqa: BLE001 - إعداد بايظ مايوقفش الروبوت
            print(f"[config] تعذر قراءة {path}: {exc} - هستخدم القيم الافتراضية")
            data = {}
    else:
        print(f"[config] مفيش ملف إعدادات في {path} - هستخدم القيم الافتراضية")
    return Config(data, path=path)
