"""عدّ الناس (الزحام) بموديل YOLOv8n.

الطريقة زي ما اتفقنا: كل ما الروبوت يبقى هيمشي، بياخد 5 فريمات ويحسب
الوسيط (median) لعدد الأشخاص. لو العدد فوق threshold_people يبقى الطريق زحم.

الموديل على الباي بصيغة NCNN (مجلد yolov8n_ncnn_model).
لو ultralytics مش متسطبة أو الموديل مش موجود، is_crowded() بترجع (False, 0)
يعني "الطريق فاضي" - والروبوت بيكمّل، ومش بيقع.
"""
from __future__ import annotations

import os
import statistics
import time
from typing import Any, Dict, Optional, Tuple

from ..hardware.base import Component, try_import


class CrowdCounter(Component):
    name = "crowd"

    def __init__(self, cfg: Any, log: Any, camera: Any = None):
        super().__init__(cfg, log)
        self.camera = camera
        self.model_path = cfg.resolve("crowd.model", "models/yolov8n_ncnn_model")
        self.imgsz = int(cfg.get("crowd.imgsz", 416))
        self.frames = int(cfg.get("crowd.frames", 5))
        self.threshold = int(cfg.get("crowd.threshold_people", 5))
        self.interval = float(cfg.get("crowd.check_interval_s", 10))
        self._model = None
        self.last_count = 0
        self.last_check = 0.0

    def start(self) -> bool:
        if not bool(self.cfg.get("crowd.enabled", True)):
            return self._fail("عدّ الناس مقفول في الإعدادات", "info")
        if self.camera is None or not getattr(self.camera, "available", False):
            return self._fail("مفيش كاميرا، فعدّ الناس مش هيشتغل")
        if not os.path.exists(self.model_path):
            return self._fail(f"موديل YOLO مش موجود: {self.model_path}")
        ultralytics = try_import("ultralytics")
        if ultralytics is None:
            return self._fail("ultralytics مش متسطبة (pip install ultralytics)")
        try:
            self._model = ultralytics.YOLO(self.model_path)
        except Exception as exc:  # noqa: BLE001
            self._model = None
            return self._fail(f"مش قادر أحمّل الموديل: {exc}")
        return self._ok(f"{os.path.basename(self.model_path)} @ {self.imgsz}")

    def stop(self) -> None:
        self._model = None
        self.available = False

    # ----------------------------------------------------------------- count
    def count_frame(self, frame) -> int:
        if self._model is None or frame is None:
            return 0
        try:
            results = self._model.predict(frame, imgsz=self.imgsz, verbose=False, conf=0.35)
        except Exception as exc:  # noqa: BLE001
            self.log.debug("فشل العد: %s", exc)
            return 0
        total = 0
        for result in results:
            try:
                classes = result.boxes.cls.tolist()
                total += sum(1 for klass in classes if int(klass) == 0)  # 0 = person
            except Exception:  # noqa: BLE001
                continue
        return total

    def is_crowded(self, force: bool = False) -> Tuple[bool, int]:
        """(زحم؟، عدد الناس). بيرجع آخر نتيجة لو لسه ماعَدّاش وقت الفحص."""
        if not self.available:
            return False, 0
        now = time.time()
        if not force and (now - self.last_check) < self.interval:
            return self.last_count >= self.threshold, self.last_count

        counts = []
        for _ in range(max(1, self.frames)):
            frame = self.camera.capture_array() if self.camera else None
            if frame is None:
                continue
            counts.append(self.count_frame(frame))
            time.sleep(0.05)

        self.last_check = now
        if not counts:
            return False, self.last_count
        self.last_count = int(statistics.median(counts))
        crowded = self.last_count >= self.threshold
        self.log.info("عدّ الناس: %s (الحد %s) -> %s", self.last_count, self.threshold, "زحم" if crowded else "فاضي")
        return crowded, self.last_count

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info.update({"people": self.last_count, "threshold": self.threshold})
        return info
