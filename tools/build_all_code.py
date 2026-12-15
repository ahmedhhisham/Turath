"""بيولّد docs/ALL_CODE.txt: كل الأكواد ورا بعض في ملف واحد.

    python3 tools/build_all_code.py

الترتيب: الشرح، ثم الإعدادات، ثم الباي، ثم الـESP32، ثم المستندات.
الملفات الثنائية (الموديلات والصور) بتتخطى.
"""
from __future__ import annotations

import os
import time
from typing import List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT = os.path.join(ROOT, "docs", "ALL_CODE.txt")

# (المسار، عنوان القسم)
ORDER: List[Tuple[str, str]] = [
    ("README.md", "ابدأ من هنا"),
    ("requirements.txt", "المكتبات الأساسية"),
    ("requirements-optional.txt", "مكتبات اختيارية"),
    ("config.json", "الإعدادات"),
    ("pi/__init__.py", "حزمة الباي"),
    ("pi/main.py", "نقطة التشغيل"),
    ("pi/robot.py", "العقل: الحالات والنيّات"),
    ("pi/config.py", "قراءة الإعدادات"),
    ("pi/logs.py", "اللوج"),
    ("pi/hardware/__init__.py", "الهاردوير"),
    ("pi/hardware/base.py", "أساس المكوّنات"),
    ("pi/hardware/esp32_link.py", "الرابط مع ESP32"),
    ("pi/hardware/motors.py", "الموتورات BTS7960"),
    ("pi/hardware/servo.py", "سيرفو الرأس"),
    ("pi/hardware/ultrasonic.py", "الإلتراسونيك"),
    ("pi/hardware/gps.py", "GPS"),
    ("pi/hardware/imu.py", "MPU6050 + البوصلة"),
    ("pi/perception/__init__.py", "الإدراك"),
    ("pi/perception/camera.py", "الكاميرا"),
    ("pi/perception/landmark.py", "التعرّف على المكان"),
    ("pi/perception/crowd.py", "عدّ الناس"),
    ("pi/voice/__init__.py", "الصوت"),
    ("pi/voice/intents.py", "النيّات"),
    ("pi/voice/stt.py", "السماع"),
    ("pi/voice/tts.py", "الكلام"),
    ("pi/nav/__init__.py", "الملاحة"),
    ("pi/nav/geo.py", "مسافات واتجاهات"),
    ("pi/nav/navigator.py", "الملّاح"),
    ("pi/content/__init__.py", "المحتوى"),
    ("pi/content/seed.py", "نصوص الأماكن والردود"),
    ("pi/content/db.py", "قاعدة البيانات"),
    ("pi/photo/__init__.py", "الصور"),
    ("pi/photo/server.py", "سيرفر الصور والـQR"),
    ("pi/photo/ui.html", "شاشة الكشك"),
    ("pi/tools/__init__.py", "أدوات"),
    ("pi/tools/record_waypoint.py", "تسجيل إحداثيات مكان"),
    ("esp32/turath_esp32/turath_esp32.ino", "سكتش ESP32"),
    ("esp32/README.md", "شرح ESP32"),
    ("docs/WIRING.md", "التوصيلات"),
    ("docs/PROTOCOL.md", "البروتوكول"),
    ("models/labels.txt", "أسماء الأماكن للموديل"),
    ("models/README.md", "الموديلات"),
    ("tools/build_all_code.py", "سكربت توليد الملف ده"),
]

SKIP_EXT = {".tflite", ".jpg", ".png", ".zip", ".bin", ".mp3", ".wav", ".pyc"}
SEPARATOR = "=" * 78


def main() -> int:
    parts: List[str] = []
    parts.append(SEPARATOR)
    parts.append("روبوت تراث — كل الأكواد في ملف واحد")
    parts.append(f"اتولّد: {time.strftime('%Y-%m-%d %H:%M')}")
    parts.append("الريبو: turath/  |  التشغيل: python3 -m pi.main")
    parts.append(SEPARATOR)
    parts.append("")

    index = ["الفهرس:"]
    for number, (relative, title) in enumerate(ORDER, start=1):
        index.append(f"  {number:2d}. {title}  —  {relative}")
    parts.extend(index)
    parts.append("")

    missing = []
    for number, (relative, title) in enumerate(ORDER, start=1):
        path = os.path.join(ROOT, relative)
        if not os.path.exists(path):
            missing.append(relative)
            continue
        if os.path.splitext(relative)[1].lower() in SKIP_EXT:
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                content = handle.read().rstrip("\n")
        except Exception as exc:  # noqa: BLE001
            missing.append(f"{relative} ({exc})")
            continue
        parts.append("")
        parts.append(SEPARATOR)
        parts.append(f"[{number}] {title}  —  {relative}")
        parts.append(SEPARATOR)
        parts.append("")
        parts.append(content)

    text = "\n".join(parts) + "\n"
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as handle:
        handle.write(text)

    lines = text.count("\n") + 1
    print(f"تم: {OUTPUT}")
    print(f"الملفات: {len(ORDER) - len(missing)} | السطور: {lines} | الحجم: {len(text) / 1024:.0f} كيلوبايت")
    if missing:
        print("ناقص: " + ", ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
