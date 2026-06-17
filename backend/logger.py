import os
from datetime import datetime

import pytz

from colorama import Fore, Style
import logging


ENVIRONMENT = 'production'  # 'development' или 'production'
LOG_LEVEL = 'DEBUG'

moscow_tz = pytz.timezone('Europe/Moscow')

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

def setup_logger():
    logger = logging.getLogger("app_logger")
    logger.setLevel(LOG_LEVEL)
    logger.handlers.clear()

    formatter = MoscowTimeFormatter("[%(asctime)s] %(levelname)s %(message)s")
    color_formatter = ColorFormatter("[%(asctime)s] %(levelname)s %(message)s")

    # Настройка для разработки
    if ENVIRONMENT == "development":
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(color_formatter)
        logger.addHandler(console_handler)

    # Настройка для продакшна
    elif ENVIRONMENT == "production":
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(color_formatter)
        stream_handler.setLevel(logging.INFO)
        logger.addHandler(stream_handler)

    file_handler = logging.FileHandler("logs.txt", mode="a", encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.DEBUG)
    logger.addHandler(file_handler)

    return logger

logger = setup_logger()