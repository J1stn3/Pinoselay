"""Rotating file logs. Passwords and session tokens must not be written here."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from corebreak.utilities.paths import user_data_root

_CONFIGURED = False


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    global _CONFIGURED
    logger = logging.getLogger("corebreak")
    if _CONFIGURED:
        return logger
    logger.setLevel(level)
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    log_path = user_data_root() / "logs" / "pinoselay.log"
    file_handler = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(formatter)
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(stream)
    _CONFIGURED = True
    logger.info("Logging started at %s", log_path)
    return logger


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name)
