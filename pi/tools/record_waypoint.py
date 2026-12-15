"""تسجيل إحداثيات مكان على المسار من الـGPS (قبل العرض).

الطريقة:
  1. وقّف الروبوت في المكان اللي عايزه بالظبط
  2. شغّل:  python3 -m pi.tools.record_waypoint ai_faculty
  3. استنى لحد ما يطلع متوسط 10 قراءات، وانسخ السطر في data/turath.db
     (أو استخدم --write عشان يحدّث الداتابيز لوحده)

لو عايز تعاير المسار كله بسرعة من غير روبوت، استخدم أي تطبيق GPS على الموبايل
وخد الإحداثيات منه.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time

from .. import config as config_module
from ..content.db import ContentDB
from ..hardware.gps import GPS
from ..logs import setup as setup_logs


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="سجّل إحداثيات مكان")
    parser.add_argument("slug", help="اسم المكان في الداتابيز، مثال: ai_faculty")
    parser.add_argument("--config", default=None)
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--write", action="store_true", help="حدّث الداتابيز بالنتيجة")
    args = parser.parse_args(argv)

    cfg = config_module.load(args.config)
    log = setup_logs(cfg.resolve("robot.log_dir", "logs"), "INFO")

    db = ContentDB(cfg, log)
    db.start()
    if not db.available:
        print("مش قادر أفتح قاعدة البيانات:", db.reason)
        return 1

    place = db.place(args.slug)
    if place is None:
        print(f"مفيش مكان بالاسم {args.slug}. المتاح:")
        for item in db.places():
            print("  -", item["slug"], "|", item["name_ar"])
        return 1

    gps = GPS(cfg, log)
    if not gps.start():
        print("GPS مش شغال:", gps.reason)
        print("اتأكد من التوصيل و /dev/serial0 و sudo usermod -aG dialout $USER")
        db.stop()
        return 1

    print("بستنى فيكس GPS...")
    deadline = time.time() + 60
    while not gps.has_fix() and time.time() < deadline:
        time.sleep(1)

    if not gps.has_fix():
        print("مفيش فيكس. جرّب في مكان مكشوف (بره المبنى).")
        gps.stop()
        db.stop()
        return 1

    latitudes, longitudes = [], []
    while len(latitudes) < args.samples:
        position = gps.position()
        if position:
            latitudes.append(position[0])
            longitudes.append(position[1])
            print(f"  قراءة {len(latitudes)}/{args.samples}: {position[0]:.6f}, {position[1]:.6f}")
        time.sleep(1)

    lat = round(statistics.median(latitudes), 6)
    lon = round(statistics.median(longitudes), 6)
    print(f"\nالمكان: {place['name_ar']}\nlat = {lat}\nlon = {lon}\n")

    if args.write:
        if db.set_position(args.slug, lat, lon):
            print("تم التحديث في قاعدة البيانات.")
        else:
            print("فشل التحديث.")

    gps.stop()
    db.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
