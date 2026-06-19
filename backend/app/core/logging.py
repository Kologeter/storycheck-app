"""Application logging setup (moved from logger_config.py in Phase 1, Slice 2).

Reads its configuration from app.core.config.settings() instead of os.getenv, but reproduces
the exact handler/formatter behaviour of the legacy logger_config: a non-propagating
``app_logger`` with a colourised console handler, an optional root console handler in
production, and an optional gzip-rotating file handler. Strict leaf (imports only stdlib +
3rd-party + app.core.config).
"""

from __future__ import annotations

import gzip
import logging
import os
import shutil
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler

import pytz
from colorama import Fore, Style

from app.core.config import settings

moscow_tz = pytz.timezone("Europe/Moscow")


class MoscowTimeFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created, moscow_tz)
        return dt.strftime(datefmt or "%Y-%m-%d %H:%M:%S")


class ColorFormatter(logging.Formatter):
    LEVEL_COLORS = {
        "DEBUG": Fore.BLUE,
        "INFO": Fore.GREEN,
        "WARNING": Fore.YELLOW,
        "ERROR": Fore.RED,
        "CRITICAL": Fore.RED + Style.BRIGHT,
    }
    RESET = Style.RESET_ALL

    def format(self, record):
        log_color = self.LEVEL_COLORS.get(record.levelname, "")
        record.msg = f"{log_color}{record.msg}{self.RESET}"
        return super().format(record)


def setup_logging() -> logging.Logger:
    """Configure and return the shared ``app_logger`` (idempotent: clears handlers first)."""
    cfg = settings()
    log_level = cfg.log_level.upper()

    # Корневой логгер
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(log_level)

    # Наш логгер как дочерний, без propagation (избегаем дублирования)
    logger = logging.getLogger("app_logger")
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(log_level)

    formatter = MoscowTimeFormatter("[%(asctime)s] %(levelname)s %(message)s")
    color_formatter = ColorFormatter("[%(asctime)s] %(levelname)s %(message)s")

    app_console_handler = logging.StreamHandler()
    app_console_handler.setFormatter(color_formatter)
    app_console_handler.setLevel(log_level)
    logger.addHandler(app_console_handler)

    if cfg.environment == "production":
        root_console_handler = logging.StreamHandler()
        root_console_handler.setFormatter(color_formatter)
        root_console_handler.setLevel(logging.INFO)
        root_logger.addHandler(root_console_handler)

    if cfg.log_to_file:
        file_handler = TimedRotatingFileHandler(
            cfg.log_file_path,
            when=cfg.log_rotate_when,
            interval=cfg.log_rotate_interval,
            backupCount=cfg.log_backup_count,
            encoding="utf-8",
            utc=False,
        )

        if cfg.log_compress:

            def namer(default_name: str) -> str:
                return f"{default_name}.gz"

            def rotator(source: str, destination: str) -> None:
                with open(source, "rb") as sf, gzip.open(destination, "wb") as df:
                    shutil.copyfileobj(sf, df)
                try:
                    os.remove(source)
                except OSError:
                    pass

            file_handler.namer = namer
            file_handler.rotator = rotator

        file_handler.setFormatter(formatter)
        file_handler.setLevel(getattr(logging, cfg.log_file_level_effective.upper(), logging.INFO))
        logger.addHandler(file_handler)

    return logger


def get_logger(name: str = "app_logger") -> logging.Logger:
    """Return a named logger (defaults to the configured ``app_logger``)."""
    return logging.getLogger(name)


# Single shared instance, configured at import (mirrors the legacy module contract).
logger = setup_logging()
