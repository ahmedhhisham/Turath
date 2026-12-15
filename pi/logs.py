"""لوج بسيط: على الشاشة وفي ملف logs/turath.log."""
from __future__ import annotations

import logging
import os
import sys


def setup(log_dir: str = "logs", level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("turath")
    if logger.handlers:
        return logger

    logger.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    logger.addHandler(console)

    try:
        os.makedirs(log_dir, exist_ok=True)
        file_handler = logging.FileHandler(os.path.join(log_dir, "turath.log"), encoding="utf-8")
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
    except Exception as exc:  # noqa: BLE001
        logger.warning("مش قادر أكتب ملف اللوج: %s", exc)

    return logger
