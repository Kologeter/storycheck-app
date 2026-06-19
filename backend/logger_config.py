import gzip
import logging
import os
import shutil
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler

import pytz
from colorama import Fore, Style

ENVIRONMENT = os.getenv("ENVIRONMENT", "production")  # 'development' или 'production'
LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG").upper()
LOG_TO_FILE = os.getenv("LOG_TO_FILE", "true").lower() == "true"
LOG_FILE_PATH = os.getenv("LOG_FILE_PATH", "logs.txt")
LOG_FILE_LEVEL = os.getenv("LOG_FILE_LEVEL", LOG_LEVEL).upper()
LOG_ROTATE_WHEN = os.getenv("LOG_ROTATE_WHEN", "midnight")  # 'S','M','H','D','midnight','W0'-'W6'
LOG_ROTATE_INTERVAL = int(os.getenv("LOG_ROTATE_INTERVAL", "1"))
LOG_BACKUP_COUNT = int(os.getenv("LOG_BACKUP_COUNT", "7"))
LOG_COMPRESS = os.getenv("LOG_COMPRESS", "true").lower() == "true"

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


def setup_logger():
    # Настраиваем корневой логгер
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(LOG_LEVEL)

    # Создаем наш логгер как дочерний
    logger = logging.getLogger("app_logger")
    logger.handlers.clear()
    # Отключаем propagation, чтобы избежать дублирования
    logger.propagate = False
    logger.setLevel(LOG_LEVEL)

    formatter = MoscowTimeFormatter("[%(asctime)s] %(levelname)s %(message)s")
    color_formatter = ColorFormatter("[%(asctime)s] %(levelname)s %(message)s")

    # Настройка консольного обработчика для app_logger
    # Он всегда будет использовать LOG_LEVEL
    app_console_handler = logging.StreamHandler()
    app_console_handler.setFormatter(color_formatter)
    app_console_handler.setLevel(LOG_LEVEL)  # Устанавливаем уровень из переменной окружения
    logger.addHandler(app_console_handler)

    # Если ENVIRONMENT == "production", можно дополнительно настроить корневой логгер,
    # но app_logger уже будет выводить DEBUG в консоль, если LOG_LEVEL=DEBUG
    if ENVIRONMENT == "production":
        # Добавляем обработчик и для корневого логгера (если нужно)
        # Этот обработчик для root_logger может иметь свой уровень, например INFO
        root_console_handler = logging.StreamHandler()
        root_console_handler.setFormatter(color_formatter)
        root_console_handler.setLevel(logging.INFO)  # Пример: корневой логгер в консоль пишет INFO
        root_logger.addHandler(root_console_handler)

    if LOG_TO_FILE:
        # Timed rotation with optional gzip compression
        file_handler = TimedRotatingFileHandler(
            LOG_FILE_PATH,
            when=LOG_ROTATE_WHEN,
            interval=LOG_ROTATE_INTERVAL,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
            utc=False,
        )

        if LOG_COMPRESS:
            # Customize rotator to gzip old logs
            def namer(default_name: str) -> str:
                return f"{default_name}.gz"

            def rotator(source: str, destination: str) -> None:
                with open(source, "rb") as sf, gzip.open(destination, "wb") as df:
                    shutil.copyfileobj(sf, df)
                try:
                    os.remove(source)
                except Exception:
                    pass

            file_handler.namer = namer
            file_handler.rotator = rotator

        file_handler.setFormatter(formatter)
        file_handler.setLevel(getattr(logging, LOG_FILE_LEVEL, logging.INFO))
        logger.addHandler(file_handler)

    # Закомментируем или удалим эту часть, чтобы настройки Celery из tasks.py
    # и командной строки (--loglevel=DEBUG) имели приоритет
    # celery_logger = logging.getLogger('celery')
    # celery_logger.setLevel(logging.INFO)

    return logger


# Создаем единственный экземпляр логгера
logger = setup_logger()
