"""الأساس المشترك لكل قطعة هاردوير.

كل مكوّن لازم يشتغل حتى لو القطعة مش موجودة: بدل ما يرمي استثناء،
بيتعلّم إنه مش متاح (available=False) ويسجّل السبب، والتطبيق بيكمّل.
"""
from __future__ import annotations

import importlib
import logging
from typing import Any, Dict, Optional


class Component:
    name = "component"

    def __init__(self, cfg: Any = None, log: Any = None):
        self.cfg = cfg
        self.log = log.getChild(self.name) if log is not None else _null_logger(self.name)
        self.available = False
        self.reason = "لم يتم التشغيل"

    # --- لازم كل مكوّن يعرّفهم ---
    def start(self) -> bool:
        raise NotImplementedError

    def stop(self) -> None:
        self.available = False

    # --- مساعدات ---
    def _ok(self, reason: str = "جاهز") -> bool:
        self.available = True
        self.reason = reason
        self.log.info("جاهز: %s", reason)
        return True

    def _fail(self, reason: str, level: str = "warning") -> bool:
        self.available = False
        self.reason = reason
        getattr(self.log, level)("مش متاح: %s", reason)
        return False

    def status(self) -> Dict[str, Any]:
        return {"name": self.name, "available": self.available, "reason": self.reason}


def try_import(module: str) -> Optional[Any]:
    """استيراد آمن: بيرجع الموديول أو None."""
    try:
        return importlib.import_module(module)
    except Exception:  # noqa: BLE001 - أي فشل استيراد معناه القطعة مش متاحة
        return None


def _null_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(f"turath.{name}")
    if not logging.getLogger("turath").handlers:
        logger.addHandler(logging.NullHandler())
    return logger


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
