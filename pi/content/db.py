"""قاعدة بيانات المحتوى (SQLite): الأماكن + الردود الجاهزة.

بتتعمل لوحدها أول تشغيل وبتتزرع بالنصوص من seed.py. أي تعديل بعد كده
بيفضل في الملف data/turath.db ومش بيتمسح.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

from ..hardware.base import Component
from .seed import PLACES, REPLIES

SCHEMA = """
CREATE TABLE IF NOT EXISTS places (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    label TEXT,
    name_ar TEXT,
    name_en TEXT,
    short_ar TEXT,
    short_en TEXT,
    more_ar TEXT,
    more_en TEXT,
    lat REAL,
    lon REAL,
    radius_m REAL DEFAULT 2.0,
    sort_order INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS replies (
    key TEXT NOT NULL,
    lang TEXT NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (key, lang)
);
CREATE TABLE IF NOT EXISTS visits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT,
    ts TEXT
);
CREATE TABLE IF NOT EXISTS photos (
    id TEXT PRIMARY KEY,
    path TEXT,
    created_at TEXT
);
"""


class ContentDB(Component):
    name = "content_db"

    def __init__(self, cfg: Any, log: Any):
        super().__init__(cfg, log)
        self.path = cfg.resolve("db.path", "data/turath.db")
        self._lock = threading.RLock()
        self._conn: Optional[sqlite3.Connection] = None

    def start(self) -> bool:
        try:
            folder = os.path.dirname(os.path.abspath(self.path))
            os.makedirs(folder, exist_ok=True)
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            with self._lock:
                self._conn.executescript(SCHEMA)
                self._seed()
                self._conn.commit()
            count = len(self.places())
            return self._ok(f"{self.path} ({count} أماكن)")
        except Exception as exc:  # noqa: BLE001
            self._conn = None
            return self._fail(f"مش قادر أفتح قاعدة البيانات: {exc}")

    def stop(self) -> None:
        with self._lock:
            try:
                if self._conn:
                    self._conn.close()
            except Exception:  # noqa: BLE001
                pass
        self._conn = None
        self.available = False

    # ------------------------------------------------------------------ seed
    def _seed(self) -> None:
        assert self._conn is not None
        for order, place in enumerate(PLACES, start=1):
            self._conn.execute(
                """INSERT INTO places (slug, label, name_ar, name_en, short_ar, short_en,
                                       more_ar, more_en, lat, lon, sort_order)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(slug) DO NOTHING""",
                (
                    place["slug"], place.get("label"), place["name_ar"], place["name_en"],
                    place["short_ar"], place["short_en"], place["more_ar"], place["more_en"],
                    place.get("lat"), place.get("lon"), place.get("sort_order", order),
                ),
            )
        for key, translations in REPLIES.items():
            for lang, text in translations.items():
                self._conn.execute(
                    "INSERT INTO replies (key, lang, text) VALUES (?,?,?) "
                    "ON CONFLICT(key, lang) DO NOTHING",
                    (key, lang, text),
                )

    # ---------------------------------------------------------------- places
    def places(self) -> List[Dict[str, Any]]:
        return self._rows("SELECT * FROM places ORDER BY sort_order, id")

    def place(self, slug: str) -> Optional[Dict[str, Any]]:
        rows = self._rows("SELECT * FROM places WHERE slug = ?", (slug,))
        return rows[0] if rows else None

    def place_by_label(self, label: str) -> Optional[Dict[str, Any]]:
        rows = self._rows(
            "SELECT * FROM places WHERE label = ? OR slug = ? OR name_ar = ? LIMIT 1",
            (label, label, label),
        )
        return rows[0] if rows else None

    def next_place(self, slug: Optional[str]) -> Optional[Dict[str, Any]]:
        """المكان اللي بعد الحالي في المسار (وبيلف للأول في الآخر)."""
        places = self.places()
        if not places:
            return None
        if not slug:
            return places[0]
        for index, place in enumerate(places):
            if place["slug"] == slug:
                return places[(index + 1) % len(places)]
        return places[0]

    def set_position(self, slug: str, lat: float, lon: float) -> bool:
        return self._write("UPDATE places SET lat = ?, lon = ? WHERE slug = ?", (lat, lon, slug))

    def add_visit(self, slug: str) -> None:
        self._write("INSERT INTO visits (slug, ts) VALUES (?, ?)", (slug, time.strftime("%Y-%m-%dT%H:%M:%S")))

    # --------------------------------------------------------------- replies
    def reply(self, key: str, lang: str = "ar") -> str:
        rows = self._rows("SELECT text FROM replies WHERE key = ? AND lang = ?", (key, lang))
        if rows:
            return rows[0]["text"]
        other = "en" if lang == "ar" else "ar"
        rows = self._rows("SELECT text FROM replies WHERE key = ? AND lang = ?", (key, other))
        if rows:
            return rows[0]["text"]
        return REPLIES.get(key, {}).get("ar", "")

    def place_text(self, place: Dict[str, Any], field: str = "short", lang: str = "ar") -> str:
        return (place.get(f"{field}_{lang}") or place.get(f"{field}_ar") or "").strip()

    # ----------------------------------------------------------------- utils
    def save_photo(self, photo_id: str, path: str) -> None:
        self._write(
            "INSERT OR REPLACE INTO photos (id, path, created_at) VALUES (?,?,?)",
            (photo_id, path, time.strftime("%Y-%m-%dT%H:%M:%S")),
        )

    def _rows(self, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
        if self._conn is None:
            return []
        with self._lock:
            try:
                cursor = self._conn.execute(sql, params)
                return [dict(row) for row in cursor.fetchall()]
            except Exception as exc:  # noqa: BLE001
                self.log.warning("استعلام فشل: %s", exc)
                return []

    def _write(self, sql: str, params: tuple = ()) -> bool:
        if self._conn is None:
            return False
        with self._lock:
            try:
                self._conn.execute(sql, params)
                self._conn.commit()
                return True
            except Exception as exc:  # noqa: BLE001
                self.log.warning("كتابة فشلت: %s", exc)
                return False
