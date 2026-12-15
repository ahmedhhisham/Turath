"""التعرّف على المكان من الكاميرا: موديل TFLite بتاع الفريق (model.tflite).

الموديل متدرّب على 3 أماكن. بيدعم شكلين:
  - تصنيف: مخرج واحد (1, N) فيه احتمالات الأماكن
  - كشف: 4 مخارج (boxes, classes, scores, count) زي موديلات SSD

لو الموديل أو مكتبة التشغيل مش موجودين، recognize() بترجع (None, 0.0)
والتطبيق بيكمّل: بيحكي عن المكان من الـGPS أو من زرار الشاشة.
"""
from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple

from ..hardware.base import Component, try_import


class LandmarkRecognizer(Component):
    name = "landmark"

    def __init__(self, cfg: Any, log: Any, camera: Any = None):
        super().__init__(cfg, log)
        self.camera = camera
        self.model_path = cfg.resolve("landmark.model", "models/model.tflite")
        self.labels_path = cfg.resolve("landmark.labels", "models/labels.txt")
        self.input_size = int(cfg.get("landmark.input_size", 224))
        self.threshold = float(cfg.get("landmark.threshold", 0.55))
        self.labels = []
        self._interpreter = None
        self._input_index = 0
        self._outputs = []

    def start(self) -> bool:
        if not bool(self.cfg.get("landmark.enabled", True)):
            return self._fail("التعرّف على المكان مقفول في الإعدادات", "info")
        if self.camera is None or not getattr(self.camera, "available", False):
            return self._fail("مفيش كاميرا، فالتعرّف على المكان مش هيشتغل")
        if not os.path.exists(self.model_path):
            return self._fail(f"ملف الموديل مش موجود: {self.model_path}")

        self.labels = self._load_labels()
        interpreter_cls = self._interpreter_class()
        if interpreter_cls is None:
            return self._fail(
                "مكتبة تشغيل TFLite مش متسطبة "
                "(pip install --break-system-packages ai-edge-litert)"
            )
        try:
            self._interpreter = interpreter_cls(model_path=self.model_path)
            self._interpreter.allocate_tensors()
            self._input_index = self._interpreter.get_input_details()[0]["index"]
            self._outputs = self._interpreter.get_output_details()
        except Exception as exc:  # noqa: BLE001
            self._interpreter = None
            return self._fail(f"مش قادر أحمّل الموديل: {exc}")

        return self._ok(f"{len(self.labels)} أماكن، {len(self._outputs)} مخرج")

    @staticmethod
    def _interpreter_class():
        for module_name in ("ai_edge_litert.interpreter", "tflite_runtime.interpreter", "tensorflow.lite.python.interpreter"):
            module = try_import(module_name)
            if module is not None and hasattr(module, "Interpreter"):
                return module.Interpreter
        return None

    def _load_labels(self):
        labels = []
        if os.path.exists(self.labels_path):
            try:
                with open(self.labels_path, "r", encoding="utf-8") as handle:
                    for line in handle:
                        line = line.strip()
                        if line:
                            labels.append(line.split(",")[0].strip())
            except Exception as exc:  # noqa: BLE001
                self.log.warning("مش قادر أقرا labels: %s", exc)
        return labels

    def stop(self) -> None:
        self._interpreter = None
        self.available = False

    # ------------------------------------------------------------- recognize
    def recognize(self, frame=None) -> Tuple[Optional[str], float]:
        """بيرجع (اسم المكان، نسبة الثقة). لو مش واثق بيرجع (None, 0.0)."""
        if not self.available or self._interpreter is None:
            return None, 0.0
        if frame is None:
            frame = self.camera.capture_array() if self.camera else None
        if frame is None:
            return None, 0.0

        try:
            import numpy as np  # type: ignore

            image = self._preprocess(frame, np)
            if image is None:
                return None, 0.0
            self._interpreter.set_tensor(self._input_index, image)
            self._interpreter.invoke()
            outputs = [
                self._interpreter.get_tensor(detail["index"]) for detail in self._outputs
            ]
            return self._postprocess(outputs, np)
        except Exception as exc:  # noqa: BLE001 - أي فشل = "مش متأكد"
            self.log.debug("فشل التعرّف: %s", exc)
            return None, 0.0

    def _preprocess(self, frame, np):
        try:
            from PIL import Image  # type: ignore

            image = Image.fromarray(frame).convert("RGB").resize((self.input_size, self.input_size))
            array = np.asarray(image, dtype=np.float32)
            detail = self._interpreter.get_input_details()[0]
            if detail.get("dtype") == np.uint8:
                array = array.astype(np.uint8)
            else:
                array = array / 255.0
            return np.expand_dims(array, axis=0)
        except Exception as exc:  # noqa: BLE001
            self.log.debug("فشل تجهيز الصورة: %s", exc)
            return None

    def _postprocess(self, outputs, np) -> Tuple[Optional[str], float]:
        # تصنيف: مخرج واحد
        if len(outputs) == 1:
            scores = np.asarray(outputs[0]).reshape(-1).astype(float)
            if scores.size == 0:
                return None, 0.0
            if scores.max() > 1.0 or scores.min() < 0.0:  # logits
                exp = np.exp(scores - scores.max())
                scores = exp / exp.sum()
            index = int(scores.argmax())
            score = float(scores[index])
            if score < self.threshold:
                return None, score
            return self._label(index), score

        # كشف SSD: boxes, classes, scores, count
        try:
            scores = np.asarray(outputs[2]).reshape(-1).astype(float)
            classes = np.asarray(outputs[1]).reshape(-1).astype(int)
            if scores.size == 0:
                return None, 0.0
            index = int(scores.argmax())
            score = float(scores[index])
            if score < self.threshold:
                return None, score
            return self._label(int(classes[index])), score
        except Exception:  # noqa: BLE001
            return None, 0.0

    def _label(self, index: int) -> Optional[str]:
        if 0 <= index < len(self.labels):
            return self.labels[index]
        return f"label_{index}"

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info["labels"] = self.labels
        return info
