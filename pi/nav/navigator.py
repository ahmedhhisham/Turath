"""الملّاح: بيمشي الروبوت من مكانه للمكان اللي بعده على المسار.

قرارات اللوب كلها هنا:
  1. مفيش GPS أو مفيش فيكس        -> manual (الشاشة/الزرار هو اللي بيحرّك)
  2. المسافة أقل من radius_m      -> arrived
  3. فيه حاجة قدامه قريبة         -> blocked (بيوقف ويستنى)
  4. الطريق زحم (كل 10 ثواني)     -> crowd (بيوقف ويستنى)
  5. غير كده                      -> moving (لف في مكانه أو يمشي للأمام مع تصحيح)
"""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

from ..hardware.base import Component
from .geo import angle_diff, bearing_deg, haversine_m


class Navigator(Component):
    name = "nav"

    def __init__(self, cfg: Any, log: Any, gps: Any = None, imu: Any = None,
                 motors: Any = None, ultrasonic: Any = None, crowd: Any = None):
        super().__init__(cfg, log)
        self.gps = gps
        self.imu = imu
        self.motors = motors
        self.ultrasonic = ultrasonic
        self.crowd = crowd
        self.radius = float(cfg.get("nav.waypoint_radius_m", 2.0))
        self.speed = float(cfg.get("nav.speed", 0.45))
        self.turn_speed = float(cfg.get("nav.turn_speed", 0.4))
        self.use_compass = bool(cfg.get("nav.use_compass", True))
        self.gps_required = bool(cfg.get("nav.gps_required", False))
        self.obstacle_cm = float(cfg.get("safety.obstacle_stop_cm", 25))
        self.target: Optional[Dict[str, Any]] = None
        self.last_heading: Optional[float] = None

    def start(self) -> bool:
        return self._ok(
            f"radius={self.radius}m speed={self.speed} "
            f"gps={'جاهز' if self._gps_ok() else 'مش متاح'} "
            f"compass={'جاهز' if self._heading() is not None else 'مش متاح'}"
        )

    def stop(self) -> None:
        if self.motors is not None:
            self.motors.stop_now()
        self.available = False

    # ------------------------------------------------------------- helpers
    def _gps_ok(self) -> bool:
        return self.gps is not None and getattr(self.gps, "available", False) and self.gps.has_fix()

    def _heading(self) -> Optional[float]:
        if not self.use_compass or self.imu is None or not getattr(self.imu, "available", False):
            return None
        return self.imu.heading()

    # ---------------------------------------------------------------- target
    def set_target(self, place: Optional[Dict[str, Any]]) -> None:
        self.target = place
        if place:
            self.log.info("الهدف: %s (%.6f, %.6f)", place.get("name_ar"), place.get("lat") or 0, place.get("lon") or 0)

    def clear_target(self) -> None:
        self.target = None
        if self.motors is not None:
            self.motors.stop_now()

    # ------------------------------------------------------------------ step
    def step(self) -> Dict[str, Any]:
        """خطوة نافيجيشن واحدة. بيرجع dict فيه action + تفاصيل."""
        if self.target is None:
            return {"action": "idle", "reason": "مفيش هدف محدد"}

        place = self.target
        lat, lon = place.get("lat"), place.get("lon")
        if lat is None or lon is None:
            return {"action": "manual", "reason": "المكان ملوش إحداثيات في الداتابيز"}

        if not self._gps_ok():
            if self.motors is not None:
                self.motors.stop_now()
            return {"action": "manual", "reason": "مفيش فيكس GPS"}

        position = self.gps.position()
        if position is None:
            return {"action": "manual", "reason": "الفيكس قديم"}

        current_lat, current_lon = position
        distance = haversine_m(current_lat, current_lon, float(lat), float(lon))
        if distance <= self.radius:
            if self.motors is not None:
                self.motors.stop_now()
            return {"action": "arrived", "distance_m": round(distance, 1), "place": place}

        # عقبة قدامه؟
        if self.ultrasonic is not None and getattr(self.ultrasonic, "available", False):
            front = self.ultrasonic.front_cm()
            if front is not None and front < self.obstacle_cm:
                self.motors.stop_now()
                return {"action": "blocked", "front_cm": front, "distance_m": round(distance, 1)}

        # زحام؟
        if self.crowd is not None and getattr(self.crowd, "available", False):
            crowded, people = self.crowd.is_crowded()
            if crowded:
                self.motors.stop_now()
                return {"action": "crowd", "people": people, "distance_m": round(distance, 1)}

        target_bearing = bearing_deg(current_lat, current_lon, float(lat), float(lon))
        heading = self._heading()

        if heading is None:
            # مفيش بوصلة: نمشي للأمام بالسرعة العادية ونعدّل بالتجربة (blind forward)
            self.motors.forward(self.speed)
            return {
                "action": "moving",
                "distance_m": round(distance, 1),
                "bearing": round(target_bearing),
                "heading": None,
                "note": "مفيش بوصلة - مشي للأمام بس",
            }

        error = angle_diff(target_bearing, heading)
        self.last_heading = heading
        if abs(error) > 25:
            if error > 0:
                self.motors.turn_right(self.turn_speed)
            else:
                self.motors.turn_left(self.turn_speed)
            action = "turning"
        else:
            # تصحيح بسيط: الناحية اللي محتاجة سرعة أقل
            # error سالب = الهدف على الشمال، فعجلة اليمين تبقى أسرع
            correction = max(-0.3, min(0.3, error / 90.0))
            self.motors.drive(self.speed + correction, self.speed - correction)
            action = "moving"

        return {
            "action": action,
            "distance_m": round(distance, 1),
            "bearing": round(target_bearing),
            "heading": heading,
            "error": round(error),
        }

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info["target"] = None if not self.target else {
            "slug": self.target.get("slug"),
            "name": self.target.get("name_ar"),
        }
        info["heading"] = self.last_heading
        return info
