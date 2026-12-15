"""كاميرا الباي (ov5647).

backend:
  picamera2 : الكاميرا الرسمية على الباي (المسار الأساسي)
  cv2       : كاميرا اللابتوب/ويبكام للتجربة على ويندوز
  none      : مفيش كاميرا - التعرّف على المكان والصور بيتقفلوا بهدوء

الكاميرا واحدة وبيشاركها أكتر من حاجة (التعرّف، عدّ الناس، الصورة التذكارية)،
فكل استخدام بيمسك قفل عشان مايتخانقوش.
"""
from __future__ import annotations

import io
import threading
import time
from typing import Any, Dict, Optional

from ..hardware.base import Component, try_import


class Camera(Component):
    name = "camera"

    def __init__(self, cfg: Any, log: Any):
        super().__init__(cfg, log)
        self.width = int(cfg.get("camera.width", 1280))
        self.height = int(cfg.get("camera.height", 720))
        self.warmup_s = float(cfg.get("camera.warmup_s", 2))
        self._picam = None
        self._cap = None
        self._lock = threading.Lock()
        self._mode = "none"

    def start(self) -> bool:
        wanted = str(self.cfg.get("camera.backend", "auto")).lower()

        if wanted in ("auto", "picamera2"):
            if self._start_picamera2():
                self._mode = "picamera2"
                return self._ok(f"picamera2 {self.width}x{self.height}")

        if wanted in ("auto", "cv2"):
            if self._start_cv2():
                self._mode = "cv2"
                return self._ok(f"cv2 {self.width}x{self.height}")

        return self._fail("مفيش كاميرا - التعرّف على المكان والصور التذكارية مش هيشتغلوا", "warning")

    def _start_picamera2(self) -> bool:
        try:
            from picamera2 import Picamera2  # type: ignore
        except Exception:  # noqa: BLE001
            return False
        try:
            self._picam = Picamera2()
            config = self._picam.create_still_configuration(
                main={"size": (self.width, self.height), "format": "RGB888"}
            )
            self._picam.configure(config)
            self._picam.start()
            time.sleep(self.warmup_s)
            return True
        except Exception as exc:  # noqa: BLE001
            self.log.warning("picamera2 فشل: %s", exc)
            self._picam = None
            return False

    def _start_cv2(self) -> bool:
        cv2 = try_import("cv2")
        if cv2 is None:
            return False
        try:
            cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                return False
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            self._cap = cap
            time.sleep(0.5)
            return True
        except Exception as exc:  # noqa: BLE001
            self.log.warning("cv2 فشل: %s", exc)
            return False

    def stop(self) -> None:
        try:
            if self._picam is not None:
                self._picam.stop()
                self._picam.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._cap is not None:
                self._cap.release()
        except Exception:  # noqa: BLE001
            pass
        self._picam = self._cap = None
        self.available = False

    # ---------------------------------------------------------------- capture
    def capture_array(self):
        """صورة كـ numpy array (RGB) أو None."""
        if self._mode == "picamera2":
            with self._lock:
                try:
                    return self._picam.capture_array()
                except Exception as exc:  # noqa: BLE001
                    self.log.debug("فشل تصوير: %s", exc)
                    return None
        if self._mode == "cv2":
            with self._lock:
                try:
                    ok, frame = self._cap.read()
                    if not ok:
                        return None
                    import cv2  # type: ignore

                    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                except Exception as exc:  # noqa: BLE001
                    self.log.debug("فشل تصوير: %s", exc)
                    return None
        return None

    def capture_jpeg(self) -> Optional[bytes]:
        """صورة JPEG كبايتس (للمعرض/الصورة التذكارية)."""
        if self._mode == "picamera2":
            with self._lock:
                try:
                    buffer = io.BytesIO()
                    self._picam.capture_file(buffer, format="jpeg")
                    return buffer.getvalue()
                except Exception as exc:  # noqa: BLE001
                    self.log.debug("فشل تصوير JPEG: %s", exc)
        frame = self.capture_array()
        if frame is None:
            return None
        try:
            from PIL import Image  # type: ignore

            buffer = io.BytesIO()
            Image.fromarray(frame).save(buffer, format="JPEG", quality=90)
            return buffer.getvalue()
        except Exception as exc:  # noqa: BLE001
            self.log.debug("فشل تحويل الصورة لـJPEG: %s", exc)
            return None

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info["mode"] = self._mode
        return info
