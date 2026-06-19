import asyncio
import base64
import hashlib
import http.cookiejar
import json
import os
import random
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import redis.asyncio as aioredis
from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters.state import State, StatesGroup
from aiogram.types import FSInputFile
from aiogram.utils.media_group import MediaGroupBuilder
from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    MetaData,
    String,
    func,
    select,
    text,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import declarative_base

from conn_to_story import (
    cleanup_temp_files,
    get_proxy_count,
    get_working_proxy_config,
    mark_proxy_failed,
    req_to_storyviewer_cloudscraper,
)
from insta_viewer import fetch_new_stories, get_headers
from logger_config import logger
from storynavigationapi import get_stories_with_fallback

load_dotenv()

API_TOKEN = str(os.getenv("API_TOKEN"))
bot = Bot(token=API_TOKEN)

Base = declarative_base(metadata=MetaData(schema="public"))


host, password, database, user, schema = map(
    os.getenv, ["HOST", "PASSWORD", "DATABASE", "USER", "SCHEMA"]
)

engine = create_async_engine(
    f"postgresql+asyncpg://{user}:{password}@{host}/{database}",
    pool_pre_ping=True,
    connect_args={"timeout": 5},  # быстро падать, а не висеть, если БД недоступна
)

# ----------------------------
# Media disk cache utilities
# ----------------------------
STORY_CACHE_ENABLED = os.getenv("STORY_CACHE_ENABLED", "true").lower() == "true"
STORY_CACHE_DIR = os.getenv("STORY_CACHE_DIR", "/tmp/story_cache")
STORY_CACHE_TTL_SECONDS = int(os.getenv("STORY_CACHE_TTL_SECONDS", "86400"))  # 1 day
STORY_CACHE_MAX_SIZE_MB = int(os.getenv("STORY_CACHE_MAX_SIZE_MB", "1024"))  # 1 GB
STORY_CACHE_PURGE_INTERVAL_SEC = int(os.getenv("STORY_CACHE_PURGE_INTERVAL_SEC", "1800"))  # 30 min
_story_cache_last_purge_ts = 0

# Telegram file_id cache settings
TG_FILE_ID_TTL_SECONDS = int(os.getenv("TG_FILE_ID_TTL_SECONDS", "604800"))  # 7 days


def ensure_story_cache_dir() -> str:
    try:
        os.makedirs(STORY_CACHE_DIR, exist_ok=True)
    except Exception as e:
        logger.warning(f"Не удалось создать каталог кэша сторис '{STORY_CACHE_DIR}': {e}")
    return STORY_CACHE_DIR


def build_story_cache_path(source_url: str, media_type: str) -> str:
    ext = ".jpg" if media_type == "image" else ".mp4"
    url_hash = hashlib.sha256(source_url.encode("utf-8")).hexdigest()
    cache_dir = ensure_story_cache_dir()
    return os.path.join(cache_dir, f"{url_hash}{ext}")


def is_story_cache_valid(path: str) -> bool:
    try:
        st = os.stat(path)
        if st.st_size <= 0:
            return False
        age = time.time() - st.st_mtime
        return age <= STORY_CACHE_TTL_SECONDS
    except Exception:
        return False


def get_dir_size_bytes(path: str) -> int:
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            fp = os.path.join(root, name)
            try:
                total += os.path.getsize(fp)
            except Exception:
                pass
    return total


def purge_story_cache_if_needed(force: bool = False) -> None:
    global _story_cache_last_purge_ts
    if not STORY_CACHE_ENABLED:
        return
    now = time.time()
    if not force and (now - _story_cache_last_purge_ts) < STORY_CACHE_PURGE_INTERVAL_SEC:
        return
    _story_cache_last_purge_ts = now

    cache_dir = ensure_story_cache_dir()
    try:
        # Удаляем просроченные файлы
        for name in os.listdir(cache_dir):
            fp = os.path.join(cache_dir, name)
            try:
                if not is_story_cache_valid(fp):
                    os.remove(fp)
            except Exception:
                pass

        # Проверяем общий размер и, если превышен, чистим самые старые
        max_bytes = STORY_CACHE_MAX_SIZE_MB * 1024 * 1024
        total_size = get_dir_size_bytes(cache_dir)
        if total_size > max_bytes:
            files = []
            for name in os.listdir(cache_dir):
                fp = os.path.join(cache_dir, name)
                try:
                    st = os.stat(fp)
                    files.append((st.st_mtime, st.st_size, fp))
                except Exception:
                    pass
            files.sort()  # старые сначала
            for _, sz, fp in files:
                try:
                    os.remove(fp)
                    total_size -= sz
                    if total_size <= max_bytes:
                        break
                except Exception:
                    pass
    except Exception as e:
        logger.warning(f"Ошибка очистки кэша сторис: {e}")


def get_country_by_ip(ip_address: str) -> str | None:
    """
    Определяет код страны по IP адресу
    Возвращает двухбуквенный код страны (например, 'RU', 'US', 'DE')
    """
    if not ip_address or ip_address in ["127.0.0.1", "localhost", "::1"]:
        logger.debug(f"Пропускаем локальный IP: {ip_address}")
        return None

    # Проверяем, что это валидный IP, а не домен
    if not is_valid_ip(ip_address):
        logger.warning(f"Получен невалидный IP или домен: {ip_address}")
        return None

    try:
        # Используем бесплатный API для определения геолокации
        url = f"http://ip-api.com/json/{ip_address}?fields=countryCode,status"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status == 200:
                data = json.loads(response.read().decode())

                if data.get("status") == "success":
                    country_code = data.get("countryCode")
                    if country_code:
                        logger.info(f"✅ IP {ip_address} определен как страна: {country_code}")
                        return country_code.upper()
                    else:
                        logger.warning(f"API вернул пустой country_code для IP {ip_address}")
                else:
                    logger.warning(f"API вернул ошибку для IP {ip_address}: {data}")
            else:
                logger.warning(
                    f"API геолокации вернул статус {response.status} для IP {ip_address}"
                )
    except Exception as e:
        logger.warning(f"Ошибка при определении страны для IP {ip_address}: {e}")

    return None


def get_country_by_language(language_code: str) -> str | None:
    """
    Определяет вероятную страну по языковому коду как fallback
    """
    if not language_code:
        return None

    language_to_country = {
        "ru": "RU",
        "en": "US",
        "de": "DE",
        "fr": "FR",
        "it": "IT",
        "es": "ES",
        "pt": "BR",
        "tr": "TR",
        "uk": "UA",
        "uz": "UZ",
        "ar": "AE",
        "zh": "CN",
        "ja": "JP",
        "ko": "KR",
    }

    country = language_to_country.get(language_code.lower())
    if country:
        logger.info(f"Определена страна {country} по языку {language_code}")
    return country


def get_client_ip(request_headers: dict) -> str:
    """
    Извлекает реальный IP клиента из заголовков запроса
    """
    # Проверяем различные заголовки для получения реального IP
    ip_headers = [
        "X-Forwarded-For",
        "X-Real-IP",
        "X-Client-IP",
        "CF-Connecting-IP",  # Cloudflare
        "True-Client-IP",
        "HTTP_X_FORWARDED_FOR",
        "HTTP_X_REAL_IP",
    ]

    for header in ip_headers:
        ip = request_headers.get(header)
        if ip:
            # X-Forwarded-For может содержать несколько IP через запятую
            if "," in ip:
                ip = ip.split(",")[0].strip()

            # Проверяем, что это валидный IP
            if is_valid_ip(ip):
                logger.debug(f"Найден валидный IP в заголовке {header}: {ip}")
                return ip
            else:
                logger.debug(f"Невалидный IP в заголовке {header}: {ip}")

    # Fallback - пытаемся получить из host, но только если это IP
    host = request_headers.get("host", "127.0.0.1")
    if ":" in host:
        host = host.split(":")[0]  # Убираем порт

    if is_valid_ip(host):
        logger.debug(f"Используем IP из host: {host}")
        return host
    else:
        logger.warning(f"Host содержит домен вместо IP: {host}, используем localhost")

        # Дополнительная попытка - проверяем другие заголовки
        additional_headers = [
            "x-forwarded-for",  # lowercase
            "x-real-ip",  # lowercase
            "forwarded",
            "client-ip",
            "remote-addr",
        ]

        for header in additional_headers:
            ip = request_headers.get(header)
            if ip and is_valid_ip(ip.split(",")[0].strip()):
                logger.info(f"Найден IP в дополнительном заголовке {header}: {ip}")
                return ip.split(",")[0].strip()

        return "127.0.0.1"


def is_valid_ip(ip: str) -> bool:
    """Проверяет, является ли строка валидным IP адресом"""
    ipv4_pattern = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
    ipv6_pattern = re.compile(r"^([0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}$")

    if ipv4_pattern.match(ip):
        # Проверяем диапазоны для IPv4
        parts = ip.split(".")
        return all(0 <= int(part) <= 255 for part in parts)
    elif ipv6_pattern.match(ip):
        return True

    return False


def get_country_subscription_mapping() -> dict[str, dict[str, str]]:
    """
    Возвращает маппинг стран на валюты и языки
    """
    return {
        # Русскоязычные страны
        "RU": {"currency": "RUB", "language": "ru", "price_coefficient": 1.0},
        "BY": {"currency": "BYN", "language": "ru", "price_coefficient": 0.8},
        "KZ": {"currency": "KZT", "language": "ru", "price_coefficient": 1.2},
        # Европа
        "DE": {"currency": "EUR", "language": "de", "price_coefficient": 1.0},
        "FR": {"currency": "EUR", "language": "fr", "price_coefficient": 1.0},
        "IT": {"currency": "EUR", "language": "it", "price_coefficient": 1.0},
        "ES": {"currency": "EUR", "language": "es", "price_coefficient": 1.0},
        "NL": {"currency": "EUR", "language": "en", "price_coefficient": 1.0},
        "AT": {"currency": "EUR", "language": "de", "price_coefficient": 1.0},
        "BE": {"currency": "EUR", "language": "en", "price_coefficient": 1.0},
        # Англоязычные страны
        "US": {"currency": "USD", "language": "en", "price_coefficient": 1.0},
        "GB": {"currency": "GBP", "language": "en", "price_coefficient": 1.1},
        "CA": {"currency": "CAD", "language": "en", "price_coefficient": 0.9},
        "AU": {"currency": "AUD", "language": "en", "price_coefficient": 0.9},
        # Другие страны
        "TR": {"currency": "TRY", "language": "tr", "price_coefficient": 0.7},
        "UZ": {"currency": "UZS", "language": "uz", "price_coefficient": 0.5},
        "UA": {"currency": "UAH", "language": "uk", "price_coefficient": 0.6},
        "BR": {"currency": "BRL", "language": "pt-br", "price_coefficient": 0.8},
        "AE": {"currency": "AED", "language": "ar", "price_coefficient": 1.0},
        "SA": {"currency": "SAR", "language": "ar", "price_coefficient": 1.0},
        # По умолчанию
        "DEFAULT": {"currency": "USD", "language": "en", "price_coefficient": 1.0},
    }


class UserStates(StatesGroup):
    mail = State()


# Модель таблицы пользователей
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, unique=True, nullable=False)
    notify = Column(Boolean, nullable=False, default=False)
    username = Column(String, nullable=True)
    searched_username = Column(String, nullable=True)
    first_name = Column(String, nullable=True)
    last_name = Column(String, nullable=True)
    language_code = Column(String, nullable=True)  # Новый столбец для языка пользователя
    ip_address = Column(String, nullable=True)  # IP адрес пользователя для определения страны
    country_code = Column(String, nullable=True)  # Код страны, определенный по IP
    stories_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    blocked = Column(Boolean, default=False)
    subscription = Column(
        DateTime, nullable=True
    )  # Столбец для хранения информации о подписке (дата и время)
    trial_notify_attempts = Column(
        Integer, nullable=True, default=3
    )  # Количество пробных попыток уведомлений
    last_activity = Column(DateTime, nullable=True)  # Последняя активность пользователя в API


class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, nullable=False)
    out_sum = Column(String, nullable=False)
    inv_id = Column(String, nullable=False)
    fee = Column(String, nullable=True)
    email = Column(String, nullable=True)
    payment_method = Column(String, nullable=True)
    inc_curr_label = Column(String, nullable=True)
    signature_value = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    status = Column(String, nullable=True)  # success, failed, etc
    raw_data = Column(JSON, nullable=True)  # для хранения всех пришедших данных


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    country_code = Column(String, nullable=False, unique=True)
    language_code = Column(String, nullable=True)
    price = Column(String, nullable=False)
    currency = Column(String, nullable=False)
    description = Column(String, nullable=False)
    stars_amount = Column(Integer, nullable=True)  # Цена в Telegram Stars
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class TelegramStarsPayment(Base):
    __tablename__ = "telegram_stars_payments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    payment_id = Column(String, nullable=False, unique=True)  # Уникальный ID платежа
    user_id = Column(BigInteger, nullable=False)  # Telegram ID пользователя
    stars_amount = Column(Integer, nullable=False)  # Количество Stars
    original_price = Column(Float, nullable=False)  # Оригинальная цена в другой валюте
    original_currency = Column(String, nullable=False)  # Оригинальная валюта (USD, RUB и т.д.)
    status = Column(String, nullable=False, default="pending")  # pending, success, failed
    invoice_payload = Column(String, nullable=True)  # Payload инвойса
    telegram_charge_id = Column(String, nullable=True)  # ID транзакции от Telegram
    provider_charge_id = Column(String, nullable=True)  # ID от провайдера платежей
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# Функция для создания таблиц
async def init_db():
    """
    Инициализирует базу данных: создает таблицы и выполняет миграции
    """
    try:
        # Создание всех таблиц на основе моделей SQLAlchemy
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            logger.info("Таблицы SQLAlchemy созданы или обновлены")

        # Выполняем миграции
        await migrate_to_ip_pricing_on_startup()

        # Инициализируем подписки по умолчанию
        await init_default_subscriptions()

        logger.info("База данных успешно инициализирована")

    except Exception as e:
        logger.error(f"Ошибка при инициализации базы данных: {e}")
        raise


async def select_users():
    async with AsyncSession(engine) as session:
        query = select(User)
        result = await session.execute(query)
        users = result.scalars().all()
        return users


async def select_user(user_id, session=None):
    if session is None:
        async with AsyncSession(engine) as session:
            query = select(User).where(User.telegram_id == user_id)
            result = await session.execute(query)
            user = result.scalars().first()
            return user
    else:
        query = select(User).where(User.telegram_id == user_id)
        result = await session.execute(query)
        user = result.scalars().first()
        return user


async def select_selected_username(username: str) -> list[int]:
    """
    Вернёт список telegram_id всех пользователей,
    у которых в поле User.searched_username (строка через ';')
    встречается данный username и включены уведомления (notify=True).
    """
    async with AsyncSession(engine) as session:
        pattern = f"(^|;){re.escape(username)}(;|$)"
        stmt = select(User.telegram_id).where(
            User.searched_username.op("~")(pattern), User.notify == True
        )
        result = await session.execute(stmt)
        return result.scalars().all()


async def register_user(user_id):
    async with AsyncSession(engine) as session:
        stmt = User(telegram_id=user_id)


async def write_to_db_searched_users(searched_username: str | None, user_id: int):
    logger.info(f"Добавление поискового запроса {searched_username} для пользователя {user_id}")
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None:
            existing = user.searched_username.rstrip(";") if user.searched_username else ""
            usernames = existing.split(";") if existing else []
            if searched_username and searched_username not in usernames:
                logger.debug(f"Добавление нового поискового запроса {searched_username}")
                if existing:
                    user.searched_username = f"{existing};{searched_username};"
                else:
                    user.searched_username = f"{searched_username};"
        else:
            logger.warning(f"Пользователь {user_id} не найден, создание новой записи")
            user = User(telegram_id=user_id, searched_username=f"{searched_username or ''};")
        session.add(user)
        await session.commit()
        logger.info(
            f"Поисковый запрос {searched_username} успешно добавлен для пользователя {user_id}"
        )


async def get_user_notify(user_id: int):
    usernames = []
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None:
            for username in (user.searched_username or "").split(";"):
                if username.strip():
                    usernames.append(username)
            res = {"usernames": usernames, "notify": user.notify}
            return res
        else:
            return None


async def change_notify(user_id: int):
    async with AsyncSession(engine) as session:
        result = await session.execute(select(User).where(User.telegram_id == user_id))
        user = result.scalar_one_or_none()
        if user is None:
            return False

        new_notify = not user.notify
        user.notify = new_notify
        await session.commit()
        return True


async def set_block_status_user(user_id: int):
    logger.info(
        f"Установка статуса блокировки для пользователя {user_id} и отключение уведомлений."
    )
    async with AsyncSession(engine) as session:
        stmt = update(User).where(User.telegram_id == user_id).values(blocked=True, notify=False)
        await session.execute(stmt)
        await session.commit()
        logger.info(f"Пользователь {user_id} успешно заблокирован, уведомления отключены.")
        return True


async def handle_bot_blocked_error(user_id: int, error: Exception) -> bool:
    """
    Универсальная функция для обработки ошибок блокировки бота пользователем.
    Поддерживает различные типы ошибок Telegram API.

    Args:
        user_id: ID пользователя в Telegram
        error: Исключение, которое произошло при отправке сообщения

    Returns:
        True если пользователь был заблокирован, False если ошибка не связана с блокировкой
    """
    error_msg = str(error).lower()

    # Проверяем различные варианты ошибок блокировки
    blocked_keywords = [
        "bot was blocked",
        "user is deactivated",
        "forbidden: bot was blocked by the user",
        "chat not found",
        "user_is_blocked",
        "user not found",
        "telegram.error.forbidden",
        "telegram.error.badrequest",
        "telegram.error.invalidchatid",
        "telegram.error.retryafter",
    ]

    # Проверяем тип ошибки (для aiogram)
    error_type = type(error).__name__.lower()
    blocked_error_types = [
        "telegramforbiddenerror",
        "chatnotfound",
        "userdeactivated",
        "badrequest",
        "forbidden",
    ]

    is_blocked_error = any(keyword in error_msg for keyword in blocked_keywords) or any(
        error_type == blocked_type for blocked_type in blocked_error_types
    )

    if is_blocked_error:
        try:
            # Прямой вызов функции без greenlet_spawn для избежания проблем с корутинами
            async with AsyncSession(engine) as session:
                # Проверяем, не заблокирован ли уже пользователь
                stmt = select(User).where(User.telegram_id == user_id)
                result = await session.execute(stmt)
                user = result.scalar_one_or_none()

                if user and not user.blocked:
                    # Обновляем статус только если пользователь существует и не заблокирован
                    await set_block_status_user(user_id)
                    logger.warning(f"Пользователь {user_id} заблокировал бота. Ошибка: {error}")
                    return True
                elif user and user.blocked:
                    logger.debug(f"Пользователь {user_id} уже помечен как заблокировавший бота")
                    return True
                else:
                    logger.warning(f"Пользователь {user_id} не найден в базе данных")
                    return False

        except Exception as db_error:
            logger.error(
                f"Ошибка при обновлении статуса блокировки для пользователя {user_id}: {db_error}"
            )
            return False

    return False


async def update_user_activity(user_id: int):
    """
    Обновляет время последней активности пользователя в API
    """
    try:
        async with AsyncSession(engine) as session:
            current_time = datetime.utcnow()
            stmt = (
                update(User).where(User.telegram_id == user_id).values(last_activity=current_time)
            )
            await session.execute(stmt)
            await session.commit()
            logger.debug(f"Обновлена активность пользователя {user_id}: {current_time}")
            return True
    except Exception as e:
        logger.error(f"Ошибка при обновлении активности пользователя {user_id}: {e}")
        return False


async def update_user_subscription(user_id: int, subscription_end_date: datetime):
    logger.info(f"Обновление подписки для пользователя {user_id} до {subscription_end_date}.")
    async with AsyncSession(engine) as session:
        stmt = (
            update(User)
            .where(User.telegram_id == user_id)
            .values(subscription=subscription_end_date)
        )
        await session.execute(stmt)
        await session.commit()
        logger.info(f"Подписка пользователя {user_id} успешно обновлена.")
        return True


async def check_user_subscription(user_id: int) -> bool:
    """
    Проверяет, активна ли подписка у пользователя.
    """
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user and user.subscription and user.subscription > datetime.utcnow():
            logger.debug(f"Подписка пользователя {user_id} активна до {user.subscription}.")
            return True
        else:
            logger.debug(
                f"Подписка пользователя {user_id} неактивна или истекла. (Subscription: {user.subscription if user else 'N/A'})"
            )
            return False


async def send_story_media(user, media_url, media_type, caption=""):
    """
    Отправляет медиа-путь (URL) истории пользователю,
    чтобы Telegram сам скачал файл.
    Теперь с улучшенной обработкой ошибок и circuit breaker.
    """
    # Circuit breaker для проблемных URL
    url_hash = hashlib.md5(media_url.encode()).hexdigest()[:8]

    # Инициализируем circuit breaker если его нет
    if not hasattr(send_story_media, "_failed_urls"):
        send_story_media._failed_urls = {}

    # Проверяем, не является ли этот URL проблемным
    if send_story_media._failed_urls.get(url_hash, 0) >= 3:
        logger.warning(
            f"URL {url_hash} помечен как проблемный (circuit breaker), пропускаем отправку"
        )
        return False

    max_retries = int(os.getenv("TELEGRAM_MEDIA_RETRY_ATTEMPTS", "3"))
    retry_delay = float(os.getenv("TELEGRAM_MEDIA_RETRY_DELAY", "2.0"))

    for attempt in range(max_retries):
        try:
            # Добавляем случайную задержку между попытками
            if attempt > 0:
                delay = retry_delay * (attempt + 1) + random.uniform(0, 2)
                logger.info(
                    f"Повтор отправки медиа через {delay:.1f}s (попытка {attempt + 1}/{max_retries})"
                )
                await asyncio.sleep(delay)

            # Добавляем специальные заголовки для улучшения совместимости с Telegram
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
                "Accept-Encoding": "gzip, deflate",
                "Connection": "keep-alive",
                "Upgrade-Insecure-Requests": "1",
            }

            # Проверяем доступность URL перед отправкой в Telegram
            def check_url_availability(url: str, headers: dict) -> int:
                """Синхронная проверка доступности URL через urllib"""
                try:
                    req = urllib.request.Request(url, headers=headers)
                    req.get_method = lambda: "HEAD"
                    with urllib.request.urlopen(req, timeout=10) as response:
                        return response.status
                except urllib.error.HTTPError as e:
                    return e.code
                except Exception:
                    # Не используем logger в ThreadPoolExecutor
                    return 0

            executor = ThreadPoolExecutor(max_workers=1)
            loop = asyncio.get_event_loop()
            status_code = await loop.run_in_executor(
                executor, check_url_availability, media_url, headers
            )

            if status_code not in [200, 206]:
                logger.warning(f"URL недоступен (status {status_code}): {media_url}")
                # Добавлено: обработка SSL ошибок
                if status_code == 0:
                    logger.warning(
                        f"SSL ошибка или timeout при доступе к {media_url}, попытка пропущена, URL не помечается как фатальный."
                    )
                    continue
                # Помечаем URL как проблемный только если не SSL ошибка
                send_story_media._failed_urls[url_hash] = (
                    send_story_media._failed_urls.get(url_hash, 0) + 1
                )
                continue

            # Отправляем через Telegram Bot API
            if media_type == "image":
                await bot.send_photo(chat_id=user.telegram_id, photo=media_url, caption=caption)
            elif media_type == "video":
                await bot.send_video(chat_id=user.telegram_id, video=media_url, caption=caption)
            else:
                logger.error(f"Неизвестный тип медиа: {media_type}")
                return False

            logger.info(f"Успешно отправлено медиа по URL для пользователя {user.telegram_id}")
            # Сбрасываем счетчик неудач при успешной отправке
            if url_hash in send_story_media._failed_urls:
                del send_story_media._failed_urls[url_hash]
            return True

        except Exception as e:
            error_message = str(e).lower()

            # Определяем тип ошибки
            if "bad request: failed to get http url content" in error_message:
                logger.warning(f"Telegram не может получить контент по URL {media_url}: {e}")
                # Помечаем URL как проблемный
                send_story_media._failed_urls[url_hash] = (
                    send_story_media._failed_urls.get(url_hash, 0) + 1
                )
                return False  # Не повторяем при этой ошибке
            elif "bad request: wrong type of the web page content" in error_message:
                logger.warning(f"Неверный тип контента для URL {media_url}: {e}")
                # Помечаем URL как проблемный
                send_story_media._failed_urls[url_hash] = (
                    send_story_media._failed_urls.get(url_hash, 0) + 1
                )
                return False  # Не повторяем при этой ошибке
            elif "user_is_blocked" in error_message:
                logger.warning(f"Пользователь {user.telegram_id} заблокировал бота")
                await set_block_status_user(user.telegram_id)
                return False  # Не повторяем при этой ошибке
            elif "429" in error_message or "too many requests" in error_message:
                logger.warning(f"Rate limit при отправке медиа по URL (попытка {attempt + 1}): {e}")
                # Увеличиваем задержку для rate limit
                if attempt < max_retries - 1:
                    continue
            else:
                logger.error(f"Ошибка при отправке медиа по URL (попытка {attempt + 1}): {e}")
                if attempt < max_retries - 1:
                    continue

    # Если все попытки неудачны, помечаем URL как проблемный
    send_story_media._failed_urls[url_hash] = send_story_media._failed_urls.get(url_hash, 0) + 1
    logger.error(f"Не удалось отправить медиа по URL после {max_retries} попыток: {media_url}")
    return False


async def save_user(
    telegram_id: int,
    username: str | None,
    first_name: str | None,
    last_name: str | None,
    language_code: str | None,
    ip_address: str | None = None,
):
    logger.info(f"Сохранение/обновление пользователя {telegram_id}")

    # Определяем страну по IP адресу
    country_code = None
    if ip_address:
        country_code = get_country_by_ip(ip_address)
        logger.debug(f"IP {ip_address} определен как страна: {country_code}")

    # Если не удалось определить страну по IP, пытаемся по языку
    if not country_code and language_code:
        country_code = get_country_by_language(language_code)
        logger.debug(f"Fallback: определена страна {country_code} по языку {language_code}")

    async with AsyncSession(engine) as session:
        result = await session.execute(select(User).filter_by(telegram_id=telegram_id))
        existing_user = result.scalar_one_or_none()
        if not existing_user:
            logger.debug(f"Создание нового пользователя {telegram_id}")
            new_user = User(
                telegram_id=telegram_id,
                username=username or "",
                searched_username="",
                first_name=first_name or "",
                last_name=last_name or "",
                language_code=language_code or "",
                ip_address=ip_address,
                country_code=country_code,
                trial_notify_attempts=3,
            )
            session.add(new_user)
        else:
            logger.debug(f"Обновление существующего пользователя {telegram_id}")
            existing_user.username = username or ""
            existing_user.first_name = first_name or ""
            existing_user.last_name = last_name or ""
            existing_user.language_code = language_code or ""

            # Обновляем IP и страну только если предоставлен новый IP или если страна не была определена ранее
            if ip_address:
                existing_user.ip_address = ip_address
                # Не затираем уже определённую страну значением None при сбое гео-API
                if country_code:
                    existing_user.country_code = country_code
            elif not existing_user.country_code and country_code:
                # Если страна не была определена ранее, но теперь определилась по языку
                existing_user.country_code = country_code

            session.add(existing_user)
        await session.commit()
        logger.info(f"Пользователь {telegram_id} успешно сохранен")


async def get_story_by_schedule() -> bool:
    logger.info("Начато получение историй по расписанию")

    REDIS_PASSWORD = os.getenv("REDIS_PASSWORD")
    REDIS_URL = f"redis://:{REDIS_PASSWORD}@{os.getenv('REDIS_URL')}:{os.getenv('REDIS_PORT')}/{os.getenv('REDIS_DB')}"
    redis_client = aioredis.from_url(REDIS_URL, encoding="utf-8", decode_responses=True)

    users: list[User] = await select_users()
    user_map = {u.telegram_id: u for u in users}
    all_usernames: set[str] = set()
    for u in users:
        all_usernames.update(filter(None, u.searched_username.split(";")))

    logger.debug(f"Найдено {len(all_usernames)} уникальных usernames для проверки")

    headers = await get_headers()

    try:
        # Получаем количество прокси для расчета интервала
        proxy_count = get_proxy_count()
        base_delay = 12

        # Если прокси больше 1, уменьшаем интервал пропорционально
        if proxy_count > 1:
            base_delay = base_delay / proxy_count
            logger.info(
                f"Используется {proxy_count} прокси, интервал между запросами уменьшен в {proxy_count} раз до {base_delay:.1f}s"
            )

        # Используем urllib для создания сессии, но нужно создать совместимую обертку
        class RequestsSession:
            """Обертка для urllib, совместимая с aiohttp.ClientSession"""

            def __init__(self):
                self.headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.5",
                    "Referer": "https://www.instagram.com/",
                    "Origin": "https://www.instagram.com",
                }
                self.executor = ThreadPoolExecutor(max_workers=1)

            async def get(self, url, **kwargs):
                """Асинхронная обертка для GET запросов"""
                loop = asyncio.get_event_loop()
                return await loop.run_in_executor(self.executor, self._get_sync, url, kwargs)

            def _get_sync(self, url, kwargs):
                """Синхронный GET запрос"""
                try:
                    req = urllib.request.Request(url, headers=self.headers)
                    with urllib.request.urlopen(req, timeout=kwargs.get("timeout", 30)) as response:
                        # Создаем объект, похожий на requests.Response
                        class UrllibResponse:
                            def __init__(self, response):
                                self.status_code = response.status
                                self.text = response.read().decode("utf-8")
                                self.content = self.text.encode("utf-8")

                            def json(self):
                                return json.loads(self.text)

                        return UrllibResponse(response)
                except urllib.error.HTTPError as e:

                    class ErrorResponse:
                        def __init__(self, code):
                            self.status_code = code
                            self.text = ""
                            self.content = b""

                    return ErrorResponse(e.code)
                except Exception:

                    class ErrorResponse:
                        def __init__(self):
                            self.status_code = 0
                            self.text = ""
                            self.content = b""

                    return ErrorResponse()

            async def close(self):
                """Закрываем executor"""
                self.executor.shutdown(wait=False)

        session = RequestsSession()

        try:
            for username in all_usernames:
                logger.debug(f"Проверка историй для {username}")
                await asyncio.sleep(base_delay)

                new_stories = await fetch_new_stories(username, redis_client, session)
                if not new_stories:
                    logger.debug(f"Новых историй для {username} не найдено")
                    continue

                subscriber_ids = await select_selected_username(username)
                logger.debug(f"Найдено {len(subscriber_ids)} подписчиков для {username}")

                for tg_id in subscriber_ids:
                    user = user_map.get(tg_id)
                    if not user or not user.notify:
                        continue

                    key = f"user:{tg_id}:sent_stories"
                    unsent = []
                    for story in new_stories:
                        story_id = story["id"]
                        if not await redis_client.sismember(key, story_id):
                            unsent.append((story_id, story))

                    if not unsent:
                        continue

                    logger.info(f"Отправка {len(unsent)} новых историй пользователю {tg_id}")
                    await bot.send_message(
                        chat_id=tg_id, text=f"Найдены новые истории для {username}!"
                    )

                    # Отправляем медиа группу
                    media_group = MediaGroupBuilder(caption="Ваши новые истории:")

                    for story_id, story in unsent:
                        caption = f"Новая история от {username}"
                        if story["media_type"] == "image":
                            media_group.add_photo(media=story["source"])
                        elif story["media_type"] == "video":
                            media_group.add_video(media=story["source"])

                    await asyncio.wait_for(
                        bot.send_media_group(chat_id=tg_id, media=media_group.build()),
                        timeout=float(os.getenv("TELEGRAM_REQUEST_TIMEOUT", "30")),
                    )

                    for story_id, story in unsent:
                        await redis_client.sadd(key, story_id)
                        logger.debug(f"История {story_id} отправлена пользователю {tg_id}")
        finally:
            await session.close()

        logger.info("Проверка историй по расписанию успешно завершена")
        return True

    except Exception as e:
        logger.error(f"Ошибка в get_story_by_schedule: {e}")
        return False

    finally:
        await redis_client.close()


def download_media_with_priority_cdn(
    url: str, media_type: str, proxy_cfg: dict | None = None, timeout: int = 10
) -> tuple[bytes | None, int, str | None]:
    """
    Сначала пробуем скачать с Instagram CDN (через прокси), если ошибка 4xx — пробуем через storyviewer CDN
    Возвращает (content, status_code, error_message)
    """
    import base64
    import http.cookiejar
    import urllib.request

    decoded_instagram_url = None
    if "storyviewer.com" in url.lower() and "/aHR0c" in url:
        try:
            encoded_part = url.split("/")[-1]
            padding = 4 - len(encoded_part) % 4
            if padding != 4:
                encoded_part += "=" * padding
            decoded_instagram_url = base64.b64decode(encoded_part).decode("utf-8")
        except Exception:
            decoded_instagram_url = None
    if not decoded_instagram_url:
        decoded_instagram_url = url

    def try_download(
        target_url: str, is_instagram: bool = True
    ) -> tuple[bytes | None, int, str | None]:
        try:
            if is_instagram:
                download_headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                    "Accept": "image/avif,image/webp,image/apng,image/jpeg,image/png,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Accept-Encoding": "gzip, deflate, br",
                    "Referer": "https://www.instagram.com/",
                    "Origin": "https://www.instagram.com",
                    "Sec-Fetch-Dest": "image",
                    "Sec-Fetch-Mode": "cors",
                    "Sec-Fetch-Site": "same-site",
                }
            else:
                download_headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Accept-Encoding": "gzip, deflate, br, zstd",
                    "Cache-Control": "no-cache",
                    "Pragma": "no-cache",
                    "Sec-Ch-Ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
                    "Sec-Ch-Ua-Mobile": "?0",
                    "Sec-Ch-Ua-Platform": '"Windows"',
                    "Sec-Fetch-Dest": "image" if media_type == "image" else "video",
                    "Sec-Fetch-Mode": "no-cors",
                    "Sec-Fetch-Site": "cross-site",
                    "Referer": "https://www.instagram.com/",
                    "Origin": "https://www.instagram.com",
                }
            req = urllib.request.Request(target_url, headers=download_headers)
            opener = urllib.request.build_opener()
            cookie_jar = http.cookiejar.CookieJar()
            cookie_handler = urllib.request.HTTPCookieProcessor(cookie_jar)
            if proxy_cfg:
                proxy_url = proxy_cfg["server"]
                if proxy_cfg.get("username") and proxy_cfg.get("password"):
                    from urllib.parse import urlparse

                    parsed = urlparse(proxy_url)
                    proxy_url = f"{parsed.scheme}://{proxy_cfg['username']}:{proxy_cfg['password']}@{parsed.hostname}:{parsed.port}"
                proxy_handler = urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
                opener = urllib.request.build_opener(proxy_handler, cookie_handler)
            else:
                opener = urllib.request.build_opener(cookie_handler)
            with opener.open(req, timeout=timeout) as response:
                status_code = response.status
                content_length = response.headers.get("content-length")
                if content_length:
                    file_size = int(content_length)
                    max_size = 10 * 1024 * 1024 if media_type == "image" else 50 * 1024 * 1024
                    if file_size > max_size:
                        return None, status_code, "File too large for media group"
                if status_code != 200:
                    return None, status_code, f"HTTP {status_code}"
                content = bytearray()
                max_file_size_mb = 20
                max_file_size = max_file_size_mb * 1024 * 1024
                telegram_limit = 10 * 1024 * 1024 if media_type == "image" else 50 * 1024 * 1024
                while True:
                    chunk = response.read(8192)
                    if not chunk:
                        break
                    content.extend(chunk)
                    if len(content) > max_file_size:
                        return None, status_code, "File too large for download"
                    if len(content) > telegram_limit:
                        return None, status_code, "File too large for media group"
                if len(content) == 0:
                    return None, status_code, "Empty file"
                return bytes(content), status_code, None
        except urllib.error.HTTPError as e:
            return None, e.code, f"HTTP {e.code}: {e.reason}"
        except urllib.error.URLError as e:
            return None, 0, str(e.reason)
        except Exception as e:
            return None, 0, str(e)

    # 1. Сначала Instagram CDN
    insta_content, insta_status, insta_error = try_download(decoded_instagram_url, True)
    if insta_content is not None and insta_status == 200:
        return insta_content, insta_status, insta_error
    # Если ошибка 4xx, пробуем storyviewer CDN
    if insta_status and str(insta_status).startswith("4"):
        story_content, story_status, story_error = try_download(url, False)
        if story_content is not None and story_status == 200:
            return story_content, story_status, story_error
        return None, story_status, story_error
    # Если ошибка не 4xx, возвращаем как есть
    return insta_content, insta_status, insta_error


async def download_media_to_temp(url: str, media_type: str) -> tuple[str | None, bool, bool]:
    """
    Скачивает медиафайл по URL во временную папку с поддержкой обхода Cloudflare.
    Возвращает кортеж (путь_к_файлу, is_fatal_error, is_too_large)
    is_fatal_error=True означает что не стоит пытаться скачать этот файл снова
    is_too_large=True означает что файл слишком большой для медиагруппы, но можно отправить по URL
    """
    # Circuit breaker: проверяем, не является ли этот URL проблемным
    url_hash = hashlib.md5(url.encode()).hexdigest()[:8]
    if not hasattr(download_media_to_temp, "_failed_urls"):
        download_media_to_temp._failed_urls = {}

    # Если URL уже неудачно скачивался 2+ раза, помечаем как фатальную ошибку
    if download_media_to_temp._failed_urls.get(url_hash, 0) >= 2:
        logger.warning(f"URL {url_hash} помечен как проблемный (circuit breaker), пропускаем")
        return None, True, False

    logger.debug(f"Начинаем скачивание медиафайла: {url} (тип: {media_type})")

    ext = ".jpg" if media_type == "image" else ".mp4"

    # Максимальное количество попыток для одного файла
    max_download_attempts = int(os.getenv("MAX_DOWNLOAD_ATTEMPTS", "3"))
    download_timeout = int(os.getenv("DOWNLOAD_TIMEOUT", "60"))

    # Пробуем разные прокси при ошибках - используем все доступные прокси
    max_proxy_attempts = get_proxy_count()  # Используем все прокси, а не ограничиваем
    logger.debug(f"Доступно прокси: {max_proxy_attempts}, попытаемся {max_proxy_attempts + 1} раз")

    # Создаем executor для синхронного cloudscraper
    executor = ThreadPoolExecutor(max_workers=1)

    def download_with_urllib(
        url: str, proxy_cfg: dict | None = None, attempt_num: int = 0
    ) -> tuple[bytes | None, int, str | None]:
        """
        Синхронная функция для скачивания через urllib с обходом простых защит
        Возвращает (content, status_code, error_message)
        """
        try:
            # Добавляем специальную обработку для URL от storyviewer.com
            original_url = url
            decoded_instagram_url = None
            if "storyviewer.com" in url.lower() and "/aHR0c" in url:
                # Это base64 encoded URL, попробуем его декодировать для получения оригинального URL
                try:
                    encoded_part = url.split("/")[-1]
                    # Добавляем padding если нужно
                    padding = 4 - len(encoded_part) % 4
                    if padding != 4:
                        encoded_part += "=" * padding
                    decoded_instagram_url = base64.b64decode(encoded_part).decode("utf-8")
                    if decoded_instagram_url.startswith("/"):
                        decoded_instagram_url = "https://" + decoded_instagram_url.lstrip("/")
                    logger.debug(f"Декодированный Instagram URL: {decoded_instagram_url}")
                except Exception as decode_error:
                    logger.debug(f"Не удалось декодировать URL: {decode_error}")

            # Создаем запрос с улучшенными заголовками для обхода блокировок
            # Используем разные User-Agent для разных попыток
            user_agents = [
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:132.0) Gecko/20100101 Firefox/132.0",
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            ]

            # Выбираем User-Agent в зависимости от номера попытки с прокси
            current_ua = user_agents[attempt_num % len(user_agents)]

            headers = {
                "User-Agent": current_ua,
                "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip, deflate, br, zstd",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
                "Sec-Ch-Ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
                "Sec-Ch-Ua-Mobile": "?0",
                "Sec-Ch-Ua-Platform": '"Windows"',
                "Sec-Fetch-Dest": "image" if media_type == "image" else "video",
                "Sec-Fetch-Mode": "no-cors",
                "Sec-Fetch-Site": "cross-site",
                "Referer": "https://www.instagram.com/",
                "Origin": "https://www.instagram.com",
            }

            # Для URL от Instagram добавляем дополнительные заголовки
            if "instagram.com" in url.lower():
                headers.update(
                    {
                        "Sec-Fetch-Site": "same-origin",
                        "Sec-Fetch-Mode": "cors",
                        "X-Requested-With": "XMLHttpRequest",
                    }
                )

            # Создаем opener с прокси если есть и обработкой перенаправлений
            opener = urllib.request.build_opener()

            # Добавляем обработчик cookie для сохранения сессии
            cookie_jar = http.cookiejar.CookieJar()
            cookie_handler = urllib.request.HTTPCookieProcessor(cookie_jar)

            if proxy_cfg:
                proxy_url = proxy_cfg["server"]
                if proxy_cfg.get("username") and proxy_cfg.get("password"):
                    parsed = urlparse(proxy_url)
                    proxy_url = f"{parsed.scheme}://{proxy_cfg['username']}:{proxy_cfg['password']}@{parsed.hostname}:{parsed.port}"

                # Настраиваем прокси handler
                proxy_handler = urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
                opener = urllib.request.build_opener(proxy_handler, cookie_handler)
            else:
                opener = urllib.request.build_opener(cookie_handler)

            def try_download_from_url(
                target_url: str, is_instagram_direct: bool = False
            ) -> tuple[bytes | None, int, str | None]:
                try:
                    # Разные заголовки для Instagram и storyviewer
                    if is_instagram_direct or ("instagram.com" in target_url.lower()):
                        download_headers = {
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                            "Accept": "image/avif,image/webp,image/apng,image/jpeg,image/png,*/*;q=0.8",
                            "Accept-Language": "en-US,en;q=0.9",
                            "Accept-Encoding": "gzip, deflate, br",
                            "Referer": "https://www.instagram.com/",
                            "Origin": "https://www.instagram.com",
                            "Sec-Fetch-Dest": "image",
                            "Sec-Fetch-Mode": "cors",
                            "Sec-Fetch-Site": "same-site",
                        }
                    else:
                        download_headers = headers

                    req = urllib.request.Request(target_url, headers=download_headers)

                    with opener.open(req, timeout=download_timeout) as response:
                        status_code = response.status

                        # Проверяем размер файла с учетом лимитов Telegram
                        content_length = response.headers.get("content-length")
                        if content_length:
                            file_size = int(content_length)
                            max_size = (
                                10 * 1024 * 1024 if media_type == "image" else 50 * 1024 * 1024
                            )
                            if file_size > max_size:
                                return None, status_code, "File too large for media group"

                        if status_code != 200:
                            return None, status_code, f"HTTP {status_code}"

                        # Скачиваем контент с проверкой размера
                        content = bytearray()
                        max_file_size_mb = int(os.getenv("MEDIA_DOWNLOAD_MAX_SIZE_MB", "20"))
                        max_file_size = max_file_size_mb * 1024 * 1024
                        telegram_limit = (
                            10 * 1024 * 1024 if media_type == "image" else 50 * 1024 * 1024
                        )

                        while True:
                            chunk = response.read(8192)
                            if not chunk:
                                break

                            content.extend(chunk)

                            if len(content) > max_file_size:
                                return None, status_code, "File too large for download"

                            if len(content) > telegram_limit:
                                return None, status_code, "File too large for media group"

                        if len(content) == 0:
                            return None, status_code, "Empty file"

                        return bytes(content), status_code, None

                except urllib.error.HTTPError as e:
                    return None, e.code, f"HTTP {e.code}: {e.reason}"
                except urllib.error.URLError as e:
                    return None, 0, str(e.reason)
                except Exception as e:
                    return None, 0, str(e)

            # Сначала пробуем скачать напрямую с Instagram URL
            content_bytes, status_code, error_msg = try_download_from_url(url, False)

            # Если это было storyviewer URL и получили 403, пробуем декодированный Instagram URL
            if (
                status_code == 403
                and decoded_instagram_url
                and "instagram.com" in decoded_instagram_url
            ):
                logger.debug(
                    f"Закодированный URL вернул 403, пробуем прямой Instagram URL: {decoded_instagram_url}"
                )
                content_bytes, status_code, error_msg = try_download_from_url(
                    decoded_instagram_url, True
                )

            return content_bytes, status_code, error_msg

        except urllib.error.HTTPError as e:
            return None, e.code, f"HTTP {e.code}: {e.reason}"
        except urllib.error.URLError as e:
            return None, 0, str(e.reason)
        except Exception as e:
            # Не используем logger в ThreadPoolExecutor, возвращаем ошибку в виде строки
            return None, 0, str(e)

    for proxy_attempt in range(max_proxy_attempts + 1):  # +1 для попытки без прокси
        proxy_cfg = None

        if proxy_attempt < max_proxy_attempts:
            proxy_cfg = get_working_proxy_config(1)
            if proxy_cfg:
                logger.debug(
                    f"Попытка {proxy_attempt + 1}/{max_proxy_attempts + 1}: скачивание через прокси {proxy_cfg['server']}"
                )
            else:
                logger.warning("Нет доступных прокси (все на кулдауне), ждём перед повтором")
                await asyncio.sleep(float(os.getenv("PROXY_GLOBAL_BACKOFF", "5")))
                continue
        else:
            logger.debug(
                f"Попытка {proxy_attempt + 1}/{max_proxy_attempts + 1}: скачивание без прокси"
            )

        try:
            # Запускаем urllib в отдельном потоке
            logger.debug(f"Запуск urllib для {url} в отдельном потоке")
            loop = asyncio.get_event_loop()
            content, status_code, error_msg = await loop.run_in_executor(
                executor, download_with_urllib, url, proxy_cfg, proxy_attempt
            )

            logger.debug(
                f"Получен результат от urllib для {url}: content={content is not None}, status_code={status_code}, error_msg={error_msg}"
            )

            if content is None:
                # Обрабатываем различные ошибки
                if status_code == 404:
                    logger.warning(f"Файл не найден (404): {url}")
                    return None, True, False  # Фатальная ошибка - не пытаемся снова
                elif status_code == 403:
                    logger.warning(f"Доступ запрещен (403): {url}")
                    # Для 403 ошибок пробуем другой User-Agent если это первая попытка с прокси
                    if proxy_cfg:
                        mark_proxy_failed(proxy_cfg)
                    # Не помечаем как фатальную ошибку сразу, пробуем другие прокси
                    if proxy_attempt < max_proxy_attempts - 1:
                        await asyncio.sleep(random.uniform(1, 3))  # Случайная задержка
                        continue
                    else:
                        return None, True, False  # Фатальная ошибка только после всех попыток
                elif status_code in [429, 503]:
                    logger.warning(f"Сервер перегружен ({status_code}): {url}")
                    # Для этих ошибок можем попробовать снова
                    if proxy_cfg:
                        mark_proxy_failed(proxy_cfg)
                    await asyncio.sleep(2)  # Небольшая задержка
                    continue
                elif error_msg == "File too large for media group":
                    return (
                        None,
                        False,
                        True,
                    )  # Слишком большой для медиагруппы, но можно отправить по URL
                elif error_msg == "File too large for download":
                    return None, False, True  # Слишком большой, отправляем по URL
                elif error_msg == "Empty file":
                    logger.warning(f"Скачан пустой файл: {url}")
                    return None, False, False  # Временная ошибка
                elif status_code != 200:
                    logger.warning(f"Неожиданный статус {status_code} для {url}")
                    # Помечаем прокси как неработающий только для прокси-ошибок
                    if proxy_cfg and status_code in [407, 502, 504]:
                        mark_proxy_failed(proxy_cfg)
                        continue
                    elif proxy_attempt == max_proxy_attempts:  # Последняя попытка
                        return None, False, False  # Временная ошибка
                    continue
                else:
                    # Обрабатываем ошибки соединения
                    if proxy_cfg and any(
                        keyword in error_msg.lower()
                        for keyword in [
                            "proxy",
                            "connection",
                            "network",
                            "blocked",
                            "refused",
                            "timeout",
                        ]
                    ):
                        logger.warning(
                            f"Ошибка с прокси {proxy_cfg['server']} при скачивании {url}: {error_msg}"
                        )
                        mark_proxy_failed(proxy_cfg)
                        continue
                    elif any(
                        keyword in error_msg.lower()
                        for keyword in ["ssl certificate", "hostname verification", "invalid url"]
                    ):
                        logger.warning(f"Фатальная ошибка при скачивании {url}: {error_msg}")
                        return None, True, False  # Фатальная ошибка
                    else:
                        logger.warning(
                            f"Ошибка при скачивании {url} (попытка {proxy_attempt + 1}): {error_msg}"
                        )
                        if proxy_attempt == max_proxy_attempts:  # Последняя попытка
                            return None, False, False  # Временная ошибка
                        continue

            # Создаем временный файл и сохраняем контент
            temp_fd, temp_path = tempfile.mkstemp(suffix=ext)
            try:
                with os.fdopen(temp_fd, "wb") as f:
                    f.write(content)

                logger.debug(f"Успешно скачан файл {url} ({len(content)} bytes) через urllib")
                # Сбрасываем счетчик неудач для этого URL при успешном скачивании
                if url_hash in download_media_to_temp._failed_urls:
                    del download_media_to_temp._failed_urls[url_hash]
                return temp_path, False, False  # Успех

            except Exception as file_error:
                # Удаляем поврежденный файл
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                logger.error(f"Ошибка при сохранении файла {url}: {file_error}")
                continue

        except Exception as e:
            logger.warning(
                f"Неожиданная ошибка при скачивании {url} (попытка {proxy_attempt + 1}): {e}"
            )
            if proxy_attempt == max_proxy_attempts:  # Последняя попытка
                return None, False, False  # Временная ошибка
            continue

    # Увеличиваем счетчик неудач для этого URL
    download_media_to_temp._failed_urls[url_hash] = (
        download_media_to_temp._failed_urls.get(url_hash, 0) + 1
    )
    logger.warning(
        f"Не удалось скачать {url} после {max_proxy_attempts + 1} попыток (неудач: {download_media_to_temp._failed_urls[url_hash]})"
    )
    return None, False, False  # Временная ошибка


async def send_stories_to_user(
    username: str,
    tg_id: int,
    user: User,
    stories: list[dict[str, Any]],
    redis_client,
    user_map: dict[int, User],
) -> bool:
    """
    Отправляет истории одному конкретному пользователю
    Возвращает True если было отправлено хотя бы одно сообщение
    """
    # Периодическая очистка кэша перед обработкой пользователя
    try:
        purge_story_cache_if_needed()
    except Exception:
        pass

    redis_key_user = f"stories:sent:{tg_id}"
    logger.debug(
        f"[{username}] Checking sent stories for user {tg_id} using key '{redis_key_user}'"
    )

    # отфильтровываем те, что пользователю ещё не слались
    unsent_stories_for_user = []
    for s_new in stories:
        is_member = await redis_client.sismember(redis_key_user, s_new["id"])
        logger.debug(
            f"[{username}] Story {s_new['id']} for user {tg_id}: is_member in '{redis_key_user}' = {is_member}"
        )
        if not is_member:
            unsent_stories_for_user.append(s_new)

    logger.debug(
        f"[{username}] Unsent stories for user {tg_id} (not in '{redis_key_user}'): {[s['id'] for s in unsent_stories_for_user]}"
    )

    if not unsent_stories_for_user:
        logger.debug(f"[{username}] No new stories to send to user {tg_id}")
        return False

    # Pre-filter stories and determine total number of groups
    processable_stories = []
    for story_to_check in unsent_stories_for_user:
        source_url_check = story_to_check.get("source")
        media_type_check = story_to_check.get("media_type")
        if (
            not source_url_check
            or not isinstance(source_url_check, str)
            or not source_url_check.startswith(("http://", "https://"))
        ):
            logger.warning(
                f"[{username}] User {tg_id}: Invalid or missing source URL for story ID {story_to_check.get('id')} during pre-filter: '{source_url_check}'. Skipping this story for group processing."
            )
            continue
        if media_type_check not in ["image", "video"]:
            logger.warning(
                f"[{username}] User {tg_id}: Unknown media_type '{media_type_check}' for story ID {story_to_check.get('id')} during pre-filter. Source: {source_url_check}. Skipping this story for group processing."
            )
            continue
        processable_stories.append(story_to_check)

    if not processable_stories:
        logger.debug(
            f"[{username}] User {tg_id}: No processable stories after pre-filtering. Original unsent: {len(unsent_stories_for_user)}"
        )
        return False

    num_total_groups = (len(processable_stories) + 9) // 10

    # Уведомляем Telegram-юзера
    logger.info(
        f"Отправка {len(processable_stories)} сторис пользователю {tg_id} для Instagram-аккаунта {username} в {num_total_groups} группе(ах)"
    )
    # Группы файлов (локальные/по file_id) с метаданными для сопоставления
    media_groups_with_meta = []  # [(List[InputMedia], caption, List[Dict])]
    current_media_group = None
    current_media_group_meta = []  # [{'source_url': str, 'media_type': str, 'used': 'file_id'|'file_path'}]
    media_count_in_current_group = 0
    temp_files = []  # Для хранения временных файлов для удаления
    successfully_processed_stories = []  # Отслеживаем успешно обработанные истории
    skipped_large_files = 0  # Счётчик пропущенных больших файлов

    # НОВОЕ: Группы для URL-файлов (без метаданных, Telegram сам тянет по URL)
    url_media_groups = []
    current_url_media_group = None
    url_media_count_in_current_group = 0

    # Redis ключ для проблемных историй (404, 403 и другие фатальные ошибки)
    redis_key_failed = f"stories:failed:{tg_id}"

    # ИСПРАВЛЕНО: Ограничиваем количество файлов для скачивания чтобы избежать долгих операций
    max_downloads_per_user = int(os.getenv("MAX_DOWNLOADS_PER_USER", "5"))
    download_count = 0

    # НОВОЕ: Настройки для URL медиагрупп
    max_url_media_per_group = int(
        os.getenv("MAX_URL_MEDIA_PER_GROUP", "10")
    )  # Макс файлов в URL медиагруппе
    combine_url_media_types = (
        os.getenv("COMBINE_URL_MEDIA_TYPES", "true").lower() == "true"
    )  # Смешивать ли фото и видео в URL группах
    validate_urls = (
        os.getenv("VALIDATE_URLS_BEFORE_SEND", "true").lower() == "true"
    )  # Валидировать ли URL перед отправкой

    """
    Новые переменные окружения для URL медиагрупп:

    MAX_URL_MEDIA_PER_GROUP (по умолчанию: 10) - максимальное количество файлов в одной URL медиагруппе
    COMBINE_URL_MEDIA_TYPES (по умолчанию: true) - разрешать ли смешивать фото и видео в одной URL медиагруппе
    MAX_DOWNLOADS_PER_USER (по умолчанию: 5) - максимальное количество файлов для скачивания на одного пользователя
    VALIDATE_URLS_BEFORE_SEND (по умолчанию: true) - проверять ли URL на валидность перед добавлением в медиагруппы

    Как это работает:
    - Файлы, которые не могут быть скачаны (лимит достигнут или файл слишком большой),
      группируются в URL медиагруппы по MAX_URL_MEDIA_PER_GROUP файлов
    - Если включена валидация (VALIDATE_URLS_BEFORE_SEND=true), невалидные URL пропускаются
    - Это предотвращает спам отдельными сообщениями с URL-ами и ошибки "файлы повреждены"
    - Все URL медиагруппы отправляются после обычных медиагрупп с скачанными файлами
    """

    for story_index, story in enumerate(processable_stories):
        story_id = story.get("id")

        # Проверяем, не была ли эта история помечена как проблемная ранее
        is_failed = await redis_client.sismember(redis_key_failed, story_id)
        if is_failed:
            logger.debug(
                f"[{username}] User {tg_id}: Story {story_id} помечена как проблемная, пропускаем"
            )
            continue

        logger.debug(
            f"[{username}] User {tg_id}: Processing story #{story_index + 1}/{len(processable_stories)}. Story ID: {story_id}, Type: {story.get('media_type')}, Source: {story.get('source')}"
        )
        source_url = story.get("source")
        media_type = story.get("media_type")

        # НОВОЕ: Если превышен лимит скачиваний, добавляем в URL медиагруппу
        if download_count >= max_downloads_per_user:
            logger.info(
                f"[{username}] User {tg_id}: Достигнут лимит скачиваний ({max_downloads_per_user}), проверяем URL для story {story_id}"
            )

            # Проверяем валидность URL перед добавлением в медиагруппу (если включена валидация)
            # if validate_urls:
            #     is_valid_url = await validate_url_for_telegram(source_url, media_type)
            #     if not is_valid_url:
            #         logger.warning(f"[{username}] User {tg_id}: Невалидный URL для story {story_id}: {source_url}")
            #         # Пропускаем невалидные URL полностью
            #         continue

            # Создаем новую URL медиагруппу если нужно
            if current_url_media_group is None:
                current_url_media_group = MediaGroupBuilder(
                    caption=f"Stories from {username} (URLs)"
                )
                url_media_count_in_current_group = 0

            # Добавляем файл в URL медиагруппу
            try:
                if media_type == "image":
                    current_url_media_group.add_photo(media=source_url)
                elif media_type == "video":
                    current_url_media_group.add_video(media=source_url)

                url_media_count_in_current_group += 1
                successfully_processed_stories.append(story)
                skipped_large_files += 1
                logger.debug(
                    f"[{username}] User {tg_id}: URL успешно добавлен в медиагруппу: {source_url}"
                )

                # Если достигли лимита файлов в URL медиагруппе, сохраняем группу
                if url_media_count_in_current_group >= max_url_media_per_group:
                    url_media_groups.append(current_url_media_group.build())
                    logger.debug(
                        f"[{username}] User {tg_id}: URL медиагруппа заполнена ({url_media_count_in_current_group} файлов), сохраняем"
                    )
                    current_url_media_group = None
                    url_media_count_in_current_group = 0

            except Exception as e:
                logger.warning(
                    f"[{username}] User {tg_id}: Не удалось добавить URL {source_url} в медиагруппу: {e}"
                )
                # Fallback: отправляем индивидуально
                try:
                    await asyncio.wait_for(
                        bot.send_photo(chat_id=tg_id, photo=source_url),
                        timeout=float(os.getenv("TELEGRAM_REQUEST_TIMEOUT", "30")),
                    )
                    successfully_processed_stories.append(story)
                    skipped_large_files += 1
                except Exception as e2:
                    logger.warning(
                        f"[{username}] Не удалось отправить ссылку на историю {story_id}: {e2}"
                    )
                continue

        # Попытка взять файл из дискового кэша
        file_path = None
        if STORY_CACHE_ENABLED:
            cached_path = build_story_cache_path(source_url, media_type)
            if os.path.exists(cached_path) and is_story_cache_valid(cached_path):
                file_path = cached_path
                logger.debug(f"[{username}] Cache hit for story {story_id}: {cached_path}")

        # Сначала пробуем найти ранее загруженный в Telegram file_id по URL
        fileid_key = f"stories:fileid:{media_type}:{source_url}"
        try:
            existing_fid = await redis_client.get(fileid_key)
        except Exception:
            existing_fid = None

        if existing_fid:
            if current_media_group is None:
                caption_text = ""
                if num_total_groups == 1:
                    caption_text = f"New Instagram stories for user {username}"
                else:
                    caption_text = f"New Instagram stories for user {username} (part {len(media_groups_with_meta) + 1})"
                current_media_group = MediaGroupBuilder(caption=caption_text)
                current_media_group_meta = []
                media_count_in_current_group = 0
            if media_type == "image":
                current_media_group.add_photo(media=existing_fid)
            else:
                current_media_group.add_video(media=existing_fid)
            current_media_group_meta.append(
                {"source_url": source_url, "media_type": media_type, "used": "file_id"}
            )
            media_count_in_current_group += 1
            successfully_processed_stories.append(story)
            # Переходим к следующей истории
            # Если достигли лимита, закрываем группу ниже по общему условию
            if media_count_in_current_group >= 10:
                caption_for_log = current_media_group.caption
                media_groups_with_meta.append(
                    (current_media_group.build(), caption_for_log, current_media_group_meta)
                )
                caption_text = ""
                if num_total_groups == 1:
                    caption_text = f"New Instagram story for {username}"
                else:
                    caption_text = f"New Instagram story for {username} (part {len(media_groups_with_meta) + 1})"
                current_media_group = MediaGroupBuilder(caption=caption_text)
                current_media_group_meta = []
                media_count_in_current_group = 0
            continue

        # Сначала пробуем скачать через новую функцию с приоритетом Instagram CDN
        content_bytes, status_code, error_msg = (None, None, None)
        if not file_path:
            content_bytes, status_code, error_msg = download_media_with_priority_cdn(
                source_url, media_type
            )
        is_fatal_error = False
        is_too_large = False
        if not file_path and content_bytes is not None and status_code == 200:
            if STORY_CACHE_ENABLED:
                # Пишем сразу в кэш и используем его
                cache_path = build_story_cache_path(source_url, media_type)
                try:
                    ensure_story_cache_dir()
                    with open(cache_path, "wb") as cf:
                        cf.write(content_bytes)
                    file_path = cache_path
                    logger.debug(f"[{username}] Cached story {story_id} at {cache_path}")
                except Exception as e:
                    logger.warning(
                        f"[{username}] Не удалось записать кэш для story {story_id}: {e}"
                    )
            if not file_path:
                ext = ".jpg" if media_type == "image" else ".mp4"
                with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as temp_file:
                    temp_file.write(content_bytes)
                    file_path = temp_file.name
        else:
            # Если не удалось скачать, используем старую функцию для fallback
            file_path, is_fatal_error, is_too_large = await download_media_to_temp(
                source_url, media_type
            )
        if not file_path:
            if is_too_large:
                logger.info(
                    f"[{username}] User {tg_id}: Файл story {story_id} слишком большой для медиагруппы, проверяем URL"
                )

                # Проверяем валидность URL перед добавлением в медиагруппу (если включена валидация)
                if validate_urls:
                    is_valid_url = await validate_url_for_telegram(source_url, media_type)
                    if not is_valid_url:
                        logger.warning(
                            f"[{username}] User {tg_id}: Невалидный URL для большого файла story {story_id}: {source_url}"
                        )
                        # Пропускаем невалидные URL полностью
                        continue

                # Создаем новую URL медиагруппу если нужно
                if current_url_media_group is None:
                    current_url_media_group = MediaGroupBuilder(
                        caption=f"Large stories from {username} (URLs)"
                    )
                    url_media_count_in_current_group = 0

                # Добавляем файл в URL медиагруппу
                try:
                    if media_type == "image":
                        current_url_media_group.add_photo(media=source_url)
                    elif media_type == "video":
                        current_url_media_group.add_video(media=source_url)

                    url_media_count_in_current_group += 1
                    successfully_processed_stories.append(story)
                    skipped_large_files += 1
                    logger.debug(
                        f"[{username}] User {tg_id}: Большой URL успешно добавлен в медиагруппу: {source_url}"
                    )

                    # Если достигли лимита файлов в URL медиагруппе, сохраняем группу
                    if url_media_count_in_current_group >= max_url_media_per_group:
                        url_media_groups.append(current_url_media_group.build())
                        logger.debug(
                            f"[{username}] User {tg_id}: URL медиагруппа для больших файлов заполнена ({url_media_count_in_current_group} файлов), сохраняем"
                        )
                        current_url_media_group = None
                        url_media_count_in_current_group = 0

                except Exception as e:
                    logger.warning(
                        f"[{username}] User {tg_id}: Не удалось добавить большой URL {source_url} в медиагруппу: {e}"
                    )
                    # Fallback: отправляем индивидуально
                    try:
                        await asyncio.wait_for(
                            bot.send_photo(chat_id=tg_id, photo=source_url),
                            timeout=float(os.getenv("TELEGRAM_REQUEST_TIMEOUT", "30")),
                        )
                        successfully_processed_stories.append(story)
                        skipped_large_files += 1
                    except Exception as e2:
                        logger.warning(
                            f"[{username}] Не удалось отправить ссылку на большую историю {story_id}: {e2}"
                        )

                continue
            elif is_fatal_error:
                logger.warning(
                    f"[{username}] User {tg_id}: Фатальная ошибка при скачивании story {story_id}, помечаем как проблемную"
                )
                # Помечаем историю как проблемную чтобы не пытаться скачать снова
                await redis_client.sadd(redis_key_failed, story_id)
                # Устанавливаем TTL для проблемных историй (например, 7 дней)
                await redis_client.expire(redis_key_failed, 7 * 24 * 3600)
            else:
                logger.warning(
                    f"[{username}] User {tg_id}: Временная ошибка при скачивании story {story_id}, попробуем позже"
                )
            continue

        download_count += 1  # Увеличиваем счетчик успешных скачиваний
        # Добавляем во временные для последующего удаления только если это не кэш
        if not (
            STORY_CACHE_ENABLED
            and os.path.abspath(file_path).startswith(os.path.abspath(STORY_CACHE_DIR))
        ):
            temp_files.append(file_path)
        filename = os.path.basename(file_path)

        # Используем файловый дескриптор вместо загрузки в память
        input_file = FSInputFile(file_path, filename=filename)
        if current_media_group is None:
            caption_text = ""
            if num_total_groups == 1:
                caption_text = f"New Instagram stories for user {username}"
            else:
                caption_text = f"New Instagram stories for user {username} (part {len(media_groups_with_meta) + 1})"
            current_media_group = MediaGroupBuilder(caption=caption_text)
            current_media_group_meta = []
            media_count_in_current_group = 0
        added_to_group = False
        try:
            if media_type == "image":
                current_media_group.add_photo(media=input_file)
                media_count_in_current_group += 1
                added_to_group = True
                successfully_processed_stories.append(story)  # Добавляем в успешно обработанные
            elif media_type == "video":
                current_media_group.add_video(media=input_file)
                media_count_in_current_group += 1
                added_to_group = True
                successfully_processed_stories.append(story)  # Добавляем в успешно обработанные
        except Exception as e:
            logger.warning(f"[{username}] User {tg_id}: Не удалось добавить файл в группу: {e}")
        if added_to_group:
            current_media_group_meta.append(
                {
                    "source_url": source_url,
                    "media_type": media_type,
                    "used": "file_path",
                    "path": file_path,
                }
            )
        # Если достигли лимита, сохраняем группу и начинаем новую, но НЕ добавляем текущий файл снова!
        if media_count_in_current_group >= 10:
            caption_for_log = current_media_group.caption
            media_groups_with_meta.append(
                (current_media_group.build(), caption_for_log, current_media_group_meta)
            )
            caption_text = ""
            if num_total_groups == 1:
                caption_text = f"New Instagram story for {username}"
            else:
                caption_text = (
                    f"New Instagram story for {username} (part {len(media_groups_with_meta) + 1})"
                )
            current_media_group = MediaGroupBuilder(caption=caption_text)
            current_media_group_meta = []
            media_count_in_current_group = 0

    # После цикла, если в группе что-то осталось, отправляем её
    if current_media_group is not None and media_count_in_current_group > 0:
        caption_for_log = current_media_group.caption
        media_groups_with_meta.append(
            (current_media_group.build(), caption_for_log, current_media_group_meta)
        )

    # НОВОЕ: Добавляем оставшуюся URL медиагруппу
    if current_url_media_group is not None and url_media_count_in_current_group > 0:
        # Если в группе только один файл, можно отправить его отдельно (опционально)
        single_url_as_group = os.getenv("SINGLE_URL_AS_GROUP", "true").lower() == "true"
        if url_media_count_in_current_group == 1 and not single_url_as_group:
            # Отправляем единственный файл отдельно, но это требует дополнительной логики
            # Пока оставляем как медиагруппу для консистентности
            logger.debug(
                f"[{username}] Единственный URL файл отправляется как медиагруппа для консистентности"
            )
        url_media_groups.append(current_url_media_group.build())

    # Объединяем все медиагруппы (скачанные файлы + URL файлы)
    # Для групп с файлами сохраняем также метаданные
    all_media_groups = [
        (media, caption, meta) for (media, caption, meta) in media_groups_with_meta
    ] + [(url_media, "URL Stories", None) for url_media in url_media_groups]

    if not all_media_groups:
        logger.warning(
            f"[{username}] No media groups to send for user {tg_id} after processing stories. Original unsent: {len(unsent_stories_for_user)}, Processable: {len(processable_stories)}"
        )
        # Удаляем временные файлы
        for f in temp_files:
            try:
                os.remove(f)
            except Exception:
                pass
        return False

    sent_to_user = False
    for i, (media_to_send, group_caption, group_meta) in enumerate(all_media_groups):
        max_retries = 3
        retry_count = 0

        while retry_count < max_retries:
            try:
                # Случайная задержка перед каждой отправкой медиагруппы
                if retry_count > 0:
                    # Увеличиваем задержку при повторах (экспоненциальная задержка)
                    retry_delay = random.uniform(2.0, 5.0) * (retry_count + 1)
                    logger.info(
                        f"[{username}] Повтор {retry_count + 1}/{max_retries} отправки медиагруппы {i + 1} через {retry_delay:.1f}s"
                    )
                    await asyncio.sleep(retry_delay)
                else:
                    # Базовая случайная задержка
                    base_delay = random.uniform(0.5, 1.5)
                    await asyncio.sleep(base_delay)

                # Логируем детали медиагруппы перед отправкой
                media_details = []
                for media_item in media_to_send:
                    if hasattr(media_item, "media"):
                        if isinstance(media_item.media, str) and media_item.media.startswith(
                            "http"
                        ):
                            media_details.append(f"URL({media_item.media[:50]}...)")
                        else:
                            media_details.append(f"File({type(media_item.media).__name__})")
                    else:
                        media_details.append(f"Unknown({type(media_item)})")

                logger.debug(f"[{username}] Отправляем медиагруппу {i + 1}: {media_details}")

                result_messages = await asyncio.wait_for(
                    bot.send_media_group(chat_id=tg_id, media=media_to_send),
                    timeout=float(os.getenv("TELEGRAM_REQUEST_TIMEOUT", "30")),
                )
                # Если есть метаданные — сохраним file_id для элементов, отправленных с диска
                try:
                    if group_meta is not None:
                        for meta_item, msg in zip(group_meta, result_messages, strict=False):
                            if meta_item.get("used") != "file_path":
                                continue
                            source_url_save = meta_item.get("source_url")
                            mtype = meta_item.get("media_type")
                            if not source_url_save or not mtype:
                                continue
                            if getattr(msg, "photo", None):
                                fid = msg.photo[-1].file_id
                            elif getattr(msg, "video", None):
                                fid = msg.video.file_id
                            else:
                                continue
                            key = f"stories:fileid:{mtype}:{source_url_save}"
                            try:
                                await redis_client.setex(key, TG_FILE_ID_TTL_SECONDS, fid)
                            except Exception:
                                pass
                except Exception:
                    pass
                logger.info(
                    f"[{username}] Successfully sent media group {i + 1}/{len(all_media_groups)} for user {tg_id} with caption '{group_caption}'"
                )
                sent_to_user = True
                break  # Успешно отправлено, выходим из цикла повторов

            except Exception as e:
                error_message = str(e)

                # Проверяем ошибки блокировки/деактивации пользователя
                if any(
                    keyword in error_message
                    for keyword in [
                        "USER_IS_BLOCKED",
                        "chat not found",
                        "user is deactivated",
                        "User is deactivated",
                        "bot was blocked by the user",
                        "Forbidden: bot was blocked",
                        "Forbidden: user is deactivated",
                        "Forbidden: failed to send message",
                    ]
                ):
                    logger.warning(
                        f"User {tg_id} blocked/deactivated the bot during media group send. Updating status in DB. Error: {error_message}"
                    )
                    await handle_bot_blocked_error(tg_id, e)
                    return sent_to_user  # Выходим полностью
                elif "Request Entity Too Large" in error_message:
                    logger.warning(
                        f"[{username}] Media group {i + 1} слишком большая для Telegram, пропускаем"
                    )
                    break  # Не повторяем при этой ошибке
                elif "Bad Request: failed to get HTTP URL content" in error_message:
                    logger.warning(
                        f"[{username}] Telegram не может загрузить URL файлы в медиагруппе {i + 1}"
                    )
                    # Логируем все URL из проблемной медиагруппы
                    problematic_urls = []
                    for media_item in media_to_send:
                        if (
                            hasattr(media_item, "media")
                            and isinstance(media_item.media, str)
                            and media_item.media.startswith("http")
                        ):
                            problematic_urls.append(media_item.media)
                    logger.warning(
                        f"[{username}] Проблемные URL в медиагруппе {i + 1}: {problematic_urls}"
                    )
                    break  # Не повторяем при этой ошибке
                elif "Bad Request: wrong type of the web page content" in error_message:
                    logger.warning(f"[{username}] Неверный тип контента в URL медиагруппе {i + 1}")
                    # Логируем все URL из проблемной медиагруппы
                    problematic_urls = []
                    for media_item in media_to_send:
                        if (
                            hasattr(media_item, "media")
                            and isinstance(media_item.media, str)
                            and media_item.media.startswith("http")
                        ):
                            problematic_urls.append(media_item.media)
                    logger.warning(
                        f"[{username}] URL с неверным типом контента в медиагруппе {i + 1}: {problematic_urls}"
                    )
                    break  # Не повторяем при этой ошибке
                elif "429" in error_message or "Too Many Requests" in error_message:
                    retry_count += 1
                    if retry_count < max_retries:
                        delay_429 = (
                            random.uniform(5.0, 10.0) * retry_count
                        )  # Увеличенная задержка для 429
                        logger.warning(
                            f"[{username}] Rate limit (429) при отправке медиагруппы {i + 1}, повтор через {delay_429:.1f}s (попытка {retry_count}/{max_retries})"
                        )
                        await asyncio.sleep(delay_429)
                        continue
                    else:
                        logger.error(
                            f"[{username}] Превышен лимит повторов для медиагруппы {i + 1} из-за rate limit"
                        )
                        break
                elif "Bad Request" in error_message and "failed to send message" in error_message:
                    logger.warning(
                        f"[{username}] Проблема с медиафайлами в группе {i + 1}, возможно файлы повреждены"
                    )
                    break  # Не повторяем при этой ошибке
                else:
                    retry_count += 1
                    if retry_count < max_retries:
                        logger.error(
                            f"[{username}] Error sending media group {i + 1}/{len(all_media_groups)} to user {tg_id} (попытка {retry_count}/{max_retries}): {error_message}"
                        )
                        continue
                    else:
                        logger.error(
                            f"[{username}] Окончательная ошибка отправки медиагруппы {i + 1} после {max_retries} попыток: {error_message}"
                        )
                        break

    # Удаляем временные файлы после отправки (кэш не трогаем)
    for f in temp_files:
        try:
            if not (
                STORY_CACHE_ENABLED
                and os.path.abspath(f).startswith(os.path.abspath(STORY_CACHE_DIR))
            ):
                os.remove(f)
        except Exception:
            pass

    # Логируем статистику больших файлов и URL медиагрупп
    if skipped_large_files > 0:
        logger.info(f"[{username}] {skipped_large_files} файлов отправлено через URL медиагруппы.")

    if url_media_groups:
        logger.info(
            f"[{username}] Создано {len(url_media_groups)} URL медиагрупп для пользователя {tg_id}."
        )

    # Mark only successfully processed stories as sent
    sent_story_ids_count = 0
    for story in successfully_processed_stories:  # Помечаем только успешно обработанные истории
        added_to_sent = await redis_client.sadd(redis_key_user, story["id"])
        if added_to_sent:
            sent_story_ids_count += 1
        logger.debug(
            f"Story {story['id']} marked as sent in Redis for user {tg_id} (key: '{redis_key_user}'). Added: {added_to_sent}"
        )

    # Отдельно помечаем истории с фатальными ошибками (404, 403) чтобы не пытаться их скачать снова
    failed_stories_count = len(processable_stories) - len(successfully_processed_stories)
    if failed_stories_count > 0:
        logger.info(
            f"[{username}] {failed_stories_count} историй пропущено из-за ошибок скачивания (будут повторно обработаны при следующей проверке)"
        )

    logger.info(
        f"[{username}] Marked {sent_story_ids_count} stories as sent in Redis for user {tg_id}"
    )

    return sent_to_user


async def get_story_by_schedule_from_storyviewer(users_with_notify: list[User]) -> dict[str, Any]:
    """
    Получает истории через storyviewer для всех пользователей из users_with_notify,
    хранит все story_id в Redis и рассылку ведёт только новых.
    Возвращает словарь с результатами операции.
    """
    logger.info("Начато получение историй по расписанию (Redis-only)")
    processed_usernames_count = 0
    unique_telegram_ids_notified = (
        set()
    )  # To store unique tg_ids to which notifications were sent/attempted
    unique_new_story_ids = set()  # Новый set для уникальных новых story_id

    # 1) Настраиваем Redis-клиент
    redis_password = os.getenv("REDIS_PASSWORD")
    redis_url = f"redis://:{redis_password}@{os.getenv('REDIS_URL', 'localhost')}:{os.getenv('REDIS_PORT', '6379')}/{os.getenv('REDIS_DB', '0')}"
    redis_client = aioredis.from_url(redis_url, encoding="utf-8", decode_responses=True)

    try:
        # 2) Берём только переданных пользователей
        users: list[User] = users_with_notify
        user_map = {u.telegram_id: u for u in users if u.telegram_id}

        # 3) Берём все уникальные target‐usernames
        all_usernames: set[str] = {
            name.strip()
            for u in users
            for name in (u.searched_username or "").split(";")
            if name.strip()
        }
        logger.debug(f"Будем проверять {len(all_usernames)} username'ов")
        processed_usernames_count = len(all_usernames)  # Initialize count here

        # НОВОЕ: Настройки параллелизма для API запросов
        max_concurrent_api_requests = int(os.getenv("MAX_CONCURRENT_API_REQUESTS", "3"))
        api_request_delay = float(os.getenv("API_REQUEST_DELAY", "1.0"))
        api_semaphore = asyncio.Semaphore(max_concurrent_api_requests)

        logger.info(
            f"🚀 Параллельная обработка {len(all_usernames)} Instagram аккаунтов (макс. {max_concurrent_api_requests} одновременно)"
        )

        async def process_single_username(username: str) -> dict[str, Any]:
            """Параллельная обработка одного Instagram аккаунта"""
            async with api_semaphore:
                try:
                    # Задержка между API запросами
                    await asyncio.sleep(api_request_delay)

                    logger.debug(f"🔍 Получение историй для {username}")

                    # НОВОЕ: Комбинированный подход получения историй с приоритетом прямого Instagram API
                    content: dict[str, Any] = None

                    # Первый способ: прямой Instagram API (основной - через официальные Instagram endpoints)
                    # try:
                    #     content = await get_instagram_stories_direct(username)
                    #     if content and content.get("stories") is not None:
                    #         logger.debug(f"[{username}] ✅ Истории получены через прямой Instagram API (основной)")
                    #     else:
                    #         logger.debug(f"[{username}] Прямой Instagram API не дал результата, пробуем fallback способы")
                    #         content = None
                    # except Exception as e:
                    #     logger.warning(f"[{username}] ❌ Ошибка прямого Instagram API: {e}")
                    #     content = None

                    # Второй способ: fallback через cloudscraper (если прямой API не работает)
                    # if not content:
                    try:
                        content = await req_to_storyviewer_cloudscraper(username)
                        if content and content.get("stories") is not None:
                            logger.debug(
                                f"[{username}] ✅ Истории получены через cloudscraper (fallback)"
                            )
                        else:
                            content = None
                    except Exception as e:
                        logger.warning(f"[{username}] ❌ Ошибка cloudscraper (fallback): {e}")
                        content = None

                    # Третий способ: fallback через storynavigation.com
                    if not content:
                        try:
                            content = await get_stories_with_fallback(username)
                            if content and content.get("stories") is not None:
                                logger.info(
                                    f"[{username}] ✅ Истории получены через storynavigation.com (последний fallback)"
                                )
                            else:
                                content = None
                        except Exception as e:
                            logger.warning(
                                f"[{username}] ❌ Ошибка storynavigation.com (последний fallback): {e}"
                            )
                            content = None

                    # Проверяем результат
                    if not content:
                        logger.debug(
                            f"📭 У «{username}» нет историй (все способы не дали результата)"
                        )
                        return {
                            "username": username,
                            "stories": [],
                            "new_stories": [],
                            "subscribers": [],
                        }

                    stories = content.get("stories", [])
                    if not stories:
                        # Двойная проверка: если первый источник вернул 0 историй,
                        # подстраховываемся запросом к storyviewer (cloudscraper)
                        logger.info(
                            f"[{username}] Story list пуст. Делаем подстраховку через storyviewer.com"
                        )
                        try:
                            sv_content = await req_to_storyviewer_cloudscraper(username)
                            if sv_content and sv_content.get("stories"):
                                content = sv_content
                                stories = sv_content.get("stories", [])
                                logger.info(
                                    f"[{username}] Подтверждено через storyviewer: найдено {len(stories)} историй"
                                )
                            else:
                                logger.debug(
                                    f"📭 У «{username}» нет историй (подтверждено storyviewer)"
                                )
                                return {
                                    "username": username,
                                    "stories": [],
                                    "new_stories": [],
                                    "subscribers": [],
                                }
                        except Exception as e:
                            logger.warning(
                                f"[{username}] Ошибка подстраховочного запроса к storyviewer: {e}"
                            )
                            return {
                                "username": username,
                                "stories": [],
                                "new_stories": [],
                                "subscribers": [],
                            }

                    # Получаем подписчиков
                    subscriber_ids = await select_selected_username(username)
                    logger.debug(f"У «{username}» {len(subscriber_ids)} подписчиков")

                    # Фильтруем по-настоящему новые для хотя бы одного подписчика
                    new_story_ids = set()
                    new_stories = []
                    for story in stories:
                        story_id = story["id"]
                        is_new_for_someone = False
                        for tg_id in subscriber_ids:
                            redis_key_user = f"stories:sent:{tg_id}"
                            is_member = await redis_client.sismember(redis_key_user, story_id)
                            if not is_member:
                                is_new_for_someone = True
                                break

                        if is_new_for_someone:
                            new_story_ids.add(story_id)
                            new_stories.append(story)
                            unique_new_story_ids.add(story_id)

                    logger.debug(f"[{username}] Новых историй для рассылки: {len(new_stories)}")

                    return {
                        "username": username,
                        "stories": stories,
                        "new_stories": new_stories,
                        "subscribers": subscriber_ids,
                        "success": True,
                    }

                except HTTPException as he:
                    logger.error(f"[{username}] HTTPException: {he.detail}")
                    return {
                        "username": username,
                        "stories": [],
                        "new_stories": [],
                        "subscribers": [],
                        "error": str(he.detail),
                    }
                except Exception as e:
                    logger.error(f"[{username}] Ошибка обработки: {e}")
                    return {
                        "username": username,
                        "stories": [],
                        "new_stories": [],
                        "subscribers": [],
                        "error": str(e),
                    }
                finally:
                    await cleanup_temp_files()

        # Настройки для Telegram рассылки (уменьшенные для избежания 429 ошибок)
        max_concurrent_sends = int(os.getenv("MAX_CONCURRENT_SENDS", "2"))  # Уменьшено с 10 до 2
        min_delay = float(os.getenv("MIN_SEND_DELAY", "1.0"))  # Минимальная задержка
        max_delay = float(os.getenv("MAX_SEND_DELAY", "3.0"))  # Максимальная задержка

        # НОВОЕ: Запускаем API запросы и обрабатываем результаты по мере поступления
        logger.info("🚀 Запуск параллельных API запросов к Instagram с мгновенной рассылкой...")
        api_start_time = asyncio.get_event_loop().time()

        # Создаем задачи для всех пользователей
        tasks = [process_single_username(username) for username in all_usernames]

        # Обрабатываем результаты по мере их поступления
        processed_count = 0
        for task in asyncio.as_completed(tasks):
            try:
                result = await task
                processed_count += 1

                if isinstance(result, Exception):
                    logger.error(f"❌ Ошибка в задаче API: {result}")
                    continue

                if not result.get("success") or not result.get("new_stories"):
                    logger.debug(
                        f"[{result.get('username', 'unknown')}] Нет новых историй для рассылки"
                    )
                    continue

                username = result["username"]
                stories = result["stories"]
                new_stories = result["new_stories"]
                subscriber_ids = result["subscribers"]

                # Фильтруем активных пользователей с включенными уведомлениями
                active_subscribers = []
                for tg_id in subscriber_ids:
                    user = user_map.get(tg_id)
                    if user and user.notify:
                        active_subscribers.append((tg_id, user))

                if not active_subscribers:
                    logger.debug(
                        f"[{username}] Нет активных подписчиков с включенными уведомлениями"
                    )
                    continue

                logger.info(
                    f"[{username}] ⚡ Сразу начинаем рассылку для {len(active_subscribers)} активных подписчиков (обработано {processed_count}/{len(all_usernames)})"
                )

                # Настройка семафора для ограничения одновременных операций Telegram
                telegram_semaphore = asyncio.Semaphore(
                    min(max_concurrent_sends, len(active_subscribers))
                )

                logger.info(
                    f"[{username}] Настройки многопоточности Telegram: max_concurrent={min(max_concurrent_sends, len(active_subscribers))}, delay={min_delay}-{max_delay}s"
                )

                async def send_to_user_with_semaphore(tg_id: int, user: User):
                    async with telegram_semaphore:
                        try:
                            # Случайная задержка для избежания 429 ошибок
                            random_delay = random.uniform(min_delay, max_delay)
                            await asyncio.sleep(random_delay)

                            sent = await send_stories_to_user(
                                username, tg_id, user, new_stories, redis_client, user_map
                            )
                            if sent:
                                unique_telegram_ids_notified.add(tg_id)
                                # trial_notify_attempts уменьшается ОДИН раз в блоке finally ниже
                                # (для всех уникальных уведомлённых), иначе списывалось дважды.
                            return sent
                        except TelegramForbiddenError as e:
                            logger.warning(
                                f"Пользователь {tg_id} заблокировал бота. Пользователь будет помечен как неактивный."
                            )
                            # Используем универсальную функцию для обработки блокировки
                            is_blocked = await handle_bot_blocked_error(tg_id, e)
                            if is_blocked:
                                logger.info(
                                    f"Пользователь {tg_id} успешно помечен как заблокировавший бота"
                                )
                            else:
                                logger.warning(
                                    f"Не удалось обновить статус блокировки для пользователя {tg_id}"
                                )
                            return False  # Считаем отправку неуспешной
                        except Exception as e:
                            error_message = str(e).lower()
                            if (
                                "user_is_blocked" in error_message
                                or "bot was blocked by the user" in error_message
                            ):
                                logger.warning(
                                    f"Пользователь {tg_id} заблокировал бота (обнаружено в общем исключении)"
                                )
                                await handle_bot_blocked_error(tg_id, e)
                                return False
                            elif "429" in error_message or "too many requests" in error_message:
                                logger.warning(
                                    f"Rate limit (429) при отправке пользователю {tg_id}, пропускаем"
                                )
                                return False
                            else:
                                logger.error(
                                    f"[{username}] Непредвиденная ошибка при отправке пользователю {tg_id}: {e}"
                                )
                                return False

                # Запускаем все уведомления параллельно СРАЗУ после получения историй
                notification_tasks = [
                    send_to_user_with_semaphore(tg_id, user) for tg_id, user in active_subscribers
                ]
                notification_results = await asyncio.gather(
                    *notification_tasks, return_exceptions=True
                )

                # Подсчитываем результаты
                successful_sends = sum(1 for result in notification_results if result is True)
                failed_sends = len(notification_results) - successful_sends

                logger.info(
                    f"[{username}] ✅ Рассылка завершена: {successful_sends} успешных, {failed_sends} неудачных из {len(active_subscribers)} пользователей"
                )

            except Exception as e:
                logger.error(f"❌ Ошибка при обработке результата задачи: {e}")

        total_processing_time = asyncio.get_event_loop().time() - api_start_time
        estimated_sequential_time = len(all_usernames) * (
            api_request_delay + 2.0
        )  # +2s на обработку
        speedup_ratio = (
            estimated_sequential_time / total_processing_time if total_processing_time > 0 else 1
        )

        logger.info(
            f"🎉 Вся обработка завершена за {total_processing_time:.2f}s (ускорение в {speedup_ratio:.1f}x) - рассылка происходила параллельно с получением историй!"
        )

        logger.info("Завершена проверка сторис по расписанию")
        result = {
            "success": True,
            "processed_usernames_count": processed_usernames_count,
            "total_new_stories_fetched": len(
                unique_new_story_ids
            ),  # Теперь считаем уникальные story_id
            "unique_telegram_ids_notified_count": len(unique_telegram_ids_notified),
        }
        logger.info(f"Результаты проверки сторис: {result}")
        # Отправка предварительного сообщения первому админу из ADMIN_IDS
        from constants import PRIMARY_ADMIN_ID

        planned_seconds = (
            processed_usernames_count * 15
        )  # примерная оценка: 15 секунд на пользователя
        planned_minutes = planned_seconds // 60
        planned_seconds_rem = planned_seconds % 60
        pre_msg = (
            f"🚀 Старт рассылки!\n"
            f"Планируется уведомить: {len(unique_telegram_ids_notified)} пользователей.\n"
            f"Оценочное время рассылки: {planned_minutes} мин {planned_seconds_rem} сек."
        )
        if PRIMARY_ADMIN_ID:
            try:
                await asyncio.wait_for(
                    bot.send_message(PRIMARY_ADMIN_ID, pre_msg),
                    timeout=float(os.getenv("TELEGRAM_REQUEST_TIMEOUT", "30")),
                )
            except Exception as e:
                logger.error(f"Не удалось отправить предварительное сообщение админу: {e}")
        # Отправка итогового сообщения
        msg = (
            f"✅ Проверка сторис завершена!\n"
            f"Пользователей обработано: {result['processed_usernames_count']}\n"
            f"Новых сторис найдено: {result['total_new_stories_fetched']}\n"
            f"Уникальных уведомленных пользователей: {result['unique_telegram_ids_notified_count']}"
        )
        if PRIMARY_ADMIN_ID:
            try:
                await asyncio.wait_for(
                    bot.send_message(PRIMARY_ADMIN_ID, msg),
                    timeout=float(os.getenv("TELEGRAM_REQUEST_TIMEOUT", "30")),
                )
            except Exception as e:
                logger.error(f"Не удалось отправить сообщение админу: {e}")
        return result

    except Exception:
        logger.exception("Критическая ошибка в get_story_by_schedule_from_storyviewer")
        return {
            "success": False,
            "processed_usernames_count": processed_usernames_count,
            "total_new_stories_fetched": len(
                unique_new_story_ids
            ),  # Теперь считаем уникальные story_id
            "unique_telegram_ids_notified_count": len(
                unique_telegram_ids_notified
            ),  # Return count even on failure
        }

    finally:
        await redis_client.close()
        # Создаем сессию один раз для всех последующих операций
        async with AsyncSession(engine) as session:
            # Обновляем пробные попытки для всех, кому были отправлены уведомления
            # --- исправлено: безопасно обрабатываем строковые значения subscription ---
            def _is_subscription_expired(user):
                return is_subscription_expired(user.subscription)

            trial_users_to_process = [
                user_map[tg_id]
                for tg_id in unique_telegram_ids_notified
                if tg_id in user_map and _is_subscription_expired(user_map[tg_id])
            ]

            if trial_users_to_process:
                logger.info(
                    f"Обработка пробных попыток для {len(trial_users_to_process)} пользователей."
                )
                # Запускаем обработку параллельно
                trial_tasks = [
                    process_trial_attempts_safely(u.telegram_id, u.language_code or "en", session)
                    for u in trial_users_to_process
                ]
                results = await asyncio.gather(*trial_tasks, return_exceptions=True)

                # Логируем ошибки, если они были
                for res in results:
                    if isinstance(res, Exception):
                        logger.error(f"Ошибка при обработке пробной попытки в gather: {res}")

                # Сохраняем декременты trial_notify_attempts: без commit изменения
                # откатываются при выходе из сессии, и попытки никогда не уменьшались.
                await session.commit()


async def update_user_stories_async(user_id: int, resp: dict[str, Any]) -> None:
    """
    Функция принимает user_id (Telegram ID) и ответ от API storyviewer.
    Извлекает идентификаторы историй из ответа и обновляет поле stories_id
    для соответствующего пользователя в базе данных.
    """
    async with AsyncSession(engine) as session:
        # async def do_update(session: AsyncSession):
        user_info = resp.get("user_info")
        if not user_info:
            print("Нет информации о пользователе в ответе.")
            return

        # Находим пользователя по telegram_id
        result = await session.execute(select(User).where(User.telegram_id == user_id))
        user = result.scalars().first()
        if not user:
            print(f"Пользователь с telegram_id {user_id} не найден.")
            return

        # Извлекаем идентификаторы историй из ответа API
        stories = resp.get("stories", [])
        stories = stories or []  # Добавлено: если stories == None, делаем пустой список
        story_ids = [story.get("id") for story in stories if story.get("id")]
        if not story_ids:
            print("Истории не найдены в ответе.")
            return

        # Объединяем идентификаторы в одну строку через ';'
        user.stories_id = ";".join(story_ids)

        await session.commit()
        username = user_info.get("username", "неизвестно")
        print(
            f"Обновлены истории для пользователя telegram_id {user_id}. "
            f"Новые истории для {username}: {story_ids}"
        )

        # Код завершен успешно
        # await do_update(session)
        # except Exception as e:
        #     await session.rollback()
        #     print(f"Ошибка обновления пользователя: {e}")


async def get_searched_username_by_user_id(user_id: int) -> list[str]:
    """
    Получает список искомых username для данного user_id.
    """
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)

        if user and user.searched_username:
            return [u for u in user.searched_username.split(";") if u.strip()]
        return []


async def clear_searched_usernames(user_id: int, username: str):
    """
    Удаляет указанный username из списка searched_username для данного user_id.
    """
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None and user.searched_username:
            usernames = [
                u for u in user.searched_username.split(";") if u.strip() and u.strip() != username
            ]
            user.searched_username = ";".join(usernames) + (";" if usernames else "")
            session.add(user)
            await session.commit()
            logger.info(f"Удалён username '{username}' из searched_username пользователя {user_id}")
            return True
        else:
            logger.warning(
                f"Пользователь {user_id} не найден или список пуст для удаления username '{username}'"
            )
            return False


async def get_trial_notify_attempts(user_id: int) -> int:
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None:
            return user.trial_notify_attempts or 0
        return 0


async def decrement_trial_notify_attempts(user_id: int) -> dict:
    """
    Уменьшает количество пробных попыток уведомлений на 1
    Возвращает словарь с информацией о результате
    """
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None and user.trial_notify_attempts and user.trial_notify_attempts > 0:
            old_attempts = user.trial_notify_attempts
            user.trial_notify_attempts -= 1
            await session.commit()

            return {
                "remaining_attempts": user.trial_notify_attempts,
                "just_expired": user.trial_notify_attempts == 0,
                "user_language": user.language_code or "en",
            }
        return {
            "remaining_attempts": 0,
            "just_expired": False,
            "user_language": user.language_code or "en" if user else "en",
        }


async def reset_trial_notify_attempts(user_id: int, value: int = 3):
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None:
            user.trial_notify_attempts = value
            await session.commit()
            return user.trial_notify_attempts
        return 0


async def process_trial_attempts_safely(
    user_id: int, user_language: str = "en", session: AsyncSession | None = None
):
    """
    Безопасная обработка пробных попыток.
    Принимает существующую сессию или создает новую как fallback.
    """
    if session:
        await _process_trial_attempts_logic(user_id, user_language, session)
    else:
        # Fallback на случай, если сессия не передана (например, для тестов)
        logger.warning(
            f"Создание новой сессии для process_trial_attempts_safely (user: {user_id}). Это не должно происходить в основной рассылке."
        )
        async with AsyncSession(engine) as new_session:
            await _process_trial_attempts_logic(user_id, user_language, new_session)


async def _process_trial_attempts_logic(user_id: int, user_language: str, session: AsyncSession):
    """
    Основная логика уменьшения и проверки пробных попыток.
    """
    try:
        user = await select_user(user_id, session)
        if not user:
            logger.debug(f"Пользователь {user_id} не найден при обработке пробных попыток")
            return

        if user.trial_notify_attempts and user.trial_notify_attempts > 0:
            old_attempts = user.trial_notify_attempts
            user.trial_notify_attempts -= 1

            # Сохраняем новое значение перед коммитом, чтобы избежать lazy load
            remaining_attempts = user.trial_notify_attempts

            logger.info(
                f"Уменьшена пробная попытка для пользователя {user_id}. Осталось: {remaining_attempts}"
            )

            if old_attempts > 0 and remaining_attempts == 0:
                logger.info(
                    f"Пробные попытки для пользователя {user_id} закончились. Отправка уведомления."
                )
                await send_trial_expired_message(user_id, user_language)
        else:
            logger.debug(f"У пользователя {user_id} нет активных пробных попыток.")

    except Exception as e:
        logger.error(
            f"Критическая ошибка в _process_trial_attempts_logic для пользователя {user_id}: {e}",
            exc_info=True,
        )
        # Пробрасываем ошибку, чтобы она была видна в gather
        raise


async def save_payment(
    user_id: int,
    out_sum: str,
    inv_id: str,
    fee: str,
    email: str,
    payment_method: str,
    inc_curr_label: str,
    signature_value: str,
    status: str,
    raw_data: dict,
):
    logger.info(f"Сохранение информации об оплате для InvId={inv_id}")
    async with AsyncSession(engine) as session:
        payment = Payment(
            user_id=user_id,
            out_sum=out_sum,
            inv_id=inv_id,
            fee=fee,
            email=email,
            payment_method=payment_method,
            inc_curr_label=inc_curr_label,
            signature_value=signature_value,
            status=status,
            raw_data=raw_data,
        )
        session.add(payment)
        await session.flush()  # Flush to get the ID before commit
        payment_id = payment.id  # Get the ID while still in session context
        await session.commit()
        return payment_id


async def is_payment_processed(inv_id: str) -> bool:
    """True, если по этому inv_id уже есть успешный платёж (идемпотентность вебхуков)."""
    if not inv_id:
        return False
    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(Payment).where(Payment.inv_id == str(inv_id), Payment.status == "success")
            )
            return result.scalars().first() is not None
        except Exception as e:
            logger.error(f"Ошибка проверки идемпотентности платежа {inv_id}: {e}")
            return False


async def get_subscription_by_country(country_code: str):
    """Получает подписку по коду страны"""
    async with AsyncSession(engine) as session:
        result = await session.execute(
            select(Subscription)
            .where(Subscription.country_code == country_code.upper(), Subscription.active == True)
            .limit(1)  # Добавляем limit для дополнительной защиты
        )
        return result.scalars().first()  # Безопасное получение первой записи


async def get_subscription_by_language(language_code: str):
    """Устаревшая функция для совместимости. Теперь ищет по country_code"""
    async with AsyncSession(engine) as session:
        result = await session.execute(
            select(Subscription)
            .where(Subscription.language_code == language_code.lower(), Subscription.active == True)
            .limit(1)  # Ограничиваем до одной записи
        )
        return result.scalars().first()  # Возвращаем первую найденную запись или None


async def get_all_subscriptions():
    async with AsyncSession(engine) as session:
        result = await session.execute(select(Subscription).where(Subscription.active == True))
        return result.scalars().all()


async def create_subscription(language_code: str, price: str, currency: str, description: str):
    """Устаревшая функция для совместимости"""
    async with AsyncSession(engine) as session:
        stars_amount = convert_price_to_stars(price, currency)
        subscription = Subscription(
            country_code=language_code.upper(),  # Теперь используем как country_code
            language_code=language_code.lower(),
            price=price,
            currency=currency,
            description=description,
            stars_amount=stars_amount,
            active=True,
        )
        session.add(subscription)
        await session.commit()
        return subscription


async def create_country_subscription(
    country_code: str, language_code: str, price: str, currency: str, description: str
):
    """Создает подписку для страны"""
    async with AsyncSession(engine) as session:
        stars_amount = convert_price_to_stars(price, currency)
        subscription = Subscription(
            country_code=country_code.upper(),
            language_code=language_code.lower(),
            price=price,
            currency=currency,
            description=description,
            stars_amount=stars_amount,
            active=True,
        )
        session.add(subscription)
        await session.commit()
        return subscription


async def init_default_subscriptions():
    """Инициализирует базовые подписки, если их нет в базе"""
    async with AsyncSession(engine) as session:
        try:
            # Проверяем, есть ли уже подписки
            result = await session.execute(select(Subscription))
            existing = result.scalars().first()

            if existing is None:
                logger.info("Инициализация базовых подписок...")
                await _create_subscriptions_safe(session)
            else:
                logger.info("Подписки уже существуют в базе данных.")
                # Проверяем, нужно ли обновить существующие подписки для работы с country_code
                await _migrate_existing_subscriptions_safe(session)

        except Exception as e:
            logger.error(f"Ошибка при инициализации подписок: {e}")


async def _create_subscriptions_safe(session):
    """Безопасно создает подписки с учетом возможного отсутствия поля country_code"""
    try:
        # Пытаемся создать подписки с country_code (новая схема)
        country_subscriptions = [
            # Русскоязычные страны
            {
                "country_code": "RU",
                "language_code": "ru",
                "price": "190.00",
                "currency": "RUB",
                "description": "Подписка на StoryCheck",
            },
            {
                "country_code": "BY",
                "language_code": "ru",
                "price": "8.00",
                "currency": "BYN",
                "description": "Подписка на StoryCheck",
            },
            {
                "country_code": "KZ",
                "language_code": "ru",
                "price": "1400.00",
                "currency": "KZT",
                "description": "StoryCheck жазылымы",
            },
            # Европа (EUR)
            {
                "country_code": "DE",
                "language_code": "de",
                "price": "2.99",
                "currency": "EUR",
                "description": "StoryCheck Abonnement",
            },
            {
                "country_code": "FR",
                "language_code": "fr",
                "price": "2.99",
                "currency": "EUR",
                "description": "Abonnement StoryCheck",
            },
            {
                "country_code": "IT",
                "language_code": "it",
                "price": "2.99",
                "currency": "EUR",
                "description": "Abbonamento StoryCheck",
            },
            {
                "country_code": "ES",
                "language_code": "es",
                "price": "2.99",
                "currency": "EUR",
                "description": "Suscripción a StoryCheck",
            },
            {
                "country_code": "FI",
                "language_code": "en",
                "price": "2.99",
                "currency": "EUR",
                "description": "StoryCheck Subscription",
            },  # Финляндия
            {
                "country_code": "NL",
                "language_code": "en",
                "price": "2.99",
                "currency": "EUR",
                "description": "StoryCheck Subscription",
            },
            {
                "country_code": "AT",
                "language_code": "de",
                "price": "2.99",
                "currency": "EUR",
                "description": "StoryCheck Abonnement",
            },
            {
                "country_code": "BE",
                "language_code": "en",
                "price": "2.99",
                "currency": "EUR",
                "description": "StoryCheck Subscription",
            },
            {
                "country_code": "SE",
                "language_code": "en",
                "price": "29.90",
                "currency": "SEK",
                "description": "StoryCheck Subscription",
            },  # Швеция
            {
                "country_code": "NO",
                "language_code": "en",
                "price": "29.90",
                "currency": "NOK",
                "description": "StoryCheck Subscription",
            },  # Норвегия
            {
                "country_code": "DK",
                "language_code": "en",
                "price": "19.90",
                "currency": "DKK",
                "description": "StoryCheck Subscription",
            },  # Дания
            # Англоязычные страны
            {
                "country_code": "US",
                "language_code": "en",
                "price": "2.99",
                "currency": "USD",
                "description": "StoryCheck Subscription",
            },
            {
                "country_code": "GB",
                "language_code": "en",
                "price": "2.49",
                "currency": "GBP",
                "description": "StoryCheck Subscription",
            },
            {
                "country_code": "CA",
                "language_code": "en",
                "price": "3.99",
                "currency": "CAD",
                "description": "StoryCheck Subscription",
            },
            {
                "country_code": "AU",
                "language_code": "en",
                "price": "4.49",
                "currency": "AUD",
                "description": "StoryCheck Subscription",
            },
            # Другие страны
            {
                "country_code": "TR",
                "language_code": "tr",
                "price": "89.90",
                "currency": "TRY",
                "description": "StoryCheck Abonelik",
            },
            {
                "country_code": "UZ",
                "language_code": "uz",
                "price": "35000",
                "currency": "UZS",
                "description": "StoryCheck obuna",
            },
            {
                "country_code": "UA",
                "language_code": "uk",
                "price": "110.00",
                "currency": "UAH",
                "description": "Підписка StoryCheck",
            },
            {
                "country_code": "BR",
                "language_code": "pt-br",
                "price": "15.90",
                "currency": "BRL",
                "description": "Assinatura StoryCheck",
            },
            {
                "country_code": "AE",
                "language_code": "ar",
                "price": "11.00",
                "currency": "AED",
                "description": "اشتراك StoryCheck",
            },
            {
                "country_code": "SA",
                "language_code": "ar",
                "price": "11.00",
                "currency": "SAR",
                "description": "اشتراك StoryCheck",
            },
            # По умолчанию
            {
                "country_code": "DEFAULT",
                "language_code": "en",
                "price": "2.99",
                "currency": "USD",
                "description": "StoryCheck Subscription",
            },
        ]

        for sub_data in country_subscriptions:
            stars_amount = convert_price_to_stars(sub_data["price"], sub_data["currency"])
            subscription = Subscription(**sub_data, stars_amount=stars_amount)
            session.add(subscription)

        await session.commit()
        logger.info(f"Создано {len(country_subscriptions)} базовых подписок по странам.")

    except Exception as e:
        logger.warning(f"Не удалось создать подписки с country_code: {e}")
        # Откатываемся к старой схеме
        await _create_legacy_subscriptions_safe(session)


async def _create_legacy_subscriptions_safe(session):
    """Создает подписки в старой схеме без country_code"""
    logger.info("Создание подписок в режиме совместимости (без country_code)...")

    legacy_subscriptions = [
        {
            "language_code": "ru",
            "price": "190.00",
            "currency": "RUB",
            "description": "Подписка на StoryCheck",
        },
        {
            "language_code": "en",
            "price": "2.99",
            "currency": "USD",
            "description": "StoryCheck Subscription",
        },
        {
            "language_code": "es",
            "price": "2.99",
            "currency": "EUR",
            "description": "Suscripción a StoryCheck",
        },
        {
            "language_code": "de",
            "price": "2.99",
            "currency": "EUR",
            "description": "StoryCheck Abonnement",
        },
        {
            "language_code": "fr",
            "price": "2.99",
            "currency": "EUR",
            "description": "Abonnement StoryCheck",
        },
        {
            "language_code": "it",
            "price": "2.99",
            "currency": "EUR",
            "description": "Abbonamento StoryCheck",
        },
        {
            "language_code": "pt-br",
            "price": "15.90",
            "currency": "BRL",
            "description": "Assinatura StoryCheck",
        },
        {
            "language_code": "tr",
            "price": "89.90",
            "currency": "TRY",
            "description": "StoryCheck Abonelik",
        },
        {
            "language_code": "uz",
            "price": "35000",
            "currency": "UZS",
            "description": "StoryCheck obuna",
        },
        {
            "language_code": "ar",
            "price": "11.00",
            "currency": "AED",
            "description": "اشتراك StoryCheck",
        },
        {
            "language_code": "uk",
            "price": "110.00",
            "currency": "UAH",
            "description": "Підписка StoryCheck",
        },
    ]

    # Создаем подписки только с обязательными полями
    for sub_data in legacy_subscriptions:
        try:
            stars_amount = convert_price_to_stars(sub_data["price"], sub_data["currency"])
            subscription = Subscription(
                language_code=sub_data["language_code"],
                price=sub_data["price"],
                currency=sub_data["currency"],
                description=sub_data["description"],
                stars_amount=stars_amount,
                active=True,
            )
            session.add(subscription)
        except Exception as e:
            logger.error(f"Ошибка создания подписки {sub_data['language_code']}: {e}")

    await session.commit()
    logger.info(f"Создано {len(legacy_subscriptions)} подписок в режиме совместимости.")


async def _migrate_existing_subscriptions_safe(session):
    """Безопасно обновляет существующие подписки для работы с country_code"""
    try:
        # Проверяем, есть ли поле country_code в таблице
        check_column = await session.execute(
            text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'subscriptions' AND column_name = 'country_code'
        """)
        )

        if check_column.fetchone():
            # Поле существует, проверяем подписки без country_code
            result = await session.execute(
                text("""
                SELECT COUNT(*) FROM subscriptions WHERE country_code IS NULL
            """)
            )
            count_without_country = result.scalar()

            if count_without_country > 0:
                logger.info(f"Обновление {count_without_country} подписок без country_code...")

                # Маппинг языков на страны для миграции
                language_to_country = {
                    "ru": "RU",
                    "en": "US",
                    "es": "ES",
                    "de": "DE",
                    "fr": "FR",
                    "it": "IT",
                    "pt-br": "BR",
                    "tr": "TR",
                    "uz": "UZ",
                    "ar": "AE",
                    "uk": "UA",
                }

                for lang_code, country_code in language_to_country.items():
                    await session.execute(
                        text("""
                        UPDATE subscriptions
                        SET country_code = :country_code
                        WHERE language_code = :lang_code AND country_code IS NULL
                    """),
                        {"country_code": country_code, "lang_code": lang_code},
                    )

                await session.commit()
                logger.info("✅ Существующие подписки обновлены с country_code")
        else:
            logger.debug("Поле country_code не существует, миграция не требуется")

    except Exception as e:
        logger.warning(f"Не удалось обновить существующие подписки: {e}")


async def get_users_with_expiring_subscription(days_before_expiry: int = 1) -> list[User]:
    """
    Получает список пользователей, у которых подписка заканчивается через указанное количество дней.
    """
    logger.info(f"Поиск пользователей с подпиской, истекающей через {days_before_expiry} дн.")

    async with AsyncSession(engine) as session:
        # Вычисляем дату на завтра (или через days_before_expiry дней)
        target_date = datetime.utcnow() + timedelta(days=days_before_expiry)

        # Ищем пользователей, у которых подписка заканчивается в целевую дату
        # Используем диапазон: начало целевого дня до конца целевого дня
        start_of_target_day = target_date.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_target_day = start_of_target_day + timedelta(days=1)

        stmt = select(User).where(User.subscription.between(start_of_target_day, end_of_target_day))
        result = await session.execute(stmt)
        users = result.scalars().all()

        logger.info(
            f"Найдено {len(users)} пользователей с подпиской, истекающей через {days_before_expiry} дн."
        )
        return list(users)


async def migrate_to_ip_pricing_on_startup():
    """
    Автоматическая миграция к системе ценообразования на основе IP при старте приложения
    """
    logger.info("🚀 Проверка миграции к системе ценообразования на основе IP")

    async with engine.begin() as conn:
        try:
            # Проверяем и добавляем поля в таблицу users
            await _check_and_add_column(conn, "users", "ip_address", "VARCHAR")
            await _check_and_add_column(conn, "users", "country_code", "VARCHAR")

            # Проверяем и добавляем поле в таблицу subscriptions
            await _check_and_add_column(conn, "subscriptions", "country_code", "VARCHAR")
            await _check_and_add_column(conn, "subscriptions", "stars_amount", "INTEGER")

            # Обновляем существующие подписки, заполняя поле stars_amount
            await _update_existing_subscriptions_stars_amount(conn)

            logger.info("✅ Миграция структуры базы данных завершена")

        except Exception as e:
            logger.error(f"❌ Ошибка при выполнении миграции структуры: {e}")
            # Не прерываем запуск приложения, но логируем ошибку


async def _check_and_add_column(conn, table_name: str, column_name: str, column_type: str):
    """
    Проверяет существование столбца и добавляет его при необходимости
    """
    # Проверяем существование столбца
    check_query = text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_name = :table_name AND column_name = :column_name
    """)

    result = await conn.execute(check_query, {"table_name": table_name, "column_name": column_name})

    if not result.fetchone():
        # Столбец не существует, добавляем его
        add_column_query = text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
        await conn.execute(add_column_query)
        logger.info(f"✅ Добавлен столбец {column_name} в таблицу {table_name}")
    else:
        logger.debug(f"ℹ️ Столбец {column_name} уже существует в таблице {table_name}")


async def migrate_update_trial_notify_attempts():
    """
    Миграция для обновления trial_notify_attempts существующих пользователей до 3
    """
    logger.info("Выполнение миграции: обновление trial_notify_attempts до 3")
    async with AsyncSession(engine) as session:
        # Обновляем всех пользователей с trial_notify_attempts больше 3 или None
        stmt = select(User).where(
            (User.trial_notify_attempts > 3) | (User.trial_notify_attempts.is_(None))
        )
        result = await session.execute(stmt)
        users_to_update = result.scalars().all()

        for user in users_to_update:
            user.trial_notify_attempts = 3
            session.add(user)

        await session.commit()
        logger.info(f"Обновлено {len(users_to_update)} пользователей с trial_notify_attempts = 3")


async def migrate_add_last_activity_column():
    """
    Миграция для добавления столбца last_activity в таблицу users
    """
    logger.info("🕒 Миграция: добавление столбца last_activity")

    async with engine.begin() as conn:
        try:
            # Проверяем и добавляем столбец last_activity
            await _check_and_add_column(conn, "users", "last_activity", "TIMESTAMP")
            logger.info("✅ Столбец last_activity успешно добавлен")

        except Exception as e:
            logger.error(f"❌ Ошибка при добавлении столбца last_activity: {e}")
            # Не прерываем запуск приложения, но логируем ошибку


async def disable_notifications_for_unsubscribed():
    """
    Отключает уведомления (notify = False) всем пользователям,
    у которых notify = True и subscription = None (нет подписки)
    И отправляет им сообщение о возможности покупки подписки
    """
    logger.info("🚫 Начало отключения уведомлений для пользователей без подписки")

    # Сначала получаем список пользователей для отключения
    users_data = []
    async with AsyncSession(engine) as session:
        # Находим пользователей с включенными уведомлениями, но без подписки
        stmt = select(User).where((User.notify == True) & (User.subscription.is_(None)))
        result = await session.execute(stmt)
        users_to_disable = result.scalars().all()

        if not users_to_disable:
            logger.info("ℹ️ Пользователи для отключения уведомлений не найдены")
            return {
                "success": True,
                "disabled_count": 0,
                "notified_count": 0,
                "message": "Нет пользователей для отключения уведомлений",
            }

        # Сохраняем данные пользователей для последующей отправки сообщений
        for user in users_to_disable:
            users_data.append(
                {
                    "telegram_id": user.telegram_id,
                    "username": user.username,
                    "language_code": user.language_code or "en",
                }
            )

        disabled_count = 0
        # Отключаем уведомления в базе данных
        for user in users_to_disable:
            try:
                user.notify = False
                session.add(user)
                disabled_count += 1
                logger.debug(
                    f"Отключены уведомления для пользователя {user.telegram_id} (@{user.username})"
                )
            except Exception as e:
                logger.error(
                    f"Ошибка отключения уведомлений для пользователя {user.telegram_id}: {e}"
                )

        await session.commit()
        logger.info(f"✅ Уведомления отключены для {disabled_count} пользователей без подписки")

    # Теперь отправляем сообщения ВНЕ контекста сессии базы данных
    notified_count = await send_bulk_trial_expired_messages(users_data)

    return {
        "success": True,
        "disabled_count": disabled_count,
        "notified_count": notified_count,
        "message": f"Уведомления отключены для {disabled_count} пользователей, уведомления отправлены {notified_count} пользователям",
    }


def get_subscription_message(language_code: str = "en") -> str:
    """
    Возвращает сообщение о подписке на указанном языке
    """
    messages = {
        "ru": (
            "⏰ Ваша пробная подписка истекла. Функции:\n\n"
            "🔔 Уведомления о новых историях\n"
            "💾 Сохранение историй прямо в Telegram\n"
            "🎯 Премиум поддержка\n"
            "⚡ Ускоренные загрузки историй\n"
            "🚫 Отсутствие рекламы\n\n"
            "💎 Купить подписку прямо сейчас!"
        ),
        "en": (
            "⏰ Your trial subscription has expired. Features:\n\n"
            "🔔 Notifications about new stories\n"
            "💾 Save stories directly to Telegram\n"
            "🎯 Premium support\n"
            "⚡ Accelerated story downloads\n"
            "🚫 No ads\n\n"
            "💎 Buy subscription right now!"
        ),
        "es": (
            "⏰ Tu suscripción de prueba ha expirado. Funciones:\n\n"
            "🔔 Notificaciones sobre nuevas historias\n"
            "💾 Guardar historias directamente en Telegram\n"
            "🎯 Soporte premium\n"
            "⚡ Descargas aceleradas de historias\n"
            "🚫 Sin anuncios\n\n"
            "💎 ¡Compra la suscripción ahora mismo!"
        ),
        "de": (
            "⏰ Ihr Probe-Abo ist abgelaufen. Funktionen:\n\n"
            "🔔 Benachrichtigungen über neue Stories\n"
            "💾 Stories direkt in Telegram speichern\n"
            "🎯 Premium-Support\n"
            "⚡ Beschleunigte Story-Downloads\n"
            "🚫 Keine Werbung\n\n"
            "💎 Abonnement jetzt kaufen!"
        ),
        "fr": (
            "⏰ Votre abonnement d'essai a expiré. Fonctionnalités:\n\n"
            "🔔 Notifications sur les nouvelles histoires\n"
            "💾 Sauvegarder les histoires directement dans Telegram\n"
            "🎯 Support premium\n"
            "⚡ Téléchargements d'histoires accélérés\n"
            "🚫 Pas de publicité\n\n"
            "💎 Acheter un abonnement maintenant!"
        ),
        "it": (
            "⏰ Il tuo abbonamento di prova è scaduto. Funzioni:\n\n"
            "🔔 Notifiche sulle nuove storie\n"
            "💾 Salva storie direttamente in Telegram\n"
            "🎯 Supporto premium\n"
            "⚡ Download accelerati delle storie\n"
            "🚫 Nessuna pubblicità\n\n"
            "💎 Acquista l'abbonamento ora!"
        ),
        "pt-br": (
            "⏰ Sua assinatura de teste expirou. Recursos:\n\n"
            "🔔 Notificações sobre novas histórias\n"
            "💾 Salvar histórias diretamente no Telegram\n"
            "🎯 Suporte premium\n"
            "⚡ Downloads acelerados de histórias\n"
            "🚫 Sem anúncios\n\n"
            "💎 Compre a assinatura agora!"
        ),
        "tr": (
            "⏰ Deneme aboneliğinizin süresi doldu. Özellikler:\n\n"
            "🔔 Yeni hikayeler hakkında bildirimler\n"
            "💾 Hikayeleri doğrudan Telegram'a kaydet\n"
            "🎯 Premium destek\n"
            "⚡ Hızlandırılmış hikaye indirmeleri\n"
            "🚫 Reklam yok\n\n"
            "💎 Şimdi abonelik satın al!"
        ),
        "uz": (
            "⏰ Sizning sinov obunangiz tugadi. Funksiyalar:\n\n"
            "🔔 Yangi hikoyalar haqida bildirishnomalar\n"
            "💾 Hikoyalarni to'g'ridan-to'g'ri Telegramga saqlash\n"
            "🎯 Premium qo'llab-quvvatlash\n"
            "⚡ Tezlashtirilgan hikoya yuklamalari\n"
            "🚫 Reklamasiz\n\n"
            "💎 Hoziroq obuna sotib oling!"
        ),
        "ar": (
            "⏰ انتهت صلاحية اشتراكك التجريبي. الميزات:\n\n"
            "🔔 إشعارات حول القصص الجديدة\n"
            "💾 حفظ القصص مباشرة في تيليجرام\n"
            "🎯 الدعم المميز\n"
            "⚡ تحميلات القصص المتسارعة\n"
            "🚫 بدون إعلانات\n\n"
            "💎 اشتري الاشتراك الآن!"
        ),
        "uk": (
            "⏰ Термін дії вашої пробної підписки закінчився. Функції:\n\n"
            "🔔 Сповіщення про нові історії\n"
            "💾 Збереження історій прямо в Telegram\n"
            "🎯 Преміум підтримка\n"
            "⚡ Прискорені завантаження історій\n"
            "🚫 Відсутність реклами\n\n"
            "💎 Купити підписку прямо зараз!"
        ),
    }

    # Возвращаем сообщение на языке пользователя или английском по умолчанию
    return messages.get(language_code, messages["en"])


def get_subscription_button_text(language_code: str = "en") -> str:
    """
    Возвращает текст кнопки подписки на указанном языке
    """
    button_texts = {
        "ru": "💎 Купить подписку",
        "en": "💎 Buy Subscription",
        "es": "💎 Comprar Suscripción",
        "de": "💎 Abo kaufen",
        "fr": "💎 Acheter Abonnement",
        "it": "💎 Acquista Abbonamento",
        "pt-br": "💎 Comprar Assinatura",
        "tr": "💎 Abonelik Satın Al",
        "uz": "💎 Obuna Sotib Olish",
        "ar": "💎 شراء الاشتراك",
        "uk": "💎 Купити підписку",
    }

    return button_texts.get(language_code, button_texts["en"])


async def send_trial_expired_message(user_telegram_id: int, user_language: str = "en"):
    """
    Отправляет сообщение пользователю о том, что закончились пробные попытки уведомлений
    """
    try:
        # Импортируем bot здесь, чтобы избежать циклических импортов
        from aiogram import Bot
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

        from constants import SITE_URL

        # Получаем персонализированное сообщение и кнопку
        subscription_message = get_subscription_message(user_language)
        button_text = get_subscription_button_text(user_language)

        # Создаем клавиатуру с кнопкой для открытия мини-приложения
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=button_text, web_app=WebAppInfo(url=SITE_URL))]
            ]
        )

        # Отправляем сообщение
        bot_token = os.getenv("API_TOKEN")
        if bot_token:
            bot = Bot(token=bot_token)
            await bot.send_message(
                chat_id=user_telegram_id, text=subscription_message, reply_markup=keyboard
            )
            await bot.session.close()
            logger.info(
                f"Отправлено сообщение об окончании пробных попыток пользователю {user_telegram_id} на языке {user_language}"
            )
            return True
        else:
            logger.error("BOT_TOKEN не найден в переменных окружения")
            return False

    except Exception as e:
        error_msg = str(e)
        logger.error(
            f"Ошибка отправки сообщения об окончании пробных попыток пользователю {user_telegram_id}: {error_msg}"
        )

        # Используем универсальную функцию для обработки блокировки
        await handle_bot_blocked_error(user_telegram_id, e)

        return False


async def send_bulk_trial_expired_messages(users_data: list) -> int:
    """
    Отправляет сообщения о подписке списку пользователей
    Возвращает количество успешно отправленных сообщений
    """
    logger.info(f"📤 Начало массовой отправки сообщений {len(users_data)} пользователям")

    notified_count = 0
    for user_data in users_data:
        try:
            success = await send_trial_expired_message(
                user_data["telegram_id"], user_data["language_code"]
            )
            if success:
                notified_count += 1

            # Небольшая пауза между отправками, чтобы не превысить лимиты Telegram
            await asyncio.sleep(0.1)

        except Exception as e:
            logger.error(f"Ошибка отправки сообщения пользователю {user_data['telegram_id']}: {e}")

    logger.info(
        f"📬 Массовая отправка завершена: {notified_count}/{len(users_data)} сообщений доставлено"
    )
    return notified_count


async def get_subscription_for_user(user_id: int, request_headers: dict = None) -> object | None:
    """
    Получает подходящую подписку для пользователя на основе его IP адреса
    """
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)

        # Сохраняем атрибуты пользователя в локальные переменные пока сессия активна
        user_country_code = user.country_code if user else None
        user_language_code = user.language_code if user else None

        country_code = None
        ip_determined = False

        # 1. Если у пользователя уже есть сохраненная страна, используем её
        if user_country_code:
            country_code = user_country_code
            logger.info(f"🏴 Используем сохраненную страну пользователя {user_id}: {country_code}")

        # 2. Если нет сохраненной страны, определяем по IP из заголовков
        elif request_headers:
            ip_address = get_client_ip(request_headers)
            logger.debug(f"Извлеченный IP для пользователя {user_id}: {ip_address}")

            if ip_address and ip_address != "127.0.0.1":
                country_code = get_country_by_ip(ip_address)
                if country_code:
                    logger.info(f"🌍 Определена страна по IP {ip_address}: {country_code}")
                    ip_determined = True

                    # Сохраняем IP и страну в базе
                    if user:
                        user.ip_address = ip_address
                        user.country_code = country_code
                        session.add(user)
                        await session.commit()
                        logger.info(
                            f"💾 Сохранена страна {country_code} для пользователя {user_id}"
                        )
                else:
                    logger.warning(f"⚠️ Не удалось определить страну для IP {ip_address}")
            else:
                logger.info(
                    f"ℹ️ Локальный или невалидный IP для пользователя {user_id}: {ip_address}"
                )

        # 3. Ищем подписку по стране
        if country_code:
            subscription = await get_subscription_by_country(country_code)
            if subscription:
                source = "IP" if ip_determined else "сохраненная"
                logger.info(
                    f"💎 Найдена подписка для страны {country_code} ({source}): {subscription.price} {subscription.currency}"
                )
                return subscription
            else:
                logger.warning(f"⚠️ Подписка для страны {country_code} не найдена")

        # 4. Если не найдена подписка по стране, используем язык пользователя
        if user_language_code:
            subscription = await get_subscription_by_language(user_language_code)
            if subscription:
                logger.info(
                    f"🔤 Используем fallback на язык {user_language_code}: {subscription.price} {subscription.currency}"
                )
                return subscription
            else:
                logger.warning(f"⚠️ Подписка для языка {user_language_code} не найдена")

        # 5. По умолчанию используем USD/английский
        default_subscription = await get_subscription_by_country("DEFAULT")
        if not default_subscription:
            default_subscription = await get_subscription_by_language("en")

        if default_subscription:
            logger.info(
                f"🛡️ Используем подписку по умолчанию для пользователя {user_id}: {default_subscription.price} {default_subscription.currency}"
            )
        else:
            logger.error(f"❌ Не найдена ни одна подписка для пользователя {user_id}")

        return default_subscription


# ====================
#  Вспомогательные utils для подписки
# ====================


def subscription_to_datetime(sub) -> datetime | None:
    """Преобразует значение subscription (datetime | str | None) в datetime или None."""
    if isinstance(sub, datetime):
        return sub
    if isinstance(sub, str):
        # ISO-8601 сначала
        try:
            return datetime.fromisoformat(sub)
        except ValueError:
            pass
        # Популярные SQL-форматы
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
            try:
                return datetime.strptime(sub, fmt)
            except ValueError:
                continue
    return None


def is_subscription_expired(sub) -> bool:
    """True, если подписка отсутствует или уже истекла."""
    dt = subscription_to_datetime(sub)
    if dt is None:
        return True
    return dt < datetime.utcnow()


async def validate_url_for_telegram(url: str, media_type: str) -> bool:
    """
    Проверяет, подходит ли URL для отправки через Telegram API
    """
    if not url or not isinstance(url, str) or not url.startswith(("http://", "https://")):
        logger.debug(f"Невалидный URL: {url}")
        return False

    try:

        def check_url_sync(url: str, media_type: str) -> bool:
            """Синхронная проверка URL через urllib"""
            try:
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.5",
                    "Referer": "https://storyviewer.com/",
                    "Origin": "https://storyviewer.com",
                }

                req = urllib.request.Request(url, headers=headers)
                req.get_method = lambda: "HEAD"

                with urllib.request.urlopen(req, timeout=10) as response:
                    # Проверяем статус ответа
                    if response.status not in [200, 206]:
                        return False

                    # Проверяем Content-Type
                    content_type = response.headers.get("Content-Type", "").lower()
                    if media_type == "image":
                        if not any(
                            t in content_type for t in ["image/jpeg", "image/jpg", "image/png"]
                        ):
                            return False
                    elif media_type == "video":
                        if not any(t in content_type for t in ["video/mp4", "video/mpeg"]):
                            return False

                    # Проверяем размер файла
                    content_length = response.headers.get("Content-Length")
                    if content_length:
                        file_size = int(content_length)
                        max_size = 10 * 1024 * 1024 if media_type == "image" else 50 * 1024 * 1024
                        if file_size > max_size:
                            size_mb = file_size / (1024 * 1024)
                            limit_mb = max_size / (1024 * 1024)
                            return False

                    return True

            except Exception:
                return False

        # Запускаем в отдельном потоке
        executor = ThreadPoolExecutor(max_workers=1)
        loop = asyncio.get_event_loop()
        is_valid = await loop.run_in_executor(executor, check_url_sync, url, media_type)

        return is_valid

    except Exception as e:
        logger.warning(f"Ошибка при проверке URL {url}: {e}")
        return False


# Функции для работы с TON транзакциями
async def save_ton_transaction(
    payment_id: str,
    user_id: int,
    transaction_hash: str,
    wallet_address: str = None,
    amount_ton: float = 0.0,
    amount_usd: float = 0.0,
    status: str = "pending",
    boc_data: str = None,
    timestamp: int = None,
):
    """
    Сохраняет TON транзакцию в таблицу payments используя SQLAlchemy async ORM.
    """
    try:
        async with AsyncSession(engine) as session:
            # Формируем данные для сохранения в payments
            ton_raw_data = {
                "payment_type": "ton",
                "transaction_hash": transaction_hash,
                "wallet_address": wallet_address,
                "amount_ton": amount_ton,
                "amount_usd": amount_usd,
                "boc_data": boc_data,
                "timestamp": timestamp,
                "payment_id": payment_id,
            }

            # Проверяем, существует ли уже запись с таким payment_id
            existing_payment = await session.execute(
                select(Payment).where(Payment.inv_id == payment_id)
            )
            existing_payment = existing_payment.scalar_one_or_none()

            if existing_payment:
                # Обновляем существующую запись
                existing_payment.status = status
                existing_payment.raw_data = ton_raw_data
                logger.info(
                    f"Обновлена TON транзакция: payment_id={payment_id}, user_id={user_id}, status={status}"
                )
                await session.commit()
                return existing_payment
            else:
                # Создаем новую запись
                payment = Payment(
                    user_id=user_id,
                    out_sum=f"{amount_ton:.9f}",  # Сумма в TON
                    inv_id=payment_id,
                    fee="0",
                    email="",
                    payment_method="ton",
                    inc_curr_label="TON",
                    signature_value=transaction_hash,
                    status=status,
                    raw_data=ton_raw_data,
                )
                session.add(payment)
                await session.flush()
                payment_id_db = payment.id
                await session.commit()

                logger.info(
                    f"Сохранена TON транзакция: payment_id={payment_id}, user_id={user_id}, status={status}"
                )
                return payment

    except Exception as e:
        logger.error(f"Ошибка при сохранении TON транзакции: {e}")
        raise


async def get_ton_transaction(transaction_hash: str, user_id: int):
    """
    Получает TON транзакцию по хешу и ID пользователя из таблицы payments.
    """
    try:
        async with AsyncSession(engine) as session:
            # Ищем транзакцию по signature_value (transaction_hash) и user_id
            stmt = (
                select(Payment)
                .where(
                    Payment.signature_value == transaction_hash,
                    Payment.user_id == user_id,
                    Payment.payment_method == "ton",
                )
                .order_by(Payment.created_at.desc())
            )

            result = await session.execute(stmt)
            payment = result.scalar_one_or_none()

            if payment:
                logger.info(f"Найдена TON транзакция: hash={transaction_hash}, user_id={user_id}")
                # Возвращаем данные в формате, совместимом с предыдущей версией
                return {
                    "id": payment.id,
                    "payment_id": payment.raw_data.get("payment_id")
                    if payment.raw_data
                    else payment.inv_id,
                    "user_id": payment.user_id,
                    "transaction_hash": payment.signature_value,
                    "wallet_address": payment.raw_data.get("wallet_address")
                    if payment.raw_data
                    else None,
                    "amount_ton": payment.raw_data.get("amount_ton") if payment.raw_data else 0.0,
                    "amount_usd": payment.raw_data.get("amount_usd") if payment.raw_data else 0.0,
                    "status": payment.status,
                    "boc_data": payment.raw_data.get("boc_data") if payment.raw_data else None,
                    "timestamp": payment.raw_data.get("timestamp") if payment.raw_data else None,
                    "created_at": payment.created_at,
                    "fee": payment.fee,
                }
            else:
                logger.warning(
                    f"TON транзакция не найдена: hash={transaction_hash}, user_id={user_id}"
                )
                return None

    except Exception as e:
        logger.error(f"Ошибка при получении TON транзакции: {e}")
        raise


async def update_ton_transaction_status(
    payment_id: str, status: str, block_id: str = None, fee: str = None
):
    """
    Обновляет статус TON транзакции в таблице payments.
    """
    try:
        async with AsyncSession(engine) as session:
            # Ищем транзакцию по inv_id (payment_id)
            stmt = select(Payment).where(
                Payment.inv_id == payment_id, Payment.payment_method == "ton"
            )

            result = await session.execute(stmt)
            payment = result.scalar_one_or_none()

            if payment:
                # Обновляем статус и дополнительные данные
                payment.status = status
                if fee:
                    payment.fee = fee

                # Обновляем raw_data с новыми данными
                raw_data = payment.raw_data or {}
                if block_id:
                    raw_data["block_id"] = block_id
                if fee:
                    raw_data["fee"] = fee
                payment.raw_data = raw_data

                await session.commit()

                logger.info(
                    f"Обновлен статус TON транзакции: payment_id={payment_id}, status={status}"
                )
                return payment
            else:
                logger.warning(f"TON транзакция не найдена для обновления: payment_id={payment_id}")
                return None

    except Exception as e:
        logger.error(f"Ошибка при обновлении статуса TON транзакции: {e}")
        raise


# Функция ensure_ton_transactions_table удалена - используется таблица payments


async def get_ton_transactions_by_user(user_id: int, limit: int = 10):
    """
    Получает TON транзакции пользователя из таблицы payments.
    """
    try:
        async with AsyncSession(engine) as session:
            stmt = (
                select(Payment)
                .where(Payment.user_id == user_id, Payment.payment_method == "ton")
                .order_by(Payment.created_at.desc())
                .limit(limit)
            )

            result = await session.execute(stmt)
            payments = result.scalars().all()

            # Конвертируем в формат, совместимый с предыдущей версией
            ton_transactions = []
            for payment in payments:
                ton_transactions.append(
                    {
                        "id": payment.id,
                        "payment_id": payment.raw_data.get("payment_id")
                        if payment.raw_data
                        else payment.inv_id,
                        "user_id": payment.user_id,
                        "transaction_hash": payment.signature_value,
                        "wallet_address": payment.raw_data.get("wallet_address")
                        if payment.raw_data
                        else None,
                        "amount_ton": payment.raw_data.get("amount_ton")
                        if payment.raw_data
                        else 0.0,
                        "amount_usd": payment.raw_data.get("amount_usd")
                        if payment.raw_data
                        else 0.0,
                        "status": payment.status,
                        "boc_data": payment.raw_data.get("boc_data") if payment.raw_data else None,
                        "timestamp": payment.raw_data.get("timestamp")
                        if payment.raw_data
                        else None,
                        "created_at": payment.created_at,
                        "fee": payment.fee,
                    }
                )

            return ton_transactions

    except Exception as e:
        logger.error(f"Ошибка при получении TON транзакций пользователя {user_id}: {e}")
        return []


async def get_pending_ton_transactions(limit: int = 100):
    """
    Получает все ожидающие подтверждения TON транзакции из таблицы payments.
    """
    try:
        async with AsyncSession(engine) as session:
            stmt = (
                select(Payment)
                .where(Payment.payment_method == "ton", Payment.status == "pending")
                .order_by(Payment.created_at.asc())
                .limit(limit)
            )

            result = await session.execute(stmt)
            payments = result.scalars().all()

            # Конвертируем в формат, совместимый с предыдущей версией
            pending_transactions = []
            for payment in payments:
                pending_transactions.append(
                    {
                        "id": payment.id,
                        "payment_id": payment.raw_data.get("payment_id")
                        if payment.raw_data
                        else payment.inv_id,
                        "user_id": payment.user_id,
                        "transaction_hash": payment.signature_value,
                        "wallet_address": payment.raw_data.get("wallet_address")
                        if payment.raw_data
                        else None,
                        "amount_ton": payment.raw_data.get("amount_ton")
                        if payment.raw_data
                        else 0.0,
                        "amount_usd": payment.raw_data.get("amount_usd")
                        if payment.raw_data
                        else 0.0,
                        "status": payment.status,
                        "boc_data": payment.raw_data.get("boc_data") if payment.raw_data else None,
                        "timestamp": payment.raw_data.get("timestamp")
                        if payment.raw_data
                        else None,
                        "created_at": payment.created_at,
                        "fee": payment.fee,
                    }
                )

            return pending_transactions

    except Exception as e:
        logger.error(f"Ошибка при получении ожидающих TON транзакций: {e}")
        return []


async def get_pending_telegram_stars_payments(limit: int = 100):
    """
    Получает все ожидающие подтверждения Telegram Stars платежи из таблицы payments.
    """
    try:
        async with AsyncSession(engine) as session:
            stmt = (
                select(Payment)
                .where(Payment.payment_method == "telegram_stars", Payment.status == "pending")
                .order_by(Payment.created_at.asc())
                .limit(limit)
            )

            result = await session.execute(stmt)
            payments = result.scalars().all()

            # Конвертируем в удобный формат
            pending_payments = []
            for payment in payments:
                pending_payments.append(
                    {
                        "id": payment.id,
                        "payment_id": payment.inv_id,
                        "user_id": payment.user_id,
                        "stars_amount": payment.raw_data.get("stars_amount")
                        if payment.raw_data
                        else 0,
                        "original_price": payment.raw_data.get("original_price")
                        if payment.raw_data
                        else 0.0,
                        "original_currency": payment.raw_data.get("original_currency")
                        if payment.raw_data
                        else "USD",
                        "status": payment.status,
                        "telegram_charge_id": payment.raw_data.get("telegram_charge_id")
                        if payment.raw_data
                        else None,
                        "invoice_payload": payment.raw_data.get("invoice_payload")
                        if payment.raw_data
                        else None,
                        "created_at": payment.created_at,
                    }
                )

            return pending_payments

    except Exception as e:
        logger.error(f"Ошибка при получении ожидающих Telegram Stars платежей: {e}")
        return []


# Функции для конвертации валют Telegram Stars
def convert_usd_to_stars(usd_amount: float) -> int:
    """
    Конвертирует USD в Telegram Stars.
    Согласно документации Telegram: 1 USD ≈ 77 Stars
    """
    STARS_PER_USD = 77
    return max(1, round(usd_amount * STARS_PER_USD))


def convert_price_to_stars(price: str, currency: str) -> int:
    """
    Конвертирует цену в любой валюте в Telegram Stars через USD
    """
    # Примерные курсы валют к USD (в реальном приложении лучше использовать API курсов)
    currency_to_usd_rates = {
        "USD": 1.0,
        "EUR": 1.1,
        "GBP": 1.25,
        "RUB": 0.011,
        "BYN": 0.39,
        "KZT": 0.002,
        "TRY": 0.037,
        "UZS": 0.000081,
        "UAH": 0.027,
        "BRL": 0.2,
        "AED": 0.27,
        "SAR": 0.27,
        "CAD": 0.74,
        "AUD": 0.67,
        "SEK": 0.095,
        "NOK": 0.093,
        "DKK": 0.15,
    }

    try:
        price_float = float(price)
        rate = currency_to_usd_rates.get(currency.upper(), 1.0)
        usd_amount = price_float * rate
        return convert_usd_to_stars(usd_amount)
    except (ValueError, TypeError):
        # Если не удается конвертировать, возвращаем минимальное количество Stars
        return 1


async def _update_existing_subscriptions_stars_amount(conn):
    """
    Обновляет существующие подписки, вычисляя stars_amount на основе price и currency
    """
    try:
        # Получаем все подписки без stars_amount
        result = await conn.execute(
            text("""
            SELECT id, price, currency
            FROM subscriptions
            WHERE stars_amount IS NULL
        """)
        )

        rows = result.fetchall()

        if not rows:
            logger.info("Все подписки уже имеют stars_amount")
            return

        # Обновляем каждую подписку
        for row in rows:
            subscription_id, price, currency = row
            try:
                stars_amount = convert_price_to_stars(price, currency)
                await conn.execute(
                    text("""
                    UPDATE subscriptions
                    SET stars_amount = :stars_amount
                    WHERE id = :id
                """),
                    {"stars_amount": stars_amount, "id": subscription_id},
                )
                logger.info(
                    f"Обновлена подписка ID {subscription_id}: {price} {currency} -> {stars_amount} Stars"
                )
            except Exception as e:
                logger.error(f"Ошибка обновления подписки ID {subscription_id}: {e}")

        # commit происходит автоматически в context engine.begin()
        logger.info(f"Обновлено {len(rows)} подписок с stars_amount")

    except Exception as e:
        logger.error(f"Ошибка при обновлении stars_amount для подписок: {e}")


# =============================================================================
# Функции для работы с Telegram Stars платежами
# =============================================================================


async def save_telegram_stars_payment(
    payment_id: str,
    user_id: int,
    stars_amount: int,
    original_price: float,
    original_currency: str,
    status: str = "pending",
    invoice_payload: str = None,
) -> int:
    """
    Сохраняет информацию о платеже Telegram Stars в базу данных.
    Возвращает ID созданной записи.
    """
    logger.info(
        f"Сохранение Telegram Stars платежа: payment_id={payment_id}, user_id={user_id}, stars={stars_amount}"
    )

    async with AsyncSession(engine) as session:
        try:
            payment = TelegramStarsPayment(
                payment_id=payment_id,
                user_id=user_id,
                stars_amount=stars_amount,
                original_price=original_price,
                original_currency=original_currency,
                status=status,
                invoice_payload=invoice_payload,
            )
            session.add(payment)
            await session.flush()  # Получаем ID до коммита
            payment_db_id = payment.id
            await session.commit()

            logger.info(f"Telegram Stars платеж сохранен с ID={payment_db_id}")
            return payment_db_id

        except Exception as e:
            logger.error(f"Ошибка сохранения Telegram Stars платежа: {e}")
            await session.rollback()
            raise


async def get_telegram_stars_payment(payment_id: str) -> dict:
    """
    Получает информацию о платеже Telegram Stars по payment_id.
    Возвращает словарь с данными платежа или None, если не найден.
    """
    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(TelegramStarsPayment).where(TelegramStarsPayment.payment_id == payment_id)
            )
            payment = result.scalars().first()

            if payment:
                return {
                    "id": payment.id,
                    "payment_id": payment.payment_id,
                    "user_id": payment.user_id,
                    "stars_amount": payment.stars_amount,
                    "original_price": payment.original_price,
                    "original_currency": payment.original_currency,
                    "status": payment.status,
                    "invoice_payload": payment.invoice_payload,
                    "telegram_charge_id": payment.telegram_charge_id,
                    "provider_charge_id": payment.provider_charge_id,
                    "created_at": payment.created_at,
                    "updated_at": payment.updated_at,
                }
            else:
                logger.warning(f"Telegram Stars платеж с ID {payment_id} не найден")
                return None

        except Exception as e:
            logger.error(f"Ошибка получения Telegram Stars платежа {payment_id}: {e}")
            return None


async def update_telegram_stars_payment_status(
    payment_id: str, status: str, telegram_charge_id: str = None, provider_charge_id: str = None
) -> bool:
    """
    Обновляет статус платежа Telegram Stars и добавляет ID транзакций.
    Возвращает True при успехе, False при ошибке.
    """
    logger.info(f"Обновление статуса Telegram Stars платежа {payment_id} на {status}")

    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(TelegramStarsPayment).where(TelegramStarsPayment.payment_id == payment_id)
            )
            payment = result.scalars().first()

            if payment:
                payment.status = status
                payment.updated_at = datetime.utcnow()

                if telegram_charge_id:
                    payment.telegram_charge_id = telegram_charge_id
                if provider_charge_id:
                    payment.provider_charge_id = provider_charge_id

                await session.commit()
                logger.info(f"Статус Telegram Stars платежа {payment_id} обновлен на {status}")
                return True
            else:
                logger.warning(
                    f"Telegram Stars платеж с ID {payment_id} не найден для обновления статуса"
                )
                return False

        except Exception as e:
            logger.error(f"Ошибка обновления статуса Telegram Stars платежа {payment_id}: {e}")
            await session.rollback()
            return False


async def get_telegram_stars_payments_by_user(user_id: int, limit: int = 10) -> list:
    """
    Получает список платежей Telegram Stars для пользователя.
    Возвращает список словарей с данными платежей, отсортированный по дате создания (новые первыми).
    """
    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(TelegramStarsPayment)
                .where(TelegramStarsPayment.user_id == user_id)
                .order_by(TelegramStarsPayment.created_at.desc())
                .limit(limit)
            )
            payments = result.scalars().all()

            payment_list = []
            for payment in payments:
                payment_list.append(
                    {
                        "id": payment.id,
                        "payment_id": payment.payment_id,
                        "user_id": payment.user_id,
                        "stars_amount": payment.stars_amount,
                        "original_price": payment.original_price,
                        "original_currency": payment.original_currency,
                        "status": payment.status,
                        "invoice_payload": payment.invoice_payload,
                        "telegram_charge_id": payment.telegram_charge_id,
                        "provider_charge_id": payment.provider_charge_id,
                        "created_at": payment.created_at,
                        "updated_at": payment.updated_at,
                    }
                )

            logger.debug(
                f"Найдено {len(payment_list)} Telegram Stars платежей для пользователя {user_id}"
            )
            return payment_list

        except Exception as e:
            logger.error(
                f"Ошибка получения Telegram Stars платежей для пользователя {user_id}: {e}"
            )
            return []


async def get_telegram_stars_payment_statistics(days: int = 30) -> dict:
    """
    Получает статистику по платежам Telegram Stars за указанное количество дней.
    Возвращает словарь со статистикой.
    """
    async with AsyncSession(engine) as session:
        try:
            start_date = datetime.utcnow() - timedelta(days=days)

            # Общее количество платежей
            total_result = await session.execute(
                select(func.count(TelegramStarsPayment.id)).where(
                    TelegramStarsPayment.created_at >= start_date
                )
            )
            total_payments = total_result.scalar()

            # Успешные платежи
            success_result = await session.execute(
                select(func.count(TelegramStarsPayment.id)).where(
                    TelegramStarsPayment.created_at >= start_date,
                    TelegramStarsPayment.status == "success",
                )
            )
            successful_payments = success_result.scalar()

            # Общая сумма в Stars
            stars_result = await session.execute(
                select(func.sum(TelegramStarsPayment.stars_amount)).where(
                    TelegramStarsPayment.created_at >= start_date,
                    TelegramStarsPayment.status == "success",
                )
            )
            total_stars = stars_result.scalar() or 0

            # Общая сумма в оригинальной валюте
            amount_result = await session.execute(
                select(func.sum(TelegramStarsPayment.original_price)).where(
                    TelegramStarsPayment.created_at >= start_date,
                    TelegramStarsPayment.status == "success",
                )
            )
            total_amount = amount_result.scalar() or 0.0

            # Уникальные пользователи
            users_result = await session.execute(
                select(func.count(func.distinct(TelegramStarsPayment.user_id))).where(
                    TelegramStarsPayment.created_at >= start_date,
                    TelegramStarsPayment.status == "success",
                )
            )
            unique_users = users_result.scalar()

            return {
                "period_days": days,
                "total_payments": total_payments,
                "successful_payments": successful_payments,
                "failed_payments": total_payments - successful_payments,
                "success_rate": (successful_payments / total_payments * 100)
                if total_payments > 0
                else 0,
                "total_stars": total_stars,
                "total_amount": total_amount,
                "unique_users": unique_users,
                "average_amount_per_payment": (total_amount / successful_payments)
                if successful_payments > 0
                else 0,
            }

        except Exception as e:
            logger.error(f"Ошибка получения статистики Telegram Stars платежей: {e}")
            return {
                "period_days": days,
                "total_payments": 0,
                "successful_payments": 0,
                "failed_payments": 0,
                "success_rate": 0,
                "total_stars": 0,
                "total_amount": 0.0,
                "unique_users": 0,
                "average_amount_per_payment": 0.0,
            }


async def delete_telegram_stars_payment(payment_id: str) -> bool:
    """
    Удаляет платеж Telegram Stars по payment_id.
    Используйте с осторожностью! Обычно платежи не удаляются, а только меняется их статус.
    Возвращает True при успехе, False при ошибке.
    """
    logger.warning(f"Попытка удаления Telegram Stars платежа {payment_id}")

    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(TelegramStarsPayment).where(TelegramStarsPayment.payment_id == payment_id)
            )
            payment = result.scalars().first()

            if payment:
                await session.delete(payment)
                await session.commit()
                logger.warning(f"Telegram Stars платеж {payment_id} удален")
                return True
            else:
                logger.warning(f"Telegram Stars платеж с ID {payment_id} не найден для удаления")
                return False

        except Exception as e:
            logger.error(f"Ошибка удаления Telegram Stars платежа {payment_id}: {e}")
            await session.rollback()
            return False
