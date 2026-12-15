"""حسابات المسافات والاتجاهات على الكرة الأرضية (من غير مكتبات زيادة)."""
from __future__ import annotations

import math
from typing import Tuple

EARTH_RADIUS_M = 6371000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """المسافة بالمتر بين نقطتين."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """اتجاه السير من نقطة لنقطة: 0 = شمال، 90 = شرق."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    x = math.sin(dlambda) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def angle_diff(target: float, current: float) -> float:
    """الفرق بين اتجاهين في المدى -180..180 (سالب = لف شمال/يسار)."""
    return (target - current + 180.0) % 360.0 - 180.0


def offset_point(lat: float, lon: float, north_m: float, east_m: float) -> Tuple[float, float]:
    """نقطة جديدة بعيدة عن الأصل بعدد أمتار شمال/شرق (للمعايرة والتجارب)."""
    dlat = north_m / 111320.0
    dlon = east_m / (111320.0 * math.cos(math.radians(lat)))
    return lat + dlat, lon + dlon
