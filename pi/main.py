"""نقطة التشغيل: python3 -m pi.main

أمثلة:
  python3 -m pi.main                  # تشغيل كامل على الباي
  python3 -m pi.main --check          # فحص القطع: إيه المتاح وإيه لأ، من غير تشغيل
  python3 -m pi.main --sim            # تجربة على اللابتوب من غير أي هاردوير
  python3 -m pi.main --port 8080      # تحديد بورت شاشة الصور
"""
from __future__ import annotations

import argparse
import os
import signal
import sys
import time
from typing import Any

from . import config as config_module
from .logs import setup as setup_logs
from .robot import STATE_LABELS, RobotApp


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="روبوت تراث - مرشد الجولة")
    parser.add_argument("--config", default=None, help="مسار config.json")
    parser.add_argument("--check", action="store_true", help="افحص القطع واطلع")
    parser.add_argument("--sim", action="store_true", help="وضع التجربة: من غير هاردوير")
    parser.add_argument("--port", type=int, default=None, help="بورت شاشة الصور (افتراضي 8080)")
    parser.add_argument("--host", default=None, help="عنوان الاستماع لشاشة الصور")
    parser.add_argument("--tour", action="store_true", help="ابدأ الجولة أول ما يقوم")
    parser.add_argument("--no-voice", action="store_true", help="اقفل الصوت (STT/TTS)")
    parser.add_argument("--log-level", default="INFO")
    return parser.parse_args(argv)


def apply_overrides(cfg: Any, args: argparse.Namespace) -> None:
    if args.port:
        cfg.data["photo"]["port"] = args.port
    if args.host:
        cfg.data["photo"]["host"] = args.host
    if args.no_voice:
        cfg.data["voice"]["enabled"] = False
        cfg.data["tts"]["engine"] = "none"
    if args.sim:
        # على اللابتوب: مفيش GPIO ولا سيريال - بس الكاميرا (لو موجودة) والشاشة والصور
        cfg.data["motors"]["backend"] = "none"
        cfg.data["servos"]["enabled"] = False
        cfg.data["ultrasonic"]["backend"] = "none"
        cfg.data["gps"]["enabled"] = False
        cfg.data["imu"]["enabled"] = False
        cfg.data["photo"]["host"] = "127.0.0.1"
        cfg.data["nav"]["gps_required"] = False


def build_app(cfg: Any, log: Any) -> RobotApp:
    app = RobotApp(cfg, log)
    app.build()
    return app


def print_check(app: RobotApp) -> None:
    print("\n=== فحص القطع ===")
    for component in app.components:
        info = component.status()
        mark = "OK  " if info["available"] else "--  "
        print(f"{mark}{info['name']:<14} {info['reason']}")
    print()
    if app.db is not None and app.db.available:
        print("الأماكن على المسار:")
        for place in app.db.places():
            print(f"  - {place['name_ar']}  ({place.get('lat')}, {place.get('lon')})")
    print()
    ready = [c.name for c in app.components if c.available]
    down = [c.name for c in app.components if not c.available]
    print(f"جاهز: {', '.join(ready) or 'لا شيء'}")
    print(f"مش متاح: {', '.join(down) or 'لا شيء'}")
    print("ملاحظة: الروبوت بيشتغل بأي جزء متاح. اللي مش متاح بيتخطى بهدوء.\n")


def main(argv=None) -> int:
    args = parse_args(argv)
    cfg = config_module.load(args.config)
    apply_overrides(cfg, args)
    log = setup_logs(cfg.resolve("robot.log_dir", "logs"), args.log_level)

    log.info("بدء تشغيل تراث%s", " (وضع تجربة)" if args.sim else "")
    app = build_app(cfg, log)

    if args.check:
        print_check(app)
        app.shutdown()
        return 0

    app.start()
    if args.tour or bool(cfg.get("robot.autostart_tour", False)):
        app.tour("start")

    photo = app.photo
    if photo is not None and photo.available:
        log.info("شاشة الباي: افتح http://localhost:%s/ في كروميوم", photo.port)
    else:
        log.info("شاشة الباي مش شغالة: %s", None if photo is None else photo.reason)

    stopping = {"flag": False}

    def _stop(signum=None, frame=None):  # noqa: ANN001
        stopping["flag"] = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    try:
        while not stopping["flag"]:
            time.sleep(0.5)
    finally:
        log.info("بنقفل...")
        app.shutdown()
        log.info("تم الإغلاق")
    return 0


if __name__ == "__main__":
    sys.exit(main())
