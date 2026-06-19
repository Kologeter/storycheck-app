import asyncio
import hashlib  # Add hashlib

# from aiogram.fsm.context import FSMContext # Если не используется в main.py напрямую, можно убрать
import hmac
import ipaddress
import json
import logging
import os
import time  # Add time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta  # Add timedelta
from typing import Any

# from starlette.requests import Request # Request is already imported from fastapi
import requests
import stripe  # Добавляем Stripe SDK
from aiogram import Dispatcher  # Убрали Router отсюда, если он полностью в bot_handlers
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv
from fastapi import (
    Body,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ValidationError, validator

# from aiogram.filters import Command # Если не используется в main.py напрямую
from starlette.middleware.cors import CORSMiddleware

from app.schemas.invoice import InvoiceRequest, InvoiceResponse
from app.schemas.user import DetailUser, GetUser, InitData, NotifyData

# Импортируем router из нового файла bot_handlers.py
from bot_handlers import create_router

# ИСПРАВЛЕНО: Импорт Celery из отдельного файла для избежания циклических импортов
from celery_config import celery_app
from conn_to_story import detail_req_to_storyviewer_sync
from constants import ADMIN_IDS, SITE_URL, WHITE_LIST_IPS_ROBOKASSA
from db_com import (
    change_notify,
    check_user_subscription,
    clear_searched_usernames,
    convert_price_to_stars,
    convert_usd_to_stars,
    get_all_subscriptions,
    get_client_ip,
    get_subscription_by_language,
    get_subscription_for_user,
    get_telegram_stars_payment,
    get_telegram_stars_payment_statistics,
    get_ton_transaction,
    get_trial_notify_attempts,
    get_user_notify,
    handle_bot_blocked_error,
    init_db,
    save_payment,
    save_telegram_stars_payment,
    save_ton_transaction,
    save_user,
    select_user,
    update_telegram_stars_payment_status,
    update_user_activity,
    update_user_stories_async,
    update_user_subscription,
    write_to_db_searched_users,
)
from instagram_direct import get_instagram_stories_direct
from logger_config import logger

# Импортируем роутер stars для обработки платежей
from stars import router as stars_router
from storynavigationapi import (
    detail_req_to_storynavigation_sync,
    get_circuit_breaker_status,
    get_stories_with_fallback,
    get_user_highlights_with_profile,
    reset_circuit_breaker,
)


# Простая защита от спама запросов
class SimpleRateLimiter:
    def __init__(self):
        self.requests = defaultdict(list)
        self.cache = {}  # Кеш для некоторых эндпоинтов

    def is_allowed(
        self, user_id: int, endpoint: str, window_seconds: int = 10, max_requests: int = 5
    ) -> bool:
        """Проверяет, разрешен ли запрос (простой rate limiting)"""
        now = time.time()
        key = f"{user_id}:{endpoint}"

        # Убираем старые запросы
        self.requests[key] = [
            req_time for req_time in self.requests[key] if now - req_time < window_seconds
        ]

        # Проверяем лимит
        if len(self.requests[key]) >= max_requests:
            return False

        # Добавляем текущий запрос
        self.requests[key].append(now)
        return True

    def get_cached(self, cache_key: str) -> Any | None:
        """Получает данные из кеша"""
        if cache_key in self.cache:
            data, timestamp = self.cache[cache_key]
            # Кеш действителен 5 секунд
            if time.time() - timestamp < 5:
                return data
            else:
                del self.cache[cache_key]
        return None

    def set_cache(self, cache_key: str, data: Any):
        """Сохраняет данные в кеш"""
        self.cache[cache_key] = (data, time.time())


rate_limiter = SimpleRateLimiter()


def convert_stars_to_usd(stars_amount: int) -> float:
    """
    Конвертирует Telegram Stars в USD.
    """
    USD_PER_STAR = 1 / 77
    return round(stars_amount * USD_PER_STAR * 100) / 100


load_dotenv()

API_TOKEN = str(os.getenv("API_TOKEN"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD")
CELERY_BROKER_URL = f"redis://:{REDIS_PASSWORD}@redis:6379/0"
CELERY_RESULT_BACKEND = f"redis://:{REDIS_PASSWORD}@redis:6379/0"

# Robokassa credentials
ROBOKASSA_MERCHANT_LOGIN = os.getenv("ROBOKASSA_MERCHANT_LOGIN")
ROBOKASSA_PASSWORD_1 = os.getenv("ROBOKASSA_PASSWORD_1")
ROBOKASSA_PASSWORD_2 = os.getenv("ROBOKASSA_PASSWORD_2")
ROBOKASSA_IS_TEST = os.getenv("ROBOKASSA_IS_TEST", "1") == "1"

ROBOKASSA_PAYMENT_URL = "https://auth.robokassa.ru/Merchant/Index.aspx"

# Stripe credentials
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY")
STRIPE_PUBLISHABLE_KEY = os.getenv("STRIPE_PUBLISHABLE_KEY")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET")

# Probation period in days
PROBATION_PERIOD_DAYS = int(os.getenv("PROBATION_PERIOD_DAYS", "7"))  # Default to 7 days

# Настройка Stripe
if STRIPE_SECRET_KEY:
    stripe.api_key = STRIPE_SECRET_KEY
    logger.info("Stripe API key настроен успешно")
else:
    logger.warning("STRIPE_SECRET_KEY не найден в переменных окружения")

# Проверка, что пароли Robokassa загружены (для создания платежей)
if not ROBOKASSA_MERCHANT_LOGIN or not ROBOKASSA_PASSWORD_1 or not ROBOKASSA_PASSWORD_2:
    logger.error(
        "Не загружены переменные окружения ROBOKASSA_MERCHANT_LOGIN, ROBOKASSA_PASSWORD_1 или ROBOKASSA_PASSWORD_2. Платежи Robokassa могут работать некорректно."
    )
if ROBOKASSA_IS_TEST:
    logger.warning(
        "Обнаружен тестовый режим Robokassa (ROBOKASSA_IS_TEST=1). Убедитесь, что используются тестовые пароли (MerchantPass1 и MerchantPass2) из настроек Robokassa."
    )

# Проверка, что Stripe настроен (для создания платежей)
if not STRIPE_SECRET_KEY or not STRIPE_PUBLISHABLE_KEY:
    logger.warning(
        "Не загружены переменные окружения STRIPE_SECRET_KEY или STRIPE_PUBLISHABLE_KEY. Платежи Stripe могут работать некорректно."
    )
if not STRIPE_WEBHOOK_SECRET:
    logger.warning(
        "Не загружена переменная окружения STRIPE_WEBHOOK_SECRET. Webhook Stripe может работать некорректно."
    )

# Настройка уровней логирования для разных компонентов
logging.basicConfig(level=logging.INFO)

# Отключаем мусорные DEBUG логи от uvicorn, websockets и других библиотек
logging.getLogger("uvicorn.protocols.websockets.websockets_impl").setLevel(logging.WARNING)
logging.getLogger("uvicorn.protocols.http.httptools_impl").setLevel(logging.WARNING)
logging.getLogger("uvicorn.protocols.websockets").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
logging.getLogger("websockets.protocol").setLevel(logging.WARNING)
logging.getLogger("websockets.server").setLevel(logging.WARNING)
logging.getLogger("websockets").setLevel(logging.WARNING)

# Оставляем только важные логи приложения
# ИСПРАВЛЕНО: Устанавливаем уровень логирования из переменной окружения, как в logger_config.py
LOG_LEVEL = os.getenv("LOG_LEVEL", "DEBUG").upper()
logging.getLogger("app_logger").setLevel(LOG_LEVEL)

from app.bot.instance import get_bot

# Single shared Bot instance (Phase 1, Slice 6) — was Bot(token=API_TOKEN).
bot = get_bot()
# router = Router() # ЭТОТ router ТЕПЕРЬ В bot_handlers.py
dp = Dispatcher()

# Все хендлеры @router.message(...) должны быть перенесены в bot_handlers.py
# @router.message(Command("start")) ... и т.д. - УДАЛИТЬ ИЗ MAIN.PY

# Включаем импортированные роутеры в главный Dispatcher
dp.include_router(create_router())
dp.include_router(stars_router)

DB_HOST = str(os.getenv("HOST"))
DB_PORT = str(os.getenv("PORT"))
DB_USER = str(os.getenv("USER"))
DB_PASSWORD = str(os.getenv("PASSWORD"))
DB_NAME = str(os.getenv("DATABASE"))

WHITE_LIST_IPS = os.getenv("WHITE_LIST_IPS", "").split(",")

DATABASE_URL = f"postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

API_URL = f"https://api.telegram.org/bot{API_TOKEN}/createInvoiceLink"

# Reply-клавиатура с двумя кнопками:
# 1. "🔥 root vpn" – простая кнопка (отправит текст, который можно обработать),
# 2. "WebApp" – кнопка с web_app, открывающая веб-приложение по ссылке
reply_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="Open app", web_app=WebAppInfo(url=SITE_URL))],
        # [KeyboardButton(text="🔥 root vpn")]
    ],
    resize_keyboard=True,
)

admin_reply_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        # [KeyboardButton(text="🔥 root vpn")],
        [KeyboardButton(text="Open app", web_app=WebAppInfo(url=SITE_URL))],
        [KeyboardButton(text="📣 Рассылка")],
    ],
    resize_keyboard=True,
)

hello_inline_keyboard = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="🔥 open mini app", web_app=WebAppInfo(url=SITE_URL))]
    ]
)

# ИСПРАВЛЕНО: Celery app теперь импортируется из celery_config.py


# Модель для входящих данных запроса на создание платежа Robokassa
class CreateRobokassaPayment(BaseModel):
    user_id: int
    description: str
    price: float
    currency: str
    country: str
    language: str
    culture: str = "en"  # Добавляем параметр Culture с дефолтным значением
    encoding: str = "utf-8"  # Добавляем параметр Encoding с дефолтным значением

    class Config:
        schema_extra = {
            "example": {
                "user_id": 123456789,
                "description": "Подписка на StoryCheck",
                "price": 190.00,
                "currency": "RUB",
                "country": "RU",
                "language": "ru",
                "culture": "ru",
                "encoding": "utf-8",
            }
        }

    @validator("price")
    def validate_price(cls, v):
        if v <= 0:
            raise ValueError("Цена должна быть положительным числом")
        return v

    @validator("currency")
    def validate_currency(cls, v):
        # Поддерживаемые валюты Robokassa
        supported_currencies = [
            "RUB",
            "EUR",
            "USD",
            "KZT",
            "BYN",
            "UAH",
            "UZS",
            "TRY",
            "BRL",
            "AED",
            "SAR",
            "GBP",
            "CAD",
            "AUD",
            "SEK",
            "NOK",
            "DKK",
        ]
        if v.upper() not in supported_currencies:
            raise ValueError(
                f"Неподдерживаемая валюта: {v}. Поддерживаемые: {supported_currencies}"
            )
        return v.upper()

    @validator("country")
    def validate_country(cls, v):
        if not v or len(v) != 2:
            raise ValueError("Код страны должен содержать 2 символа")
        return v.upper()

    @validator("language")
    def validate_language(cls, v):
        supported_languages = ["ru", "en", "es", "de", "fr", "it", "pt-br", "tr", "uz", "ar", "uk"]
        if v.lower() not in supported_languages:
            raise ValueError(f"Неподдерживаемый язык: {v}. Поддерживаемые: {supported_languages}")
        return v.lower()


# Модель для входящих данных запроса на создание платежа Stripe
class CreateStripePayment(BaseModel):
    user_id: int
    description: str
    price: float
    currency: str
    country: str
    language: str

    class Config:
        schema_extra = {
            "example": {
                "user_id": 123456789,
                "description": "StoryCheck Subscription",
                "price": 2.99,
                "currency": "USD",
                "country": "US",
                "language": "en",
            }
        }

    @validator("price")
    def validate_price(cls, v):
        if v <= 0:
            raise ValueError("Цена должна быть положительным числом")
        return v

    @validator("currency")
    def validate_currency(cls, v):
        # Поддерживаемые валюты Stripe (основные)
        supported_currencies = [
            "USD",
            "EUR",
            "GBP",
            "CAD",
            "AUD",
            "RUB",
            "UAH",
            "TRY",
            "BRL",
            "AED",
            "SAR",
            "SEK",
            "NOK",
            "DKK",
        ]
        if v.upper() not in supported_currencies:
            raise ValueError(
                f"Неподдерживаемая валюта: {v}. Поддерживаемые: {supported_currencies}"
            )
        return v.upper()

    @validator("country")
    def validate_country(cls, v):
        if not v or len(v) != 2:
            raise ValueError("Код страны должен содержать 2 символа")
        return v.upper()

    @validator("language")
    def validate_language(cls, v):
        supported_languages = ["ru", "en", "es", "de", "fr", "it", "pt-br", "tr", "uz", "ar", "uk"]
        if v.lower() not in supported_languages:
            raise ValueError(f"Неподдерживаемый язык: {v}. Поддерживаемые: {supported_languages}")
        return v.lower()


# Модель для входящих данных запроса на создание платежа TON
class CreateTelegramStarsInvoice(BaseModel):
    user_id: int
    payment_id: str
    title: str
    description: str
    photo_url: str | None = None
    price: float
    currency: str = "USD"
    stars_amount: int | None = None
    payload: str | None = None


class TelegramStarsInvoiceResponse(BaseModel):
    invoice_link: str
    payment_id: str
    stars_amount: int


class TonPaymentNotification(BaseModel):
    user_id: int
    payment_id: str
    transaction: dict[str, Any]
    amount: float | None = None
    price: float | None = None
    currency: str = "TON"
    status: str | None = None
    wallet_address: str | None = None
    payment_type: str | None = None
    timestamp: int | None = None


class TonTransactionStatusRequest(BaseModel):
    transaction_hash: str
    user_id: int


class TonTransactionStatusResponse(BaseModel):
    status: str
    transaction_hash: str
    block_id: str | None = None
    timestamp: int | None = None
    amount: str | None = None
    fee: str | None = None


class CreateTonPayment(BaseModel):
    user_id: int
    description: str
    price: float
    currency: str = "TON"
    country: str
    language: str

    class Config:
        schema_extra = {
            "example": {
                "user_id": 123456789,
                "description": "StoryCheck Subscription",
                "price": 1.5,
                "currency": "TON",
                "country": "RU",
                "language": "ru",
            }
        }

    @validator("price")
    def validate_price(cls, v):
        if v <= 0:
            raise ValueError("Цена должна быть положительным числом")
        return v

    @validator("currency")
    def validate_currency(cls, v):
        # Для TON Connect поддерживается только TON
        if v.upper() != "TON":
            raise ValueError("Для TON Connect поддерживается только валюта TON")
        return v.upper()

    @validator("country")
    def validate_country(cls, v):
        if not v or len(v) != 2:
            raise ValueError("Код страны должен содержать 2 символа")
        return v.upper()

    @validator("language")
    def validate_language(cls, v):
        supported_languages = ["ru", "en", "es", "de", "fr", "it", "pt-br", "tr", "uz", "ar", "uk"]
        if v.lower() not in supported_languages:
            raise ValueError(f"Неподдерживаемый язык: {v}. Поддерживаемые: {supported_languages}")
        return v.lower()


# Модель для запроса цены по языку (устаревшая)
class LanguageRequest(BaseModel):
    language_code: str

    class Config:
        schema_extra = {"example": {"language_code": "ru"}}

    # Валидация language_code
    @validator("language_code")
    def validate_language_code(cls, v):
        if not v or not v.strip():
            raise ValueError("language_code cannot be empty")
        # Допустимые языки
        allowed_languages = ["ru", "en", "es", "de", "fr", "it", "pt-br", "tr", "uz", "ar", "uk"]
        if v.lower().strip() not in allowed_languages:
            # Не выбрасываем ошибку, просто предупреждаем - будет использован английский по умолчанию
            pass
        return v.lower().strip()


# Модель для запроса цены по IP/пользователю
class UserPriceRequest(BaseModel):
    user_id: int

    class Config:
        schema_extra = {"example": {"user_id": 123456789}}


# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        # Dictionary to store active connections by user_id
        self.active_connections: dict[int, WebSocket] = {}
        # List to store connections without user_id (for /api/payment/status endpoint)
        self.status_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket, user_id: int):
        await websocket.accept()
        # Закрываем предыдущий сокет этого пользователя, чтобы не оставлять висящих соединений
        old = self.active_connections.get(user_id)
        if old is not None and old is not websocket:
            try:
                await old.close()
            except Exception:
                pass
        self.active_connections[user_id] = websocket
        logger.info(f"WebSocket connection established for user {user_id}")

    async def connect_status(self, websocket: WebSocket):
        await websocket.accept()
        self.status_connections.append(websocket)
        logger.info("WebSocket status connection established")

    def disconnect(self, user_id: int):
        if user_id in self.active_connections:
            del self.active_connections[user_id]
            logger.info(f"WebSocket connection closed for user {user_id}")

    def disconnect_status(self, websocket: WebSocket):
        if websocket in self.status_connections:
            self.status_connections.remove(websocket)
            logger.info("WebSocket status connection closed")

    async def send_payment_success(self, user_id: int, message: str):
        if user_id in self.active_connections:
            try:
                await self.active_connections[user_id].send_json(
                    {"status": "success", "message": message}
                )
                logger.info(f"Payment success message sent to user {user_id}")
                return True
            except Exception as e:
                logger.error(f"Error sending payment success message to user {user_id}: {e}")
                self.disconnect(user_id)  # убираем мёртвый сокет
                return False
        else:
            logger.warning(f"No active WebSocket connection for user {user_id}")
            return False

    async def broadcast_payment_success(self, message: str):
        """Send success message to all status connections"""
        if not self.status_connections:
            logger.warning("No active status WebSocket connections")
            return False

        success = False
        for websocket in self.status_connections[
            :
        ]:  # Create a copy to avoid modification during iteration
            try:
                await websocket.send_json({"status": "success", "message": message})
                success = True
                logger.info("Payment success message broadcast to status connection")
            except Exception as e:
                logger.error(f"Error sending payment success message to status connection: {e}")
                # Remove failed connection
                try:
                    self.status_connections.remove(websocket)
                except ValueError:
                    pass

        return success


# Create connection manager instance
manager = ConnectionManager()

# В тестовом режиме (TESTING=1) приложение поднимается без внешней инфраструктуры.
TESTING = os.getenv("TESTING", "").lower() in ("1", "true", "yes")


@asynccontextmanager
async def on_startup(app: FastAPI):
    # В тестах пропускаем подключение к БД, планировщик и установку вебхука,
    # чтобы TestClient мог поднять приложение без Postgres/Redis/Telegram.
    if not TESTING:
        await init_db()
        scheduler = AsyncIOScheduler()
        scheduler.start()
        app.state.scheduler = scheduler
        webhook_url = f"{SITE_URL}/api/webhook"
        logger.info(f"Setting webhook to: {webhook_url}")
        await bot.set_webhook(
            url=webhook_url,
            allowed_updates=dp.resolve_used_update_types(),
            drop_pending_updates=True,
        )
    yield
    if not TESTING:
        logger.info("Shutting down scheduler...")
        if hasattr(app.state, "scheduler") and app.state.scheduler:
            app.state.scheduler.shutdown()
        logger.info("Deleting webhook...")
        await bot.delete_webhook()
        logger.info("Closing bot session...")
        await bot.session.close()
    logger.info("Shutdown complete.")


app = FastAPI(lifespan=on_startup)

# Observability: default HTTP metrics + /metrics endpoint (Phase 4).
from app.core.metrics import setup_metrics

setup_metrics(app)

# Аутентификация админских HTTP-эндпоинтов по токену из ADMIN_API_TOKEN.
# Токен передаётся в заголовке X-Admin-Token. Если ADMIN_API_TOKEN не задан —
# доступ закрыт (fail-closed), чтобы /api/admin/* не торчали открытыми.
ADMIN_API_TOKEN = os.getenv("ADMIN_API_TOKEN", "")


def require_admin(x_admin_token: str = Header(default="")):
    if not ADMIN_API_TOKEN or not hmac.compare_digest(x_admin_token or "", ADMIN_API_TOKEN):
        raise HTTPException(status_code=403, detail="Forbidden")
    return True


# --- On-chain проверка TON-платежей ---
# Активация TON-подписки должна подтверждаться on-chain, иначе любой может прислать
# выдуманный hash и получить подписку. Fail-closed: без TON_WALLET_ADDRESS отклоняем.
# ВНИМАНИЕ: формат hash в toncenter (base64) может отличаться от присланного фронтом —
# проверьте сопоставление под свой кошелёк перед продакшеном.
TON_VERIFY_ENABLED = os.getenv("TON_VERIFY_ENABLED", "true").lower() == "true"
TON_WALLET_ADDRESS = os.getenv("TON_WALLET_ADDRESS", "")
TONCENTER_API = os.getenv("TONCENTER_API", "https://toncenter.com/api/v2")
TONCENTER_API_KEY = os.getenv("TONCENTER_API_KEY", "")


async def verify_ton_transaction(tx_hash: str, expected_ton: float = 0.0) -> bool:
    """Проверяет, что транзакция tx_hash существует, входящая на наш кошелёк и сумма >= expected_ton."""
    if not TON_VERIFY_ENABLED:
        logger.warning("TON verify отключён (TON_VERIFY_ENABLED=false) — активация запрещена")
        return False
    if not TON_WALLET_ADDRESS or not tx_hash:
        logger.error("TON verify: не задан TON_WALLET_ADDRESS или пустой hash — отклоняем")
        return False
    try:
        import aiohttp

        params = {"address": TON_WALLET_ADDRESS, "limit": 50}
        headers = {"X-API-Key": TONCENTER_API_KEY} if TONCENTER_API_KEY else {}
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{TONCENTER_API}/getTransactions", params=params, headers=headers, timeout=15
            ) as resp:
                data = await resp.json()
        if not data.get("ok"):
            logger.error(f"TON verify: toncenter ответил не ok: {data}")
            return False
        expected_nano = int(float(expected_ton or 0) * 1e9)
        for tx in data.get("result", []):
            in_msg = tx.get("in_msg", {})
            tx_hash_candidates = {
                tx.get("transaction_id", {}).get("hash", ""),
                in_msg.get("hash", ""),
            }
            if tx_hash in tx_hash_candidates:
                value = int(in_msg.get("value", 0) or 0)
                if value >= expected_nano:
                    logger.info(f"TON verify OK: {tx_hash} value={value} >= {expected_nano}")
                    return True
                logger.error(f"TON verify: сумма {value} < ожидаемой {expected_nano} для {tx_hash}")
                return False
        logger.error(f"TON verify: транзакция {tx_hash} не найдена среди последних на кошельке")
        return False
    except Exception as e:
        logger.error(f"TON verify: ошибка обращения к toncenter: {e}")
        return False


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Эндпоинты FastAPI остаются здесь
@app.post("/create-invoice", response_model=InvoiceResponse)
async def create_invoice(
    request_data: InvoiceRequest,
):  # Изменил имя аргумента во избежание конфликта с requests
    logger.info(f"Получен запрос на создание инвойса: {request_data.dict()}")
    prices = [{"label": request_data.label, "amount": request_data.amount}]
    params = {
        "title": request_data.title,
        "description": request_data.description,
        "payload": request_data.payload,
        "currency": "XTR",
        "prices": prices,
    }
    API_URL = f"https://api.telegram.org/bot{API_TOKEN}/createInvoiceLink"  # Перенес сюда, т.к. используется только здесь
    try:
        logger.debug(f"Отправка запроса к Telegram API: {params}")
        resp = requests.post(API_URL, json=params)
        resp.raise_for_status()
        result = resp.json()
        if not result.get("ok"):
            error_msg = result.get("description", "Unknown error")
            logger.error(f"Ошибка от Telegram API: {error_msg}")
            raise HTTPException(status_code=500, detail=error_msg)
        invoice_link = result[
            "result"
        ]  # В документации Telegram API v6.7 поле называется result, не result.invoice_link
        logger.info(f"Успешно создан инвойс: {invoice_link}")
        return InvoiceResponse(invoiceLink=invoice_link)
    except requests.RequestException as e:
        logger.error(f"Ошибка при запросе к Telegram API: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")


@app.post("/api/getstory")
async def get_story(req_info: GetUser):
    # Проверяем что username не пустой
    if not req_info.searched_username or not req_info.searched_username.strip():
        logger.warning(f"Получен пустой username от пользователя {req_info.user_id}")
        return {"error": "Username cannot be empty", "status": "invalid_input"}

    logger.info(
        f"Получен запрос на получение истории от пользователя {req_info.user_id} для '{req_info.searched_username}'"
    )

    # Обновляем активность пользователя
    await update_user_activity(req_info.user_id)

    # Поиск историй доступен всем пользователям без ограничений
    # Ограничения применяются только к автоматическим уведомлениям
    logger.info(f"Выполняется поиск историй для пользователя {req_info.user_id} (без ограничений)")

    max_retries = 3
    for attempt in range(1, max_retries + 1):
        try:
            # Прямой асинхронный вызов вместо Celery task
            # возможго стоит потом поменять на true
            if os.getenv("test") == "true":
                info_storyviewer = await get_instagram_stories_direct(req_info.searched_username)
            else:
                info_storyviewer = await get_stories_with_fallback(req_info.searched_username)

            if info_storyviewer and info_storyviewer.get("user_info") is not None:
                logger.info(
                    f"Успешно получены истории для {req_info.searched_username} (попытка {attempt})"
                )

                # Сохранение в БД
                await write_to_db_searched_users(req_info.searched_username, req_info.user_id)
                await update_user_stories_async(req_info.user_id, info_storyviewer)

                return info_storyviewer
            else:
                logger.warning(
                    f"Нет данных для пользователя {req_info.searched_username} (попытка {attempt})"
                )
                logger.debug(f"info_storyviewer: {info_storyviewer}")
                stories_info = await get_stories_with_fallback(req_info.searched_username)
                if stories_info:
                    logger.info(
                        f"Успешно получены истории для {req_info.searched_username} (попытка {attempt})"
                    )
                    await write_to_db_searched_users(req_info.searched_username, req_info.user_id)
                    await update_user_stories_async(req_info.user_id, stories_info)
                    return stories_info
                else:
                    logger.warning(
                        f"Нет данных для пользователя {req_info.searched_username} (попытка {attempt})"
                    )
                    logger.debug(f"stories_info: {stories_info}")
                if attempt < max_retries:
                    await asyncio.sleep(1)
                    continue
                return {"error": "No data found", "status": "not_found"}

        except HTTPException as e:
            logger.error(
                f"HTTP ошибка при получении историй для {req_info.searched_username}: {e.detail} (попытка {attempt})"
            )
            if e.status_code == 503:  # Service temporarily blocked
                if attempt < max_retries:
                    delay = 30 + attempt * 10  # Увеличиваем задержку при блокировке
                    logger.info(f"Сервис заблокирован, ждем {delay} секунд...")
                    await asyncio.sleep(delay)
                    continue
                return {"error": "Service temporarily unavailable", "status": "service_blocked"}
            elif e.status_code == 400:  # API error
                return {"error": e.detail, "status": "api_error"}
            else:
                if attempt < max_retries:
                    await asyncio.sleep(1)
                    continue
                return {"error": e.detail, "status": "error"}
        except Exception as e:
            logger.error(
                f"Ошибка при получении историй для {req_info.searched_username}: {str(e)} (попытка {attempt})"
            )
            if attempt < max_retries:
                await asyncio.sleep(1)
                continue
            return {"error": str(e), "status": "error"}


@app.post("/api/start")
async def get_start(data_user: InitData, request: Request):
    # Проверяем rate limiting (максимум 2 запроса в 10 секунд)
    if not rate_limiter.is_allowed(data_user.user_id, "start", window_seconds=10, max_requests=2):
        logger.warning(f"Rate limit превышен для пользователя {data_user.user_id} (start)")
        return {"error": "Too many requests, please wait"}

    # Проверяем кеш
    cache_key = f"user_start_{data_user.user_id}"
    cached_result = rate_limiter.get_cached(cache_key)
    if cached_result:
        logger.debug(f"Возвращаем кешированные данные старта для пользователя {data_user.user_id}")
        return cached_result

    logger.info(f"Инициализация пользователя: {data_user.user_id} (@{data_user.username})")

    # Получаем IP адрес клиента
    client_ip = get_client_ip(dict(request.headers))
    logger.debug(f"IP адрес пользователя {data_user.user_id}: {client_ip}")

    await save_user(
        data_user.user_id,
        data_user.username,
        data_user.first_name,
        data_user.last_name,
        data_user.language_code,
        client_ip,
    )

    # Обновляем активность пользователя
    await update_user_activity(data_user.user_id)

    user_info = await get_user_notify(data_user.user_id)
    logger.debug(f"Информация о пользователе: {user_info}")

    # Кешируем результат
    rate_limiter.set_cache(cache_key, user_info)
    return user_info


@app.post("/api/subscription/prices")
async def get_all_subscription_prices():
    """
    Возвращает все доступные цены подписки для всех языков из базы данных
    """
    logger.info("Запрошены все цены подписки")
    subscriptions = await get_all_subscriptions()

    # Преобразуем в формат словаря для совместимости с фронтендом
    prices = {}
    for sub in subscriptions:
        prices[sub.language_code] = {
            "price": float(sub.price),
            "currency": sub.currency,
            "description": sub.description,
            "stars_amount": sub.stars_amount or convert_price_to_stars(sub.price, sub.currency),
        }

    return {"prices": prices}


@app.post("/api/user/notify")
async def get_notify(notify_data_user: NotifyData):
    logger.info(f"Изменение статуса уведомлений для пользователя {notify_data_user.user_id}")

    # Обновляем активность пользователя
    await update_user_activity(notify_data_user.user_id)

    user = await select_user(notify_data_user.user_id)

    # Проверяем подписку
    has_active_subscription = user and await check_user_subscription(notify_data_user.user_id)
    has_expired_subscription = user and user.subscription and user.subscription < datetime.utcnow()

    # Разрешаем изменение статуса уведомлений всем пользователям
    # Ограничения действуют только на саму отправку уведомлений, а не на настройки
    result = await change_notify(notify_data_user.user_id)

    if result:
        logger.info(
            f"Статус уведомлений успешно изменен для пользователя {notify_data_user.user_id}"
        )
    else:
        logger.warning(
            f"Не удалось изменить статус уведомлений для пользователя {notify_data_user.user_id}"
        )

    # Определяем статус пользователя для информирования фронтенда
    if has_active_subscription:
        status = "subscription_active"
    elif has_expired_subscription:
        status = "subscription_expired"
    else:
        trial_attempts = await get_trial_notify_attempts(notify_data_user.user_id)
        status = "trial_active" if trial_attempts > 0 else "trial_expired"

    return {
        "success": result,
        "status": status,
        "had_subscription": has_active_subscription or has_expired_subscription,
        "trial_attempts": await get_trial_notify_attempts(notify_data_user.user_id)
        if not has_active_subscription
        else None,
    }


@app.post("/api/detail")
async def get_detail(req_info_detail: DetailUser):
    logger.info(
        f"Запрос деталей для пользователя {req_info_detail.user_id}, highlight_id: {req_info_detail.highlight_id}"
    )

    # Обновляем активность пользователя
    await update_user_activity(req_info_detail.user_id)

    # Проверяем переменную окружения test
    if os.getenv("test") == "true":
        # Используем новую функцию для storynavigation.com
        info_storyviewer = await detail_req_to_storynavigation_sync(
            req_info_detail.user_id, req_info_detail.highlight_id, req_info_detail.username
        )
        # Проверяем результат
        if info_storyviewer is None:
            # Все прокси завершились ошибкой или возникла другая проблема
            logger.warning(
                f"Не удалось получить детали для {req_info_detail.username} из storynavigation.com, возвращаем пустой результат"
            )
            return {"items": []}
    else:
        # Используем обычную функцию для storyviewer.com
        info_storyviewer = await detail_req_to_storyviewer_sync(
            req_info_detail.user_id, req_info_detail.highlight_id, req_info_detail.username
        )

    logger.debug(f"Ответ от storyviewer: {info_storyviewer}")
    return info_storyviewer


@app.post("/api/webhook")
async def webhook(request: Request):  # request уже используется как имя аргумента
    client_ip = request.headers.get("X-Forwarded-For", request.client.host)
    try:
        client_ip_obj = ipaddress.ip_address(client_ip)
        if not any(
            client_ip_obj in ipaddress.ip_network(ip_net, strict=False) for ip_net in WHITE_LIST_IPS
        ):
            logger.warning(f"Ненадёжный IP {client_ip_obj} не в белом списке {WHITE_LIST_IPS}")
            return JSONResponse(status_code=403, content={"ok": False})
    except ValueError:
        logger.warning(f"Некорректный IP адрес: {client_ip}")
        return JSONResponse(status_code=400, content={"ok": False})

    update_json = await request.json()

    # ИСПРАВЛЕНО: Проверяем доступность Celery, если недоступен - обрабатываем напрямую
    try:
        # Пытаемся отправить в Celery
        celery_app.send_task("tasks.process_update", args=[update_json])
        logger.debug("Update sent to Celery worker")
    except Exception as celery_error:
        logger.warning(f"Celery недоступен ({celery_error}), обрабатываем webhook напрямую")

        # Fallback: Обрабатываем обновление напрямую без Celery
        try:
            from aiogram.types import Update

            update = Update.model_validate(update_json, context={"bot": bot})

            # Создаем background task для обработки без блокировки ответа
            import asyncio

            async def process_update_direct():
                try:
                    await dp.feed_update(bot, update)
                    logger.info("Webhook обработан напрямую (без Celery)")
                except Exception as e:
                    logger.error(f"Ошибка при прямой обработке webhook: {e}")

            # Запускаем обработку в фоне
            asyncio.create_task(process_update_direct())

        except Exception as direct_error:
            logger.error(f"Ошибка при прямой обработке webhook: {direct_error}")

    return JSONResponse(content={"ok": True})  # Немедленный ответ Telegram


# Удален endpoint /api/task/{task_id} - больше не нужен для пользовательских запросов
# так как убрали Celery из логики получения историй


@app.post("/api/delete_username")
async def clear_searched(data: dict = Body(...)):
    """
    Удаляет указанный username из списка searched_username для данного user_id.
    """
    user_id = data.get("user_id")
    username = data.get("username")
    if user_id is None or username is None:
        return {"success": False, "error": "user_id and username are required"}

    # Обновляем активность пользователя
    await update_user_activity(user_id)

    result = await clear_searched_usernames(user_id, username)
    if result:
        logger.info(f"username '{username}' удалён из searched_username пользователя {user_id}")
        return {"success": True}
    else:
        logger.warning(
            f"Не удалось удалить username '{username}' из searched_username пользователя {user_id}"
        )
        return {"success": False, "error": "User not found or username not in list"}


async def handle_telegram_payment_webhook(update_json: dict):
    """
    Обрабатывает webhook от Telegram Bot API (JSON)
    """
    # Пример базовой обработки pre_checkout_query
    if "pre_checkout_query" in update_json:
        pc_query = update_json["pre_checkout_query"]
        query_id = pc_query["id"]
        payload = pc_query["invoice_payload"]  # ваш payload при создании инвойса
        total_amount = pc_query["total_amount"]
        currency = pc_query["currency"]
        user_id = pc_query["from"]["id"]

        logger.info(
            f"Получен pre_checkout_query от пользователя {user_id} с payload: {payload}, суммой: {total_amount} {currency}"
        )

        # Здесь нужно выполнить необходимую валидацию (проверить payload, сумму и т.д.)
        # и ответить Telegram о готовности принять платеж.
        # Это делается через метод answerPreCheckoutQuery Bot API.
        # Вам потребуется доступ к объекту бота (например, app.state.bot или передать его)
        # Пример ответа об успехе (вам нужно будет использовать bot.answer_pre_checkout_query)
        # await bot.answer_pre_checkout_query(query_id, ok=True)
        logger.info(f"Отправлен положительный ответ на pre_checkout_query {query_id} (имитация)")
        return JSONResponse(content={"ok": True})  # Отвечаем Telegram, что запрос принят

    # Пример обработки successful_payment
    if "message" in update_json and "successful_payment" in update_json["message"]:
        successful_payment = update_json["message"]["successful_payment"]
        user_id = update_json["message"]["from"]["id"]
        currency = successful_payment["currency"]
        total_amount = successful_payment["total_amount"]
        invoice_payload = successful_payment["invoice_payload"]
        telegram_payment_charge_id = successful_payment["telegram_payment_charge_id"]
        provider_payment_charge_id = successful_payment["provider_payment_charge_id"]

        logger.info(
            f"Получен successful_payment от пользователя {user_id}: {total_amount} {currency}, payload: {invoice_payload}, Telegram Charge ID: {telegram_payment_charge_id}, Provider Charge ID: {provider_payment_charge_id}"
        )

        # Здесь должна быть логика выдачи подписки пользователю
        # Например, обновить статус подписки в базе данных для user_id

        # Получаем пользователя для проверки подписки
        user = await select_user(user_id)

        # Обновляем подписку, если она не активна или истекла
        if user and (user.subscription is None or user.subscription < datetime.utcnow()):
            subscription_end_date = datetime.utcnow() + timedelta(days=PROBATION_PERIOD_DAYS)
            await update_user_subscription(user_id, subscription_end_date)
            logger.info(
                f"Для пользователя {user_id} активирована подписка до {subscription_end_date}."
            )

            # Получаем пользователя из базы данных для определения языка
            user_data = await select_user(user_id)

            # Определяем сообщение в зависимости от языка пользователя
            if user_data and user_data.language_code:
                language_code = user_data.language_code

                # Словарь с сообщениями для разных языков
                messages = {
                    "ru": f"🎉 Поздравляем! Вы приобрели подписку на {PROBATION_PERIOD_DAYS} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. Наслаждайтесь!",
                    "en": f"🎉 Congratulations! You have purchased a subscription for {PROBATION_PERIOD_DAYS} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. Enjoy!",
                    "it": f"🎉 Congratulazioni! Hai acquistato un abbonamento per {PROBATION_PERIOD_DAYS} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. Divertiti!",
                    "uz": f"🎉 Табриклаймиз! Сиз {PROBATION_PERIOD_DAYS} кунлик обунани {subscription_end_date.strftime('%Y-%m-%d %H:%M')} гача сотиб олдингиз. Бахрини кўринг!",
                    "es": f"🎉 ¡Felicitaciones! Has comprado una suscripción por {PROBATION_PERIOD_DAYS} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. ¡Disfrútala!",
                }

                # Получаем сообщение для языка пользователя или используем русский по умолчанию
                message = messages.get(language_code, messages["ru"])
            else:
                # Если язык не определен, используем русский по умолчанию
                message = f"🎉 Поздравляем! Вы приобрели подписку на {PROBATION_PERIOD_DAYS} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')}. Наслаждайтесь!"

            try:
                await bot.send_message(chat_id=user_id, text=message)
            except Exception as e:
                logger.error(
                    f"Не удалось отправить сообщение пользователю {user_id} о подписке: {e}"
                )

        # Send success message through WebSocket if connection exists
        success_message = (
            f"Оплата успешно прошла! Ваша подписка активирована до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
            if user and user.subscription
            else "Оплата успешно прошла! Ваша подписка активирована."
        )

        # Send to specific user
        websocket_result = await manager.send_payment_success(user_id, success_message)
        if websocket_result:
            logger.info(
                f"Отправлено сообщение об успешной оплате через WebSocket пользователю {user_id}"
            )
        else:
            logger.warning(
                f"Не удалось отправить сообщение об успешной оплате через WebSocket пользователю {user_id}"
            )

        # Broadcast to all status connections
        broadcast_result = await manager.broadcast_payment_success(success_message)
        if broadcast_result:
            logger.info(
                "Отправлено сообщение об успешной оплате через WebSocket всем status-соединениям"
            )
        else:
            logger.warning(
                "Не удалось отправить сообщение об успешной оплате через WebSocket status-соединениям"
            )

        logger.info(
            f"Логика выдачи подписки для пользователя {user_id} с payload {invoice_payload} выполнена."
        )

        return JSONResponse(content={"ok": True})  # Отвечаем Telegram, что запрос обработан

    # Если обновление не pre_checkout_query и не successful_payment, но попало сюда
    logger.warning(f"Получен неизвестный тип обновления оплаты: {update_json}")
    return JSONResponse(content={"ok": False, "description": "Unknown payment update type"})


async def handle_robokassa_webhook(request: Request):
    """
    Обрабатывает webhook от Robokassa (form-data)
    """
    try:
        form_data = await request.form()

        # Извлекаем параметры из формы
        out_sum = form_data.get("OutSum")
        invid = form_data.get("InvId")
        signature_value = form_data.get("SignatureValue")
        shp_user_id = form_data.get("Shp_userId")  # Большая S!

        logger.info(
            f"Данные вебхука Robokassa: OutSum={out_sum}, InvId={invid}, SignatureValue={signature_value}, Shp_userId={shp_user_id}"
        )

        if not all([out_sum, invid, signature_value]):
            logger.warning("Недостаточно параметров в вебхуке Robokassa.")
            return PlainTextResponse("bad sign", status_code=400)

        # --- Вебхук: формирование строки для подписи строго по документации ---
        extra_params = {}
        if shp_user_id is not None:
            extra_params["Shp_userId"] = str(shp_user_id)
        extra_str = "".join(f":{k}={v}" for k, v in sorted(extra_params.items()))
        hash_string_check = f"{out_sum}:{invid}:{ROBOKASSA_PASSWORD_2}{extra_str}"
        calculated_signature = hashlib.sha256(hash_string_check.encode("utf-8")).hexdigest().upper()

        if calculated_signature == signature_value.upper():
            logger.info(
                f"Подпись Robokassa успешно верифицирована для InvId={invid}, OutSum={out_sum}, UserId={shp_user_id}."
            )

            # Идемпотентность: повторный вебхук с тем же InvId не должен дублировать зачисление
            from db_com import is_payment_processed

            if await is_payment_processed(invid):
                logger.info(f"Robokassa InvId={invid} уже обработан — пропускаем (идемпотентность)")
                return PlainTextResponse(f"OK{invid}")

            # Получаем пользователя
            user_id = int(shp_user_id)  # shp_user_id приходит как строка, преобразуем в int
            user = await select_user(user_id)

            if user:
                # Проверяем, есть ли у пользователя подписка или она истекла
                if user.subscription is None or user.subscription < datetime.utcnow():
                    subscription_end_date = datetime.utcnow() + timedelta(
                        days=PROBATION_PERIOD_DAYS
                    )
                    await update_user_subscription(user_id, subscription_end_date)
                    logger.info(
                        f"Для пользователя {user_id} активирована пробная подписка до {subscription_end_date}."
                    )
                    try:
                        await bot.send_message(
                            chat_id=user_id,
                            text=f"🎉 Поздравляем! Вам активирована пробная подписка на {PROBATION_PERIOD_DAYS} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Наслаждайтесь!",
                        )
                    except Exception as e:
                        logger.error(
                            f"Не удалось отправить сообщение пользователю {user_id} о пробной подписке: {e}"
                        )
                else:
                    logger.info(
                        f"У пользователя {user_id} уже есть активная подписка до {user.subscription}. Не активируем пробную."
                    )
            else:
                logger.warning(
                    f"Пользователь с Telegram ID {user_id} не найден при обработке вебхука Robokassa."
                )

            # Получаем дополнительные параметры
            fee = form_data.get("Fee")
            email = form_data.get("EMail")
            payment_method = form_data.get("PaymentMethod")
            inc_curr_label = form_data.get("IncCurrLabel")
            await save_payment(
                user_id=user_id,
                out_sum=out_sum,
                inv_id=invid,
                fee=fee,
                email=email,
                payment_method=payment_method,
                inc_curr_label=inc_curr_label,
                signature_value=signature_value,
                status="success",
                raw_data=dict(form_data),
            )

            # Send success message through WebSocket if connection exists
            success_message = (
                f"Оплата успешно прошла! Ваша подписка активирована до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
                if user and user.subscription
                else "Оплата успешно прошла! Ваша подписка активирована."
            )

            # Send to specific user
            websocket_result = await manager.send_payment_success(user_id, success_message)
            if websocket_result:
                logger.info(
                    f"Отправлено сообщение об успешной оплате через WebSocket пользователю {user_id}"
                )
            else:
                logger.warning(
                    f"Не удалось отправить сообщение об успешной оплате через WebSocket пользователю {user_id}"
                )

            # Broadcast to all status connections
            broadcast_result = await manager.broadcast_payment_success(success_message)
            if broadcast_result:
                logger.info(
                    "Отправлено сообщение об успешной оплате через WebSocket всем status-соединениям"
                )
            else:
                logger.warning(
                    "Не удалось отправить сообщение об успешной оплате через WebSocket status-соединениям"
                )

            return PlainTextResponse(f"OK{invid}")  # Robokassa ожидает "OK" + InvId
        else:
            logger.warning(
                f"Ошибка верификации подписи Robokassa для InvId={invid}. Calculated: {calculated_signature}, Received: {signature_value}"
            )
            return PlainTextResponse("bad sign", status_code=400)

    except Exception as e:
        logger.error(f"Ошибка при обработке вебхука Robokassa: {e}", exc_info=True)
        return PlainTextResponse("error", status_code=500)


async def handle_stripe_webhook(request: Request):
    """
    Обрабатывает webhook от Stripe
    """
    try:
        # Получаем тело запроса и подпись
        payload = await request.body()
        sig_header = request.headers.get("Stripe-Signature")

        if not STRIPE_WEBHOOK_SECRET:
            logger.error("STRIPE_WEBHOOK_SECRET не настроен")
            return PlainTextResponse("webhook secret not configured", status_code=500)

        # Проверяем подпись webhook
        try:
            event = stripe.Webhook.construct_event(payload, sig_header, STRIPE_WEBHOOK_SECRET)
        except ValueError as e:
            # Неверный payload
            logger.error(f"Неверный payload в Stripe webhook: {e}")
            return PlainTextResponse("invalid payload", status_code=400)
        except stripe.error.SignatureVerificationError as e:
            # Неверная подпись
            logger.error(f"Неверная подпись в Stripe webhook: {e}")
            return PlainTextResponse("invalid signature", status_code=400)

        logger.info(f"Получен Stripe webhook: {event['type']}")

        # Обрабатываем событие payment_intent.succeeded
        if event["type"] == "payment_intent.succeeded":
            payment_intent = event["data"]["object"]

            # Извлекаем данные из metadata
            user_id = payment_intent["metadata"].get("user_id")
            country = payment_intent["metadata"].get("country", "Unknown")
            language = payment_intent["metadata"].get("language", "en")

            if not user_id:
                logger.error(f"Отсутствует user_id в metadata PaymentIntent {payment_intent['id']}")
                return PlainTextResponse("missing user_id", status_code=400)

            user_id = int(user_id)
            amount = payment_intent["amount"]
            currency = payment_intent["currency"].upper()
            description = payment_intent["description"] or "StoryCheck Subscription"

            logger.info(
                f"Stripe платеж успешен: PaymentIntent={payment_intent['id']}, Amount={amount} {currency}, User={user_id}"
            )

            # Получаем пользователя
            user = await select_user(user_id)

            if user:
                # Проверяем, есть ли у пользователя подписка или она истекла
                if user.subscription is None or user.subscription < datetime.utcnow():
                    subscription_end_date = datetime.utcnow() + timedelta(
                        days=PROBATION_PERIOD_DAYS
                    )
                    await update_user_subscription(user_id, subscription_end_date)
                    logger.info(
                        f"Для пользователя {user_id} активирована подписка до {subscription_end_date} (Stripe)."
                    )
                    try:
                        await bot.send_message(
                            chat_id=user_id,
                            text=f"🎉 Congratulations! Your subscription has been activated for {PROBATION_PERIOD_DAYS} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Enjoy!",
                        )
                    except Exception as e:
                        logger.error(
                            f"Не удалось отправить сообщение пользователю {user_id} о подписке (Stripe): {e}"
                        )
                        await handle_bot_blocked_error(user_id, e)
                else:
                    logger.info(
                        f"У пользователя {user_id} уже есть активная подписка до {user.subscription}. Не активируем новую."
                    )
            else:
                logger.warning(
                    f"Пользователь с Telegram ID {user_id} не найден при обработке Stripe webhook."
                )

            # Сохраняем платеж в базу данных
            await save_payment(
                user_id=user_id,
                out_sum=f"{amount / 100:.2f}",  # Конвертируем центы в основную валюту
                inv_id=payment_intent["id"],
                fee="0",  # Stripe не предоставляет fee в webhook
                email="",  # Email может быть недоступен в webhook
                payment_method="stripe",
                inc_curr_label=currency,
                signature_value=sig_header,
                status="success",
                raw_data={
                    "payment_intent_id": payment_intent["id"],
                    "amount": amount,
                    "currency": currency,
                    "description": description,
                    "metadata": payment_intent["metadata"],
                },
            )

            # Отправляем успешное сообщение через WebSocket
            success_message = (
                f"Payment successful! Your subscription is activated until {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
                if user and user.subscription
                else "Payment successful! Your subscription is activated."
            )

            # Send to specific user
            websocket_result = await manager.send_payment_success(user_id, success_message)
            if websocket_result:
                logger.info(
                    f"Отправлено сообщение об успешной оплате Stripe через WebSocket пользователю {user_id}"
                )
            else:
                logger.warning(
                    f"Не удалось отправить сообщение об успешной оплате Stripe через WebSocket пользователю {user_id}"
                )

            # Broadcast to all status connections
            broadcast_result = await manager.broadcast_payment_success(success_message)
            if broadcast_result:
                logger.info(
                    "Отправлено сообщение об успешной оплате Stripe через WebSocket всем status-соединениям"
                )
            else:
                logger.warning(
                    "Не удалось отправить сообщение об успешной оплате Stripe через WebSocket status-соединениям"
                )

        # Обрабатываем неудачную оплату
        elif event["type"] == "payment_intent.payment_failed":
            payment_intent = event["data"]["object"]

            # Извлекаем данные из metadata
            user_id = payment_intent["metadata"].get("user_id")

            if user_id:
                user_id = int(user_id)
                amount = payment_intent["amount"] / 100  # Конвертируем обратно из центов
                currency = payment_intent["currency"].upper()
                payment_intent_id = payment_intent["id"]

                # Получаем причину ошибки
                last_payment_error = payment_intent.get("last_payment_error", {})
                failure_reason = last_payment_error.get("message", "Unknown error")
                failure_code = last_payment_error.get("code", "unknown")

                # Логируем неудачную оплату
                logger.warning(
                    f"Stripe payment failed for user {user_id}, payment_intent: {payment_intent_id}, reason: {failure_reason}"
                )

                # Уведомляем администраторов
                await notify_admins_stripe_payment_failed(
                    amount=f"{amount:.2f} {currency}",
                    payment_intent_id=payment_intent_id,
                    user_id=user_id,
                    reason=f"{failure_code}: {failure_reason}",
                    raw_data=payment_intent,
                )

                # Сохраняем неудачный платеж в базу данных
                await save_payment(
                    user_id=user_id,
                    out_sum=f"{amount:.2f}",
                    inv_id=payment_intent_id,
                    fee="0",
                    email="",
                    payment_method="stripe",
                    inc_curr_label=currency,
                    signature_value=sig_header,
                    status="failed",
                    raw_data={
                        "payment_intent_id": payment_intent_id,
                        "amount": payment_intent["amount"],
                        "currency": currency,
                        "failure_reason": failure_reason,
                        "failure_code": failure_code,
                        "metadata": payment_intent["metadata"],
                    },
                )
            else:
                logger.error(
                    f"Отсутствует user_id в metadata для неудачного PaymentIntent {payment_intent['id']}"
                )

            return PlainTextResponse("payment_failed")

        else:
            logger.info(f"Необработанное событие Stripe: {event['type']}")

        return PlainTextResponse("success")

    except Exception as e:
        logger.error(f"Ошибка при обработке Stripe webhook: {e}", exc_info=True)
        return PlainTextResponse("error", status_code=500)


async def handle_ton_webhook(request: Request):
    """
    Обрабатывает webhook от TON Connect
    """
    try:
        # Получаем JSON данные из запроса
        webhook_data = await request.json()

        logger.info(f"Получен TON webhook: {webhook_data}")

        # Извлекаем данные из webhook
        transaction_hash = webhook_data.get("transaction_hash")
        amount = webhook_data.get("amount")  # Сумма в nanoTON
        payload = webhook_data.get("payload")  # Закодированный payload
        status = webhook_data.get("status", "success")

        if not all([transaction_hash, amount, payload]):
            logger.error("Недостаточно данных в TON webhook")
            return JSONResponse(status_code=400, content={"error": "Missing required fields"})

        # Декодируем payload
        try:
            import base64

            decoded_payload = base64.b64decode(payload).decode()
            payment_data = json.loads(decoded_payload)
        except Exception as e:
            logger.error(f"Ошибка декодирования payload TON: {e}")
            return JSONResponse(status_code=400, content={"error": "Invalid payload"})

        # Извлекаем данные пользователя
        user_id = payment_data.get("user_id")
        description = payment_data.get("description", "TON Payment")
        transaction_id = payment_data.get("transaction_id")

        if not user_id:
            logger.error("Отсутствует user_id в payload TON")
            return JSONResponse(status_code=400, content={"error": "Missing user_id"})

        user_id = int(user_id)
        amount_in_ton = int(amount) / 1_000_000_000  # Конвертируем nanoTON в TON

        logger.info(
            f"TON платеж успешен: Hash={transaction_hash}, Amount={amount_in_ton} TON, User={user_id}"
        )

        # On-chain проверка перед активацией (fail-closed)
        if not await verify_ton_transaction(transaction_hash, amount_in_ton):
            logger.error(f"TON транзакция не прошла on-chain проверку: {transaction_hash}")
            return JSONResponse(status_code=400, content={"error": "TON transaction not verified"})

        # Получаем пользователя
        user = await select_user(user_id)

        if user:
            # Проверяем, есть ли у пользователя подписка или она истекла
            if user.subscription is None or user.subscription < datetime.utcnow():
                subscription_end_date = datetime.utcnow() + timedelta(days=PROBATION_PERIOD_DAYS)
                await update_user_subscription(user_id, subscription_end_date)
                logger.info(
                    f"Для пользователя {user_id} активирована подписка до {subscription_end_date} (TON)."
                )

                # Определяем сообщение в зависимости от языка пользователя
                language_code = user.language_code or "en"
                messages = {
                    "ru": f"🎉 Поздравляем! Ваша подписка активирована на {PROBATION_PERIOD_DAYS} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Наслаждайтесь!",
                    "en": f"🎉 Congratulations! Your subscription has been activated for {PROBATION_PERIOD_DAYS} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Enjoy!",
                    "es": f"🎉 ¡Felicitaciones! Tu suscripción ha sido activada por {PROBATION_PERIOD_DAYS} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. ¡Disfrútala!",
                    "it": f"🎉 Congratulazioni! Il tuo abbonamento è stato attivato per {PROBATION_PERIOD_DAYS} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Divertiti!",
                    "uz": f"🎉 Табриклаймиз! Сизнинг обунангиз {PROBATION_PERIOD_DAYS} кунга {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC гача фаоллаштирилди. Бахр олинг!",
                }

                message = messages.get(language_code, messages["en"])

                try:
                    await bot.send_message(chat_id=user_id, text=message)
                except Exception as e:
                    logger.error(
                        f"Не удалось отправить сообщение пользователю {user_id} о подписке (TON): {e}"
                    )
                    await handle_bot_blocked_error(user_id, e)
            else:
                logger.info(
                    f"У пользователя {user_id} уже есть активная подписка до {user.subscription}. Не активируем новую."
                )
        else:
            logger.warning(
                f"Пользователь с Telegram ID {user_id} не найден при обработке TON webhook."
            )

        # Сохраняем платеж в базу данных
        await save_payment(
            user_id=user_id,
            out_sum=f"{amount_in_ton:.9f}",  # Сохраняем с точностью до nanoTON
            inv_id=transaction_id or transaction_hash,
            fee="0",  # TON не предоставляет fee в webhook
            email="",
            payment_method="ton",
            inc_curr_label="TON",
            signature_value=transaction_hash,
            status="success",
            raw_data={
                "transaction_hash": transaction_hash,
                "amount_nanoton": amount,
                "amount_ton": amount_in_ton,
                "description": description,
                "payload": payment_data,
                "webhook_data": webhook_data,
            },
        )

        # Отправляем успешное сообщение через WebSocket
        success_message = (
            f"TON payment successful! Your subscription is activated until {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
            if user and user.subscription
            else "TON payment successful! Your subscription is activated."
        )

        # Send to specific user
        websocket_result = await manager.send_payment_success(user_id, success_message)
        if websocket_result:
            logger.info(
                f"Отправлено сообщение об успешной оплате TON через WebSocket пользователю {user_id}"
            )
        else:
            logger.warning(
                f"Не удалось отправить сообщение об успешной оплате TON через WebSocket пользователю {user_id}"
            )

        # Broadcast to all status connections
        broadcast_result = await manager.broadcast_payment_success(success_message)
        if broadcast_result:
            logger.info(
                "Отправлено сообщение об успешной оплате TON через WebSocket всем status-соединениям"
            )
        else:
            logger.warning(
                "Не удалось отправить сообщение об успешной оплате TON через WebSocket status-соединениям"
            )

        return JSONResponse(content={"status": "success"})

    except Exception as e:
        logger.error(f"Ошибка при обработке TON webhook: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": "Internal server error"})


async def handle_telegram_stars_webhook(update_json: dict):
    """
    Обрабатывает webhook от Telegram Stars.
    """
    try:
        logger.info(f"Обработка Telegram Stars webhook: {update_json}")

        # Обрабатываем pre_checkout_query
        if "pre_checkout_query" in update_json:
            pre_checkout = update_json["pre_checkout_query"]
            query_id = pre_checkout["id"]
            user_id = pre_checkout["from"]["id"]
            total_amount = pre_checkout["total_amount"]
            currency = pre_checkout["currency"]
            invoice_payload = pre_checkout["invoice_payload"]

            logger.info(f"Pre-checkout query: user_id={user_id}, amount={total_amount} {currency}")

            try:
                # Парсим payload - поддерживаем как новый сокращенный, так и старый полный формат
                payment_id = None
                try:
                    payload_data = json.loads(invoice_payload)
                    # Новый сокращенный формат
                    payment_id = payload_data.get("pid")
                    if not payment_id:
                        # Старый полный формат
                        payment_id = payload_data.get("payment_id")
                except json.JSONDecodeError:
                    # Простая строка payload - извлекаем payment_id из базы по user_id
                    logger.info(f"Простой payload: {invoice_payload}, ищем по user_id: {user_id}")

                if not payment_id:
                    # Ищем последний платеж для этого пользователя
                    from db_com import get_telegram_stars_payments_by_user

                    payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
                    if payments:
                        latest_payment = payments[0]
                        payment_id = latest_payment["payment_id"]
                    else:
                        payment_id = None

                if not payment_id:
                    logger.error(
                        f"Не удалось найти payment_id для user_id={user_id}, payload: {invoice_payload}"
                    )
                    await bot.answer_pre_checkout_query(
                        query_id, ok=False, error_message="Invalid payload"
                    )
                    return

                # Проверяем платеж в базе данных
                payment = await get_telegram_stars_payment(payment_id)

                if (
                    payment
                    and payment["user_id"] == user_id
                    and payment["stars_amount"] == total_amount
                ):
                    # Валидация прошла успешно
                    await bot.answer_pre_checkout_query(query_id, ok=True)
                    logger.info(f"Pre-checkout query одобрен: payment_id={payment_id}")
                else:
                    # Валидация не прошла
                    await bot.answer_pre_checkout_query(
                        query_id, ok=False, error_message="Invalid payment details"
                    )
                    logger.warning(f"Pre-checkout query отклонен: payment_id={payment_id}")

            except Exception as e:
                logger.error(f"Ошибка обработки pre-checkout query: {e}")
                await bot.answer_pre_checkout_query(
                    query_id, ok=False, error_message="Server error"
                )

        # Обрабатываем successful_payment
        elif "message" in update_json and "successful_payment" in update_json["message"]:
            message = update_json["message"]
            successful_payment = message["successful_payment"]
            user_id = message["from"]["id"]

            currency = successful_payment["currency"]
            total_amount = successful_payment["total_amount"]
            invoice_payload = successful_payment["invoice_payload"]
            telegram_charge_id = successful_payment["telegram_payment_charge_id"]
            provider_charge_id = successful_payment.get("provider_payment_charge_id")

            logger.info(
                f"Успешный Telegram Stars платеж: user_id={user_id}, amount={total_amount} {currency}"
            )

            try:
                # Парсим payload
                payload_data = json.loads(invoice_payload)
                payment_id = payload_data.get("payment_id")
                original_price = payload_data.get("original_price")

                # Обновляем статус платежа
                await update_telegram_stars_payment_status(
                    payment_id=payment_id,
                    status="success",
                    telegram_charge_id=telegram_charge_id,
                    provider_charge_id=provider_charge_id,
                )

                # Активируем подписку
                await activate_subscription_for_stars_payment(user_id, original_price or 0)

                logger.info(f"Подписка активирована для пользователя {user_id} (Telegram Stars)")

            except Exception as e:
                logger.error(f"Ошибка обработки successful_payment: {e}")

        return JSONResponse(content={"ok": True})

    except Exception as e:
        logger.error(f"Ошибка обработки Telegram Stars webhook: {e}")
        return JSONResponse(status_code=500, content={"ok": False})


@app.post("/api/payment/webhook")
async def payment_webhook(request: Request):
    client_ip = request.headers.get("X-Forwarded-For", request.client.host)
    content_type = request.headers.get("Content-Type", "")
    stripe_signature = request.headers.get("Stripe-Signature")
    user_agent = request.headers.get("User-Agent", "")

    logger.info(
        f"Получен webhook payment от IP: {client_ip}, Content-Type: {content_type}, Stripe-Signature: {'есть' if stripe_signature else 'нет'}, User-Agent: {user_agent}"
    )

    # Определяем тип webhook
    is_robokassa = "application/x-www-form-urlencoded" in content_type
    is_stripe = stripe_signature is not None
    is_ton = "ton" in user_agent.lower() or "ton-connect" in user_agent.lower()
    is_telegram_stars = False
    is_telegram = not is_robokassa and not is_stripe and not is_ton

    # Проверяем, является ли это Telegram Stars webhook
    if is_telegram:
        try:
            update_json = await request.json()
            if "pre_checkout_query" in update_json or (
                "message" in update_json and "successful_payment" in update_json.get("message", {})
            ):
                is_telegram_stars = True
                is_telegram = False
        except Exception:
            pass  # Если не удалось парсить JSON, продолжаем как обычный Telegram webhook

    # Выбираем соответствующий белый список IP
    if is_robokassa:
        white_list = WHITE_LIST_IPS_ROBOKASSA
    elif is_stripe:
        # Для Stripe не проверяем IP, так как они используют подпись
        white_list = None
    elif is_ton:
        # Для TON не проверяем IP, так как используем подпись транзакции
        white_list = None
    elif is_telegram_stars:
        white_list = WHITE_LIST_IPS  # Telegram Stars
    else:
        white_list = WHITE_LIST_IPS  # Telegram

    # Проверяем IP если это не Stripe и не TON
    if white_list is not None:
        try:
            client_ip_obj = ipaddress.ip_address(client_ip)
            if is_robokassa:
                # Для Robokassa проверяем точное соответствие IP
                if str(client_ip_obj) not in white_list:
                    logger.warning(
                        f"Ненадёжный IP {client_ip_obj} не в белом списке Robokassa {white_list}"
                    )
                    return PlainTextResponse("bad request", status_code=403)
            else:
                # Для Telegram проверяем подсети
                if not any(
                    client_ip_obj in ipaddress.ip_network(ip_net, strict=False)
                    for ip_net in white_list
                ):
                    logger.warning(
                        f"Ненадёжный IP {client_ip_obj} не в белом списке Telegram {white_list}"
                    )
                    return JSONResponse(status_code=403, content={"ok": False})
        except ValueError:
            logger.warning(f"Некорректный IP адрес: {client_ip}")
            return (
                JSONResponse(status_code=400, content={"ok": False})
                if not is_robokassa
                else PlainTextResponse("bad request", status_code=400)
            )

    # Обработка данных в зависимости от типа webhook
    if is_stripe:
        logger.info("Обработка webhook от Stripe")
        return await handle_stripe_webhook(request)
    elif is_robokassa:
        logger.info("Обработка webhook от Robokassa (form-data)")
        return await handle_robokassa_webhook(request)
    elif is_ton:
        logger.info("Обработка webhook от TON Connect")
        return await handle_ton_webhook(request)
    elif is_telegram_stars:
        logger.info("Обработка webhook от Telegram Stars")
        return await handle_telegram_stars_webhook(update_json)
    else:
        logger.info("Обработка webhook от Telegram (JSON)")
        try:
            if "update_json" not in locals():
                update_json = await request.json()
            logger.info(f"Получен вебхук оплаты от Telegram: {update_json}")
        except Exception as e:
            logger.error(f"Ошибка парсинга JSON: {e}")
            return JSONResponse(status_code=400, content={"ok": False, "error": "Invalid JSON"})

        # Обработка Telegram данных после успешного парсинга JSON
        return await handle_telegram_payment_webhook(update_json)


@app.post("/api/payment/robokassa/create")
async def create_robokassa_payment(request: Request):
    """
    Генерирует параметры для оплаты через Robokassa на основе данных от фронтенда.
    Использует переданные цену, валюту и описание.
    """
    # Получаем и валидируем данные
    try:
        raw_data = await request.json()
        payment_data = CreateRobokassaPayment(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации платежных данных: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки запроса платежа: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Обновляем активность пользователя
    await update_user_activity(payment_data.user_id)

    # Проверяем подписку пользователя
    user = await select_user(payment_data.user_id)
    if user and await check_user_subscription(payment_data.user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(
            f"Пользователь {payment_data.user_id} уже имеет активную подписку до {subscription_expires}"
        )
        return {
            "status": "subscription_active",
            "message": "У вас уже есть активная подписка",
            "subscription_expires": subscription_expires,
            "has_subscription": True,
        }

    # Проверяем конфигурацию Robokassa
    if not ROBOKASSA_MERCHANT_LOGIN or not ROBOKASSA_PASSWORD_1:
        logger.error("Не сконфигурированы учетные данные Robokassa")
        raise HTTPException(status_code=500, detail="Robokassa credentials not configured")

    # Создаем платеж
    out_sum = payment_data.price
    currency = payment_data.currency
    description = payment_data.description
    invid = int(time.time())
    out_sum_str = f"{out_sum:.2f}"

    # Формируем подпись
    extra_params = {"Shp_userId": str(payment_data.user_id)}
    extra_str = "".join(f":{k}={v}" for k, v in sorted(extra_params.items()))
    hash_string = f"{ROBOKASSA_MERCHANT_LOGIN}:{out_sum_str}:{invid}:{currency}:{ROBOKASSA_PASSWORD_1}{extra_str}"
    calculated_signature = hashlib.sha256(hash_string.encode("utf-8")).hexdigest().upper()

    # Формируем параметры платежа
    payment_params = {
        "MerchantLogin": ROBOKASSA_MERCHANT_LOGIN,
        "OutSum": out_sum_str,
        "InvId": invid,
        "Description": description,
        "OutSumCurrency": currency,
        "Shp_userId": payment_data.user_id,
        "Culture": payment_data.culture,
        "Encoding": "utf-8",
        "SignatureValue": calculated_signature,
    }

    if ROBOKASSA_IS_TEST:
        payment_params["IsTest"] = 1

    logger.info(
        f"Создан платеж Robokassa: InvId={invid}, Sum={out_sum} {currency}, User={payment_data.user_id}"
    )
    return payment_params


@app.post("/api/payment/stripe/create-payment-intent")
async def create_stripe_payment_intent(request: Request):
    """
    Создает PaymentIntent для оплаты через Stripe на основе данных от фронтенда.
    Использует переданные цену, валюту и описание.
    """
    # Получаем и валидируем данные
    try:
        raw_data = await request.json()
        payment_data = CreateStripePayment(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации платежных данных Stripe: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки запроса платежа Stripe: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Обновляем активность пользователя
    await update_user_activity(payment_data.user_id)

    # Проверяем подписку пользователя
    user = await select_user(payment_data.user_id)
    if user and await check_user_subscription(payment_data.user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(
            f"Пользователь {payment_data.user_id} уже имеет активную подписку до {subscription_expires}"
        )
        return {
            "status": "subscription_active",
            "message": "У вас уже есть активную подписку",
            "subscription_expires": subscription_expires,
            "has_subscription": True,
        }

    # Проверяем конфигурацию Stripe
    if not STRIPE_SECRET_KEY:
        logger.error("Не сконфигурированы учетные данные Stripe")
        raise HTTPException(status_code=500, detail="Stripe credentials not configured")

    try:
        # Конвертируем цену в центы (Stripe работает с наименьшими единицами валюты).
        # round(), а не int(): int() усекает (например 19.99 -> 1998 = недозаряд на 1 цент).
        amount_in_cents = round(payment_data.price * 100)

        # Создаем PaymentIntent
        payment_intent = stripe.PaymentIntent.create(
            amount=amount_in_cents,
            currency=payment_data.currency.lower(),
            description=payment_data.description,
            metadata={
                "user_id": str(payment_data.user_id),
                "country": payment_data.country,
                "language": payment_data.language,
            },
            automatic_payment_methods={
                "enabled": True,
            },
        )

        logger.info(
            f"Создан PaymentIntent Stripe: ID={payment_intent.id}, Amount={amount_in_cents} {payment_data.currency}, User={payment_data.user_id}"
        )

        return {
            "client_secret": payment_intent.client_secret,
            "payment_intent_id": payment_intent.id,
            "amount": amount_in_cents,
            "currency": payment_data.currency.lower(),
            "status": payment_intent.status,
        }

    except stripe.error.StripeError as e:
        logger.error(f"Ошибка Stripe при создании PaymentIntent: {e}")
        raise HTTPException(status_code=400, detail="Payment processing failed")
    except Exception as e:
        logger.error(f"Неожиданная ошибка при создании PaymentIntent: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@app.post("/api/ton-payment/notify")
async def notify_ton_payment(request: Request):
    """
    Уведомляет сервер о завершенной TON транзакции от фронтенда.
    Этот эндпоинт вызывается после успешного выполнения транзакции через TON Connect.
    """
    # Получаем и валидируем данные
    try:
        raw_data = await request.json()
        notification_data = TonPaymentNotification(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации уведомления TON: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки уведомления TON: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Обновляем активность пользователя
    await update_user_activity(notification_data.user_id)

    # Проверяем подписку пользователя
    user = await select_user(notification_data.user_id)
    if user and await check_user_subscription(notification_data.user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(
            f"Пользователь {notification_data.user_id} уже имеет активную подписку до {subscription_expires}"
        )
        return {
            "status": "subscription_active",
            "message": "У вас уже есть активную подписку",
            "subscription_expires": subscription_expires,
            "has_subscription": True,
        }

    try:
        transaction_hash = notification_data.transaction.get("hash", "")
        transaction_boc = notification_data.transaction.get("boc", "")

        if not transaction_hash:
            logger.error("Отсутствует hash транзакции в уведомлении")
            raise HTTPException(status_code=400, detail="Missing transaction hash")

        logger.info(
            f"Получено уведомление о TON транзакции: Hash={transaction_hash}, Amount={notification_data.amount} TON, User={notification_data.user_id}"
        )

        # On-chain проверка перед активацией (fail-closed)
        if not await verify_ton_transaction(
            transaction_hash, getattr(notification_data, "price", 0)
        ):
            logger.error(f"TON транзакция не прошла on-chain проверку: {transaction_hash}")
            raise HTTPException(status_code=400, detail="TON transaction not verified")

        # Активируем подписку
        if user:
            # Проверяем, есть ли у пользователя подписка или она истекла
            if user.subscription is None or user.subscription < datetime.utcnow():
                subscription_end_date = datetime.utcnow() + timedelta(days=PROBATION_PERIOD_DAYS)
                await update_user_subscription(notification_data.user_id, subscription_end_date)
                logger.info(
                    f"Для пользователя {notification_data.user_id} активирована подписка до {subscription_end_date} (TON фронтенд)."
                )

                # Определяем сообщение в зависимости от языка пользователя
                language_code = user.language_code or "en"
                messages = {
                    "ru": f"🎉 Поздравляем! Ваша подписка активирована на {PROBATION_PERIOD_DAYS} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Наслаждайтесь!",
                    "en": f"🎉 Congratulations! Your subscription has been activated for {PROBATION_PERIOD_DAYS} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Enjoy!",
                    "es": f"🎉 ¡Felicitaciones! Tu suscripción ha sido activada por {PROBATION_PERIOD_DAYS} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. ¡Disfrútala!",
                    "it": f"🎉 Congratulazioni! Il tuo abbonamento è stato attivato per {PROBATION_PERIOD_DAYS} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Divertiti!",
                    "uz": f"🎉 Табриклаймиз! Сизнинг обунангиз {PROBATION_PERIOD_DAYS} кунга {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC гача фаоллаштирилди. Бахр олинг!",
                }

                message = messages.get(language_code, messages["en"])

                try:
                    await bot.send_message(chat_id=notification_data.user_id, text=message)
                except Exception as e:
                    logger.error(
                        f"Не удалось отправить сообщение пользователю {notification_data.user_id} о подписке (TON фронтенд): {e}"
                    )
                    await handle_bot_blocked_error(notification_data.user_id, e)
            else:
                logger.info(
                    f"У пользователя {notification_data.user_id} уже есть активная подписка до {user.subscription}. Не активируем новую."
                )
        else:
            logger.warning(
                f"Пользователь с Telegram ID {notification_data.user_id} не найден при обработке TON уведомления."
            )
            raise HTTPException(status_code=404, detail="User not found")

        # Сохраняем платеж в базу данных
        await save_payment(
            user_id=notification_data.user_id,
            out_sum=f"{notification_data.amount:.9f}",  # Сохраняем с точностью до nanoTON
            inv_id=f"ton_frontend_{int(time.time())}",
            fee="0",
            email="",
            payment_method="ton_frontend",
            inc_curr_label="TON",
            signature_value=transaction_hash,
            status="success",
            raw_data={
                "transaction_hash": transaction_hash,
                "transaction_boc": transaction_boc,
                "amount_ton": notification_data.amount,
                "price": notification_data.price,
                "source": "frontend_notification",
                "transaction_data": notification_data.transaction,
            },
        )

        # Отправляем успешное сообщение через WebSocket
        success_message = (
            f"TON payment successful! Your subscription is activated until {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
            if user and user.subscription
            else "TON payment successful! Your subscription is activated."
        )

        # Send to specific user
        websocket_result = await manager.send_payment_success(
            notification_data.user_id, success_message
        )
        if websocket_result:
            logger.info(
                f"Отправлено сообщение об успешной оплате TON через WebSocket пользователю {notification_data.user_id}"
            )
        else:
            logger.warning(
                f"Не удалось отправить сообщение об успешной оплате TON через WebSocket пользователю {notification_data.user_id}"
            )

        # Broadcast to all status connections
        broadcast_result = await manager.broadcast_payment_success(success_message)
        if broadcast_result:
            logger.info(
                "Отправлено сообщение об успешной оплате TON через WebSocket всем status-соединениям"
            )
        else:
            logger.warning(
                "Не удалось отправить сообщение об успешной оплате TON через WebSocket status-соединениям"
            )

        return {
            "status": "success",
            "message": "Payment processed successfully",
            "subscription_expires": user.subscription.isoformat()
            if user and user.subscription
            else None,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Неожиданная ошибка при обработке уведомления TON: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


async def notify_admins_payment_failed(
    out_sum: str, invid: str, user_id: int, reason: str, raw_data: dict = None
):
    """
    Отправляет уведомление администраторам о неудачной оплате
    """
    try:
        # Формируем сообщение для админов
        admin_message = (
            "🚨 <b>НЕУДАЧНАЯ ОПЛАТА ROBOKASSA</b>\n\n"
            f"💰 <b>Сумма:</b> {out_sum}\n"
            f"📝 <b>InvId:</b> {invid}\n"
            f"👤 <b>Пользователь:</b> {user_id}\n"
            f"❌ <b>Причина:</b> {reason}\n"
            f"⏰ <b>Время:</b> {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
        )

        if raw_data:
            admin_message += f"\n📋 <b>Данные:</b>\n<code>{raw_data}</code>"

        # Отправляем всем администраторам
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(chat_id=admin_id, text=admin_message, parse_mode="HTML")
                logger.info(f"Уведомление о неудачной оплате отправлено администратору {admin_id}")
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления администратору {admin_id}: {e}")
                # Используем универсальную функцию для обработки блокировки
                await handle_bot_blocked_error(admin_id, e)

        return True

    except Exception as e:
        logger.error(f"Ошибка при отправке уведомлений администраторам о неудачной оплате: {e}")
        return False


async def notify_admins_stripe_payment_failed(
    amount: str, payment_intent_id: str, user_id: int, reason: str, raw_data: dict = None
):
    """
    Отправляет уведомление администраторам о неудачной оплате Stripe
    """
    try:
        # Формируем сообщение для админов
        admin_message = (
            "🚨 <b>НЕУДАЧНАЯ ОПЛАТА STRIPE</b>\n\n"
            f"💰 <b>Сумма:</b> {amount}\n"
            f"📝 <b>PaymentIntent ID:</b> {payment_intent_id}\n"
            f"👤 <b>Пользователь:</b> {user_id}\n"
            f"❌ <b>Причина:</b> {reason}\n"
            f"⏰ <b>Время:</b> {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
        )

        if raw_data:
            admin_message += f"\n📋 <b>Данные:</b>\n<code>{json.dumps(raw_data, indent=2, ensure_ascii=False)}</code>"

        # Отправляем всем администраторам
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(chat_id=admin_id, text=admin_message, parse_mode="HTML")
                logger.info(
                    f"Уведомление о неудачной оплате Stripe отправлено администратору {admin_id}"
                )
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления Stripe администратору {admin_id}: {e}")
                # Используем универсальную функцию для обработки блокировки
                await handle_bot_blocked_error(admin_id, e)

        return True

    except Exception as e:
        logger.error(
            f"Ошибка при отправке уведомлений администраторам о неудачной оплате Stripe: {e}"
        )
        return False


async def notify_admins_ton_payment_failed(
    amount: str, transaction_id: str, user_id: int, reason: str, raw_data: dict = None
):
    """
    Отправляет уведомление администраторам о неудачной оплате TON
    """
    try:
        # Формируем сообщение для админов
        admin_message = (
            "🚨 <b>НЕУДАЧНАЯ ОПЛАТА TON</b>\n\n"
            f"💰 <b>Сумма:</b> {amount}\n"
            f"📝 <b>Transaction ID:</b> {transaction_id}\n"
            f"👤 <b>Пользователь:</b> {user_id}\n"
            f"❌ <b>Причина:</b> {reason}\n"
            f"⏰ <b>Время:</b> {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
        )

        if raw_data:
            admin_message += f"\n📋 <b>Данные:</b>\n<code>{json.dumps(raw_data, indent=2, ensure_ascii=False)}</code>"

        # Отправляем всем администраторам
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(chat_id=admin_id, text=admin_message, parse_mode="HTML")
                logger.info(
                    f"Уведомление о неудачной оплате TON отправлено администратору {admin_id}"
                )
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления TON администратору {admin_id}: {e}")
                # Используем универсальную функцию для обработки блокировки
                await handle_bot_blocked_error(admin_id, e)

        return True

    except Exception as e:
        logger.error(f"Ошибка при отправке уведомлений администраторам о неудачной оплате TON: {e}")
        return False


@app.post("/api/payment/robokassa/webhook")
async def robokassa_webhook(request: Request):
    logger.info("Получен вебхук Robokassa.")
    # Проверка IP адреса Robokassa
    client_ip = request.headers.get("X-Forwarded-For", request.client.host)
    try:
        client_ip_obj = ipaddress.ip_address(client_ip)
        if str(client_ip_obj) not in WHITE_LIST_IPS_ROBOKASSA:
            logger.warning(
                f"Ненадёжный IP {client_ip_obj} не в белом списке Robokassa {WHITE_LIST_IPS_ROBOKASSA}"
            )
            # Уведомляем администраторов о подозрительном IP
            await notify_admins_payment_failed(
                out_sum="N/A",
                invid="N/A",
                user_id=0,
                reason=f"Подозрительный IP {client_ip_obj} не в белом списке Robokassa",
                raw_data={"ip": str(client_ip_obj), "headers": dict(request.headers)},
            )
            return PlainTextResponse("bad request", status_code=403)
    except ValueError:
        logger.warning(f"Некорректный IP адрес: {client_ip}")
        return PlainTextResponse("bad request", status_code=400)

    try:
        form_data = await request.form()

        # Извлекаем параметры из формы
        out_sum = form_data.get("OutSum")
        invid = form_data.get("InvId")
        signature_value = form_data.get("SignatureValue")
        shp_user_id = form_data.get("Shp_userId")  # Большая S!

        logger.info(
            f"Данные вебхука: OutSum={out_sum}, InvId={invid}, SignatureValue={signature_value}, Shp_userId={shp_user_id}"
        )

        if not all([out_sum, invid, signature_value]):
            logger.warning("Недостаточно параметров в вебхуке Robokassa.")
            # Уведомляем администраторов о неудачной оплате
            await notify_admins_payment_failed(
                out_sum=out_sum or "N/A",
                invid=invid or "N/A",
                user_id=int(shp_user_id) if shp_user_id else 0,
                reason="Недостаточно параметров в webhook",
                raw_data=dict(form_data),
            )
            return PlainTextResponse("bad sign", status_code=400)

        # --- Вебхук: формирование строки для подписи строго по документации ---
        extra_params = {}
        if shp_user_id is not None:
            extra_params["Shp_userId"] = str(shp_user_id)
        extra_str = "".join(f":{k}={v}" for k, v in sorted(extra_params.items()))
        hash_string_check = f"{out_sum}:{invid}:{ROBOKASSA_PASSWORD_2}{extra_str}"
        # НЕ логируем hash_string_check — строка содержит ROBOKASSA_PASSWORD_2 (секрет).
        calculated_signature = hashlib.sha256(hash_string_check.encode("utf-8")).hexdigest().upper()
        logger.debug(f"Рассчитанная подпись: {calculated_signature}")
        logger.debug(f"Полученная подпись: {signature_value}")

        if calculated_signature == signature_value.upper():
            logger.info(
                f"Подпись Robokassa успешно верифицирована для InvId={invid}, OutSum={out_sum}, UserId={shp_user_id}."
            )

            # Идемпотентность: повторный вебхук с тем же InvId не должен дублировать зачисление
            from db_com import is_payment_processed

            if await is_payment_processed(invid):
                logger.info(f"Robokassa InvId={invid} уже обработан — пропускаем (идемпотентность)")
                return PlainTextResponse(f"OK{invid}")

            # Получаем пользователя
            user_id = int(shp_user_id)  # shp_user_id приходит как строка, преобразуем в int
            user = await select_user(user_id)

            if user:
                # Проверяем, есть ли у пользователя подписка или она истекла
                if user.subscription is None or user.subscription < datetime.utcnow():
                    subscription_end_date = datetime.utcnow() + timedelta(
                        days=PROBATION_PERIOD_DAYS
                    )
                    await update_user_subscription(user_id, subscription_end_date)
                    logger.info(
                        f"Для пользователя {user_id} активирована пробная подписка до {subscription_end_date}."
                    )
                    try:
                        await bot.send_message(
                            chat_id=user_id,
                            text=f"🎉 Поздравляем! Вам активирована пробная подписка на {PROBATION_PERIOD_DAYS} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Наслаждайтесь!",
                        )
                    except Exception as e:
                        logger.error(
                            f"Не удалось отправить сообщение пользователю {user_id} о пробной подписке: {e}"
                        )
                else:
                    logger.info(
                        f"У пользователя {user_id} уже есть активная подписка до {user.subscription}. Не активируем пробную."
                    )
            else:
                logger.warning(
                    f"Пользователь с Telegram ID {user_id} не найден при обработке вебхука Robokassa."
                )

            # Получаем дополнительные параметры
            fee = form_data.get("Fee")
            email = form_data.get("EMail")
            payment_method = form_data.get("PaymentMethod")
            inc_curr_label = form_data.get("IncCurrLabel")
            await save_payment(
                user_id=user_id,
                out_sum=out_sum,
                inv_id=invid,
                fee=fee,
                email=email,
                payment_method=payment_method,
                inc_curr_label=inc_curr_label,
                signature_value=signature_value,
                status="success",
                raw_data=dict(form_data),
            )

            # Send success message through WebSocket if connection exists
            success_message = (
                f"Оплата успешно прошла! Ваша подписка активирована до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC."
                if user and user.subscription
                else "Оплата успешно прошла! Ваша подписка активирована."
            )

            # Send to specific user
            websocket_result = await manager.send_payment_success(user_id, success_message)
            if websocket_result:
                logger.info(
                    f"Отправлено сообщение об успешной оплате через WebSocket пользователю {user_id}"
                )
            else:
                logger.warning(
                    f"Не удалось отправить сообщение об успешной оплате через WebSocket пользователю {user_id}"
                )

            # Broadcast to all status connections
            broadcast_result = await manager.broadcast_payment_success(success_message)
            if broadcast_result:
                logger.info(
                    "Отправлено сообщение об успешной оплате через WebSocket всем status-соединениям"
                )
            else:
                logger.warning(
                    "Не удалось отправить сообщение об успешной оплате через WebSocket status-соединениям"
                )

            return PlainTextResponse(f"OK{invid}")  # Robokassa ожидает "OK" + InvId
        else:
            logger.warning(
                f"Ошибка верификации подписи Robokassa для InvId={invid}. Calculated: {calculated_signature}, Received: {signature_value}"
            )
            return PlainTextResponse("bad sign", status_code=400)

    except Exception as e:
        logger.error(f"Ошибка при обработке вебхука Robokassa: {e}", exc_info=True)
        return PlainTextResponse("error", status_code=500)


@app.post("/api/payment/ton/webhook")
async def ton_webhook(request: Request):
    """
    Отдельный endpoint для обработки webhook от TON Connect
    """
    logger.info("Получен вебхук TON Connect.")

    # Для TON Connect не проверяем IP, так как используется подпись транзакции
    return await handle_ton_webhook(request)


@app.websocket("/ws/payment/{user_id}")
async def websocket_endpoint(websocket: WebSocket, user_id: int):
    """
    WebSocket endpoint for payment notifications.
    Client should connect to this endpoint during payment process.
    When payment is successful, a success message will be sent through this connection.
    """
    try:
        await manager.connect(websocket, user_id)
        logger.info(f"WebSocket connection established for user {user_id}")

        try:
            # Keep the connection open until client disconnects
            while True:
                # Wait for any message from client (just to keep connection alive)
                data = await websocket.receive_text()
        except WebSocketDisconnect:
            logger.info(f"WebSocket disconnected for user {user_id}")
        finally:
            # Clean up the connection
            manager.disconnect(user_id)
    except Exception as e:
        logger.error(f"Error in WebSocket connection for user {user_id}: {e}")
        if user_id in manager.active_connections:
            manager.disconnect(user_id)


@app.websocket("/api/payment/status")
async def status_websocket_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint for payment status notifications without user_id.
    This endpoint is used by the frontend to receive payment status updates.
    """
    try:
        await manager.connect_status(websocket)
        logger.info("WebSocket status connection established")

        try:
            # Keep the connection open until client disconnects
            while True:
                # Wait for any message from client (just to keep connection alive)
                data = await websocket.receive_text()
        except WebSocketDisconnect:
            logger.info("WebSocket status connection disconnected")
        finally:
            # Clean up the connection
            manager.disconnect_status(websocket)
    except Exception as e:
        logger.error(f"Error in WebSocket status connection: {e}")
        manager.disconnect_status(websocket)


@app.post("/api/subscription/price/user")
async def get_subscription_price_for_user(request: UserPriceRequest, http_request: Request):
    """
    Возвращает цену подписки для пользователя на основе его IP адреса.

    POST параметры от фронтенда:
    {
        "user_id": 123456789  // Telegram ID пользователя
    }

    Возвращает:
    {
        "country": "RU",
        "language": "ru",
        "price": 190.0,
        "currency": "RUB",
        "description": "Подписка на StoryCheck"
    }
    """
    # Проверяем rate limiting (максимум 5 запросов в 10 секунд)
    if not rate_limiter.is_allowed(
        request.user_id, "price-user", window_seconds=10, max_requests=5
    ):
        logger.warning(f"Rate limit превышен для пользователя {request.user_id} (price-user)")
        raise HTTPException(status_code=429, detail="Too many requests, please wait")

    # Проверяем кеш
    cache_key = f"price_user_{request.user_id}"
    cached_result = rate_limiter.get_cached(cache_key)
    if cached_result:
        logger.debug(f"Возвращаем кешированную цену для пользователя {request.user_id}")
        return cached_result

    logger.info(f"POST запрос цены подписки для пользователя: {request.user_id}")

    # Обновляем активность пользователя
    await update_user_activity(request.user_id)

    # Получаем заголовки запроса для определения IP
    request_headers = dict(http_request.headers)
    client_ip = get_client_ip(request_headers)
    logger.debug(f"IP адрес запроса: {client_ip}")

    # Получаем подходящую подписку для пользователя
    subscription = await get_subscription_for_user(request.user_id, request_headers)

    if not subscription:
        logger.error(f"Не найдена подписка для пользователя {request.user_id}")
        raise HTTPException(status_code=404, detail="Subscription not found")

    # Определяем страну и язык пользователя
    user = await select_user(request.user_id)
    country_code = user.country_code if user else "DEFAULT"
    language_code = user.language_code if user else subscription.language_code or "en"

    logger.info(
        f"Возвращаем цену для пользователя {request.user_id}: {subscription.price} {subscription.currency} (страна: {country_code})"
    )

    response_data = {
        "country": country_code,
        "language": language_code,
        "price": float(subscription.price),
        "currency": subscription.currency,
        "description": subscription.description,
        "stars_amount": subscription.stars_amount
        or convert_price_to_stars(subscription.price, subscription.currency),
    }

    logger.debug(f"Ответ: {response_data}")

    # Кешируем результат
    rate_limiter.set_cache(cache_key, response_data)
    return response_data


@app.post("/api/subscription/price")
async def get_subscription_price_by_language(request: LanguageRequest):
    """
    УСТАРЕВШИЙ ENDPOINT: Возвращает цену подписки в зависимости от языка пользователя.
    Рекомендуется использовать /api/subscription/price/user для более точного определения цены по IP.

    POST параметры от фронтенда:
    {
        "language_code": "ru"  // Код языка: ru, en, es, de, fr, it, pt-br, tr, uz, ar, uk
    }

    Возвращает:
    {
        "language": "ru",
        "price": 190.0,
        "currency": "RUB",
        "description": "Подписка на StoryCheck"
    }
    """
    logger.warning(f"УСТАРЕВШИЙ ENDPOINT: запрос цены подписки для языка: {request.language_code}")

    # Валидация входных данных
    if not request.language_code or not request.language_code.strip():
        logger.warning("Получен пустой language_code")
        raise HTTPException(status_code=400, detail="language_code is required and cannot be empty")

    language = request.language_code.lower().strip()
    logger.debug(f"Обработанный язык: {language}")

    # Получаем подписку из базы данных
    subscription = await get_subscription_by_language(language)

    # Если язык не найден, используем английский по умолчанию
    if not subscription:
        logger.info(
            f"Подписка для языка '{language}' не найдена, используем английский по умолчанию"
        )
        subscription = await get_subscription_by_language("en")
        language = "en"

    if not subscription:
        logger.error(
            f"Не найдена подписка для языка {request.language_code} и английского по умолчанию"
        )
        raise HTTPException(status_code=404, detail="Subscription not found")

    logger.info(
        f"Возвращаем цену для языка {language}: {subscription.price} {subscription.currency}"
    )

    response_data = {
        "language": language,
        "price": float(subscription.price),
        "currency": subscription.currency,
        "description": subscription.description,
        "stars_amount": subscription.stars_amount
        or convert_price_to_stars(subscription.price, subscription.currency),
    }

    logger.debug(f"Ответ: {response_data}")
    return response_data


@app.post("/api/admin/test_subscription_reminders", dependencies=[Depends(require_admin)])
async def test_subscription_reminders():
    """
    Эндпоинт для ручного тестирования системы напоминаний о подписке.
    Доступен только администраторам.
    """
    logger.info("Ручной запуск тестирования системы напоминаний о подписке")

    try:
        # Запускаем задачу напоминаний через Celery
        task = celery_app.send_task("tasks.send_subscription_reminders")
        task_id = task.id

        logger.info(f"Задача напоминаний запущена с ID: {task_id}")

        return {
            "success": True,
            "message": "Задача отправки напоминаний запущена",
            "task_id": task_id,
        }

    except Exception as e:
        logger.error(f"Ошибка при запуске задачи напоминаний: {e}")
        return {"success": False, "error": str(e)}


@app.get("/api/admin/expiring_subscriptions", dependencies=[Depends(require_admin)])
async def get_expiring_subscriptions(days: int = 1):
    """
    Эндпоинт для просмотра пользователей с истекающими подписками.
    Параметр days определяет, через сколько дней ищем истекающие подписки.
    """
    logger.info(f"Запрос пользователей с подпиской, истекающей через {days} дн.")

    try:
        from db_com import get_users_with_expiring_subscription

        users = await get_users_with_expiring_subscription(days_before_expiry=days)

        # Формируем ответ с информацией о пользователях
        users_info = []
        for user in users:
            users_info.append(
                {
                    "telegram_id": user.telegram_id,
                    "username": user.username,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "subscription_expires": user.subscription.isoformat()
                    if user.subscription
                    else None,
                }
            )

        logger.info(f"Найдено {len(users)} пользователей с подпиской, истекающей через {days} дн.")

        return {
            "success": True,
            "days_before_expiry": days,
            "users_count": len(users),
            "users": users_info,
        }

    except Exception as e:
        logger.error(f"Ошибка при получении пользователей с истекающими подписками: {e}")
        return {"success": False, "error": str(e)}


@app.get("/api/debug/headers", dependencies=[Depends(require_admin)])
async def debug_headers(request: Request):
    """
    Debug endpoint для проверки заголовков HTTP запроса
    """
    headers_dict = dict(request.headers)
    client_ip = get_client_ip(headers_dict)

    return {
        "all_headers": headers_dict,
        "client_ip": client_ip,
        "raw_client": getattr(request.client, "host", "unknown")
        if hasattr(request, "client")
        else "no_client",
        "x_forwarded_for": headers_dict.get("x-forwarded-for"),
        "x_real_ip": headers_dict.get("x-real-ip"),
        "cf_connecting_ip": headers_dict.get("cf-connecting-ip"),
        "host": headers_dict.get("host"),
    }


@app.post("/api/user/subscription-status")
async def get_user_subscription_status(data: dict = Body(...)):
    """
    Возвращает статус подписки пользователя
    """
    user_id = data.get("user_id")
    if user_id is None:
        return {"success": False, "error": "user_id is required"}

    # Проверяем rate limiting (максимум 3 запроса в 10 секунд)
    if not rate_limiter.is_allowed(
        user_id, "subscription-status", window_seconds=10, max_requests=3
    ):
        logger.warning(f"Rate limit превышен для пользователя {user_id} (subscription-status)")
        return {"success": False, "error": "Too many requests, please wait"}

    # Проверяем кеш
    cache_key = f"subscription_status_{user_id}"
    cached_result = rate_limiter.get_cached(cache_key)
    if cached_result:
        logger.debug(f"Возвращаем кешированный статус подписки для пользователя {user_id}")
        return cached_result

    logger.info(f"Запрос статуса подписки для пользователя {user_id}")

    # Обновляем активность пользователя
    await update_user_activity(user_id)

    try:
        user = await select_user(user_id)
        if not user:
            return {"success": False, "error": "User not found"}

        # Проверяем подписку
        has_active_subscription = await check_user_subscription(user_id)
        has_expired_subscription = user.subscription and user.subscription < datetime.utcnow()
        trial_attempts = await get_trial_notify_attempts(user_id)

        # Определяем статус
        if has_active_subscription:
            status = "subscription_active"
        elif has_expired_subscription:
            status = "subscription_expired"
        else:
            status = "trial_active" if trial_attempts > 0 else "trial_expired"

        result = {
            "success": True,
            "status": status,
            "has_subscription": has_active_subscription,
            "subscription_expires": user.subscription.isoformat() if user.subscription else None,
            "trial_attempts": trial_attempts if not has_active_subscription else None,
        }

        # Кешируем результат
        rate_limiter.set_cache(cache_key, result)
        return result

    except Exception as e:
        logger.error(f"Ошибка при получении статуса подписки для пользователя {user_id}: {e}")
        return {"success": False, "error": str(e)}


@app.post("/api/subscription/price/ton")
async def get_ton_subscription_price(request: UserPriceRequest, http_request: Request):
    """
    Возвращает цену подписки в TON для пользователя на основе его данных.

    POST параметры:
    {
        "user_id": 123456789  // Telegram ID пользователя
    }

    Возвращает:
    {
        "country": "RU",
        "language": "ru",
        "price": 1.5,
        "currency": "TON",
        "description": "StoryCheck Subscription",
        "price_usd": 2.99,  // Примерная цена в USD для справки
        "exchange_rate": 1.99  // Примерный курс TON/USD
    }
    """
    # Проверяем rate limiting (максимум 5 запросов в 10 секунд)
    if not rate_limiter.is_allowed(request.user_id, "price-ton", window_seconds=10, max_requests=5):
        logger.warning(f"Rate limit превышен для пользователя {request.user_id} (price-ton)")
        raise HTTPException(status_code=429, detail="Too many requests, please wait")

    # Проверяем кеш
    cache_key = f"price_ton_{request.user_id}"
    cached_result = rate_limiter.get_cached(cache_key)
    if cached_result:
        logger.debug(f"Возвращаем кешированную цену TON для пользователя {request.user_id}")
        return cached_result

    logger.info(f"Запрос цены подписки в TON для пользователя: {request.user_id}")

    # Обновляем активность пользователя
    await update_user_activity(request.user_id)

    # Получаем заголовки запроса для определения IP
    request_headers = dict(http_request.headers)
    client_ip = get_client_ip(request_headers)
    logger.debug(f"IP адрес запроса: {client_ip}")

    # Получаем подходящую подписку для пользователя
    subscription = await get_subscription_for_user(request.user_id, request_headers)

    if not subscription:
        logger.error(f"Не найдена подписка для пользователя {request.user_id}")
        raise HTTPException(status_code=404, detail="Subscription not found")

    # Определяем страну и язык пользователя
    user = await select_user(request.user_id)
    country_code = user.country_code if user else "DEFAULT"
    language_code = user.language_code if user else subscription.language_code or "en"

    # Примерный курс TON/USD (в реальном приложении нужно получать из API)
    # Это можно кешировать на более длительный период
    ton_usd_rate = 2.00  # Примерный курс: 1 TON = 2 USD

    # Вычисляем цену в TON на основе цены в USD
    price_usd = float(subscription.price)
    if subscription.currency == "USD":
        price_ton = price_usd / ton_usd_rate
    elif subscription.currency == "RUB":
        # Примерный курс RUB/USD
        rub_usd_rate = 0.011  # 1 RUB = 0.011 USD
        price_usd = price_usd * rub_usd_rate
        price_ton = price_usd / ton_usd_rate
    else:
        # Для других валют используем базовую цену
        price_ton = 1.5  # Базовая цена в TON

    # Округляем до разумного количества знаков после запятой
    price_ton = round(price_ton, 2)

    logger.info(
        f"Возвращаем цену TON для пользователя {request.user_id}: {price_ton} TON (эквивалент {price_usd:.2f} USD)"
    )

    response_data = {
        "country": country_code,
        "language": language_code,
        "price": price_ton,
        "currency": "TON",
        "description": "StoryCheck Subscription",
        "price_usd": round(price_usd, 2),
        "exchange_rate": ton_usd_rate,
    }

    logger.debug(f"Ответ: {response_data}")

    # Кешируем результат на 1 минуту (курс валют может меняться)
    rate_limiter.set_cache(cache_key, response_data)
    return response_data


@app.post("/api/subscription/price/stars")
async def get_stars_subscription_price(request: UserPriceRequest, http_request: Request):
    """
    Возвращает цену подписки в Telegram Stars для пользователя на основе его данных.

    POST параметры:
    {
        "user_id": 123456789  // Telegram ID пользователя
    }

    Возвращает:
    {
        "country": "RU",
        "language": "ru",
        "price": 231,
        "currency": "XTR",
        "description": "StoryCheck Subscription",
        "price_usd": 2.99,  // Примерная цена в USD для справки
        "exchange_rate": 77,  // Курс Stars/USD
        "stars_amount": 231  // Количество Stars
    }
    """
    # Проверяем rate limiting (максимум 5 запросов в 10 секунд)
    if not rate_limiter.is_allowed(
        request.user_id, "price-stars", window_seconds=10, max_requests=5
    ):
        logger.warning(f"Rate limit превышен для пользователя {request.user_id} (price-stars)")
        raise HTTPException(status_code=429, detail="Too many requests, please wait")

    # Проверяем кеш
    cache_key = f"price_stars_{request.user_id}"
    cached_result = rate_limiter.get_cached(cache_key)
    if cached_result:
        logger.debug(f"Возвращаем кешированную цену Stars для пользователя {request.user_id}")
        return cached_result

    logger.info(f"Запрос цены подписки в Telegram Stars для пользователя: {request.user_id}")

    # Обновляем активность пользователя
    await update_user_activity(request.user_id)

    # Получаем заголовки запроса для определения IP
    request_headers = dict(http_request.headers)
    client_ip = get_client_ip(request_headers)
    logger.debug(f"IP адрес запроса: {client_ip}")

    # Получаем подходящую подписку для пользователя
    subscription = await get_subscription_for_user(request.user_id, request_headers)

    if not subscription:
        logger.error(f"Не найдена подписка для пользователя {request.user_id}")
        raise HTTPException(status_code=404, detail="Subscription not found")

    # Определяем страну и язык пользователя
    user = await select_user(request.user_id)
    country_code = user.country_code if user else "DEFAULT"
    language_code = user.language_code if user else subscription.language_code or "en"

    # Получаем количество Stars
    stars_amount = subscription.stars_amount or convert_price_to_stars(
        subscription.price, subscription.currency
    )

    # Конвертируем обратно в USD для справки
    price_usd = stars_amount / 77.0  # 77 Stars = 1 USD

    logger.info(
        f"Возвращаем цену Stars для пользователя {request.user_id}: {stars_amount} Stars (эквивалент {price_usd:.2f} USD)"
    )

    response_data = {
        "country": country_code,
        "language": language_code,
        "price": stars_amount,
        "currency": "XTR",
        "description": subscription.description,
        "price_usd": round(price_usd, 2),
        "exchange_rate": 77,
        "stars_amount": stars_amount,
    }

    logger.debug(f"Ответ: {response_data}")

    # Кешируем результат
    rate_limiter.set_cache(cache_key, response_data)
    return response_data


@app.post("/api/payment/telegram-stars/create-invoice", response_model=TelegramStarsInvoiceResponse)
async def create_telegram_stars_invoice(request: Request):
    """
    Создает инвойс для оплаты через Telegram Stars.
    """
    try:
        raw_data = await request.json()
        invoice_data = CreateTelegramStarsInvoice(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации данных для создания Telegram Stars инвойса: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки запроса Telegram Stars инвойса: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Обновляем активность пользователя
    await update_user_activity(invoice_data.user_id)

    # Проверяем подписку пользователя
    user = await select_user(invoice_data.user_id)
    if user and await check_user_subscription(invoice_data.user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(
            f"Пользователь {invoice_data.user_id} уже имеет активную подписку до {subscription_expires}"
        )
        return {"status": "subscription_active", "message": "У вас уже есть активная подписка"}

    try:
        # Конвертируем цену в Stars если не указано
        stars_amount = invoice_data.stars_amount
        if not stars_amount:
            stars_amount = convert_usd_to_stars(invoice_data.price)

        # Создаем компактный payload для инвойса (лимит Telegram: 128 байт)
        import json

        timestamp = int(time.time())
        payload_data = {
            "pid": invoice_data.payment_id,
            "uid": invoice_data.user_id,
            "p": invoice_data.price,
            "c": invoice_data.currency,
            "t": timestamp,
        }
        payload = json.dumps(payload_data, separators=(",", ":"))  # Компактная сериализация

        # Проверяем длину payload
        if len(payload.encode("utf-8")) > 128:
            logger.error(f"Payload слишком длинный: {len(payload.encode('utf-8'))} байт > 128")
            # Сокращаем payload еще больше
            payload_data = {
                "pid": invoice_data.payment_id[:20],  # Обрезаем до 20 символов
                "uid": invoice_data.user_id,
                "t": timestamp,
            }
            payload = json.dumps(payload_data, separators=(",", ":"))

            if len(payload.encode("utf-8")) > 128:
                # В крайнем случае используем минимальный payload
                payload = f"stars_{invoice_data.user_id}_{timestamp}"
                if len(payload.encode("utf-8")) > 128:
                    payload = f"s_{invoice_data.user_id}_{timestamp}"[
                        :120
                    ]  # Обрезаем до 120 символов

        logger.info(f"Payload для инвойса (длина: {len(payload.encode('utf-8'))} байт): {payload}")

        # Сохраняем платеж в базу данных со статусом pending
        await save_telegram_stars_payment(
            payment_id=invoice_data.payment_id,
            user_id=invoice_data.user_id,
            stars_amount=stars_amount,
            original_price=invoice_data.price,
            original_currency=invoice_data.currency,
            status="pending",
            invoice_payload=payload,
        )

        # Создаем инвойс через Telegram Bot API
        try:
            invoice_link = await bot.create_invoice_link(
                title=invoice_data.title,
                description=invoice_data.description,
                payload=payload,
                provider_token="",  # Пустой для Telegram Stars
                currency="XTR",
                prices=[{"amount": stars_amount, "label": invoice_data.title}],
                photo_url=invoice_data.photo_url,
            )

            logger.info(
                f"Создан Telegram Stars инвойс: payment_id={invoice_data.payment_id}, user_id={invoice_data.user_id}, stars={stars_amount}"
            )

            return TelegramStarsInvoiceResponse(
                invoice_link=invoice_link,
                payment_id=invoice_data.payment_id,
                stars_amount=stars_amount,
            )

        except Exception as e:
            logger.error(f"Ошибка создания инвойса через Telegram Bot API: {e}")
            raise HTTPException(status_code=500, detail="Failed to create Telegram invoice")

    except Exception as e:
        logger.error(f"Неожиданная ошибка при создании Telegram Stars инвойса: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@app.post("/api/payment/telegram-stars/webhook")
async def telegram_stars_webhook(request: Request):
    """
    Обрабатывает webhook уведомления от Telegram Bot API для Telegram Stars.
    """
    # Проверка IP
    client_ip = request.headers.get("X-Forwarded-For", request.client.host)
    try:
        client_ip_obj = ipaddress.ip_address(client_ip)
        if not any(
            client_ip_obj in ipaddress.ip_network(ip_net, strict=False) for ip_net in WHITE_LIST_IPS
        ):
            logger.warning(
                f"Ненадёжный IP {client_ip_obj} не в белом списке для Telegram Stars webhook"
            )
            return JSONResponse(status_code=403, content={"ok": False})
    except ValueError:
        logger.warning(f"Некорректный IP адрес в Telegram Stars webhook: {client_ip}")
        return JSONResponse(status_code=400, content={"ok": False})

    try:
        update_json = await request.json()
        logger.info(f"Получен Telegram Stars webhook: {update_json}")

        # Обрабатываем pre_checkout_query
        if "pre_checkout_query" in update_json:
            pre_checkout = update_json["pre_checkout_query"]
            query_id = pre_checkout["id"]
            user_id = pre_checkout["from"]["id"]
            total_amount = pre_checkout["total_amount"]
            currency = pre_checkout["currency"]
            invoice_payload = pre_checkout["invoice_payload"]

            logger.info(f"Pre-checkout query: user_id={user_id}, amount={total_amount} {currency}")

            try:
                # Парсим payload - поддерживаем как новый сокращенный, так и старый полный формат
                payment_id = None
                try:
                    payload_data = json.loads(invoice_payload)
                    # Новый сокращенный формат
                    payment_id = payload_data.get("pid")
                    if not payment_id:
                        # Старый полный формат
                        payment_id = payload_data.get("payment_id")
                except json.JSONDecodeError:
                    # Простая строка payload
                    logger.info(f"Простой payload: {invoice_payload}, ищем по user_id: {user_id}")

                if not payment_id:
                    # Ищем последний платеж для этого пользователя
                    from db_com import get_telegram_stars_payments_by_user

                    payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
                    if payments:
                        latest_payment = payments[0]
                        payment_id = latest_payment["payment_id"]
                    else:
                        payment_id = None

                if not payment_id:
                    logger.error(
                        f"Не удалось найти payment_id для user_id={user_id}, payload: {invoice_payload}"
                    )
                    await bot.answer_pre_checkout_query(
                        query_id, ok=False, error_message="Invalid payload"
                    )
                    return JSONResponse(content={"ok": True})

                # Проверяем платеж в базе данных
                payment = await get_telegram_stars_payment(payment_id)

                if (
                    payment
                    and payment["user_id"] == user_id
                    and payment["stars_amount"] == total_amount
                ):
                    # Валидация прошла успешно
                    await bot.answer_pre_checkout_query(query_id, ok=True)
                    logger.info(f"Pre-checkout query одобрен: payment_id={payment_id}")
                else:
                    # Валидация не прошла
                    await bot.answer_pre_checkout_query(
                        query_id, ok=False, error_message="Invalid payment details"
                    )
                    logger.warning(f"Pre-checkout query отклонен: payment_id={payment_id}")

            except Exception as e:
                logger.error(f"Ошибка обработки pre-checkout query: {e}")
                await bot.answer_pre_checkout_query(
                    query_id, ok=False, error_message="Server error"
                )

        # Обрабатываем successful_payment
        elif "message" in update_json and "successful_payment" in update_json["message"]:
            message = update_json["message"]
            successful_payment = message["successful_payment"]
            user_id = message["from"]["id"]

            currency = successful_payment["currency"]
            total_amount = successful_payment["total_amount"]
            invoice_payload = successful_payment["invoice_payload"]
            telegram_charge_id = successful_payment["telegram_payment_charge_id"]
            provider_charge_id = successful_payment.get("provider_payment_charge_id")

            logger.info(
                f"Успешный Telegram Stars платеж: user_id={user_id}, amount={total_amount} {currency}"
            )

            try:
                # Парсим payload - поддерживаем как новый сокращенный, так и старый полный формат
                payment_id = None
                original_price = None
                try:
                    payload_data = json.loads(invoice_payload)
                    # Новый сокращенный формат
                    payment_id = payload_data.get("pid")
                    original_price = payload_data.get("p")
                    if not payment_id:
                        # Старый полный формат
                        payment_id = payload_data.get("payment_id")
                        original_price = payload_data.get("original_price")
                except json.JSONDecodeError:
                    # Простая строка payload
                    logger.info(f"Простой payload в successful_payment: {invoice_payload}")

                if not payment_id:
                    # Ищем последний платеж для этого пользователя
                    from db_com import get_telegram_stars_payments_by_user

                    payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
                    if payments:
                        latest_payment = payments[0]
                        payment_id = latest_payment["payment_id"]
                        original_price = latest_payment["original_price"]
                    else:
                        payment_id = None
                        original_price = None

                if not payment_id:
                    logger.error(
                        f"Не удалось найти payment_id для successful_payment user_id={user_id}"
                    )
                    return JSONResponse(content={"ok": True})

                # Обновляем статус платежа
                await update_telegram_stars_payment_status(
                    payment_id=payment_id,
                    status="success",
                    telegram_charge_id=telegram_charge_id,
                    provider_charge_id=provider_charge_id,
                )

                # Активируем подписку
                await activate_subscription_for_stars_payment(user_id, original_price or 0)

                logger.info(f"Подписка активирована для пользователя {user_id} (Telegram Stars)")

            except Exception as e:
                logger.error(f"Ошибка обработки successful_payment: {e}")

        return JSONResponse(content={"ok": True})

    except Exception as e:
        logger.error(f"Ошибка обработки Telegram Stars webhook: {e}")
        return JSONResponse(status_code=500, content={"ok": False})


@app.get("/api/payment/telegram-stars/status/{payment_id}")
async def get_telegram_stars_payment_status(payment_id: str):
    """
    Возвращает статус Telegram Stars платежа.
    """
    try:
        payment = await get_telegram_stars_payment(payment_id)

        if not payment:
            raise HTTPException(status_code=404, detail="Payment not found")

        return {
            "payment_id": payment["payment_id"],
            "user_id": payment["user_id"],
            "status": payment["status"],
            "stars_amount": payment["stars_amount"],
            "original_price": payment["original_price"],
            "original_currency": payment["original_currency"],
            "created_at": payment["created_at"].isoformat() if payment["created_at"] else None,
            "telegram_charge_id": payment["telegram_charge_id"],
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Ошибка получения статуса Telegram Stars платежа: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@app.get("/api/payment/telegram-stars/statistics", dependencies=[Depends(require_admin)])
async def get_telegram_stars_statistics(days: int = 30):
    """
    Возвращает статистику по платежам Telegram Stars за указанное количество дней.
    Доступен только администраторам.
    """
    try:
        # В реальном приложении здесь должна быть проверка прав администратора
        # Например: if user_id not in ADMIN_IDS: raise HTTPException(403, "Access denied")

        stats = await get_telegram_stars_payment_statistics(days)

        return {"success": True, "statistics": stats}

    except Exception as e:
        logger.error(f"Ошибка получения статистики Telegram Stars платежей: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@app.get("/api/payment/telegram-stars/result")
async def telegram_stars_payment_result(payment_id: str = None, user_id: int = None):
    """
    Возвращает результат платежа Telegram Stars для отображения на фронтенде.
    Аналогично result URL в Robokassa.
    """
    try:
        # Проверяем параметры
        if not payment_id and not user_id:
            raise HTTPException(status_code=400, detail="Required parameter payment_id or user_id")

        payment = None

        # Ищем платеж по payment_id
        if payment_id:
            payment = await get_telegram_stars_payment(payment_id)

        # Если не найден по payment_id, ищем последний платеж пользователя
        if not payment and user_id:
            from db_com import get_telegram_stars_payments_by_user

            payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
            if payments:
                payment = payments[0]

        if not payment:
            return {"success": False, "error": "Payment not found", "message": "Платеж не найден"}

        # Получаем информацию о пользователе
        user = await select_user(payment["user_id"])

        # Формируем ответ в зависимости от статуса платежа
        if payment["status"] == "success":
            subscription_info = ""
            if user and user.subscription:
                subscription_info = f" до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC"

            return {
                "success": True,
                "status": "success",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "original_price": payment["original_price"],
                "original_currency": payment["original_currency"],
                "telegram_charge_id": payment["telegram_charge_id"],
                "created_at": payment["created_at"].isoformat() if payment["created_at"] else None,
                "message": f"⭐ Платеж успешно обработан! Подписка активирована{subscription_info}",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        elif payment["status"] == "pending":
            return {
                "success": True,
                "status": "pending",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "message": "⏳ Платеж в обработке. Ожидайте подтверждения.",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        elif payment["status"] == "failed":
            return {
                "success": False,
                "status": "failed",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "message": "❌ Платеж отклонен. Попробуйте еще раз или обратитесь в поддержку.",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        else:
            return {
                "success": False,
                "status": payment["status"],
                "payment_id": payment["payment_id"],
                "message": f"Неизвестный статус платежа: {payment['status']}",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Ошибка получения результата Telegram Stars платежа: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@app.post("/api/payment/telegram-stars/result")
async def telegram_stars_payment_result_post(request: Request):
    """
    POST версия endpoint для результата платежа Telegram Stars.
    Принимает payment_id или user_id в теле запроса.
    """
    try:
        data = await request.json()
        payment_id = data.get("payment_id")
        user_id = data.get("user_id")

        # Проверяем параметры
        if not payment_id and not user_id:
            raise HTTPException(status_code=400, detail="Required parameter payment_id or user_id")

        # Конвертируем user_id в int если он передан как строка
        if user_id:
            user_id = int(user_id)

        payment = None

        # Ищем платеж по payment_id
        if payment_id:
            payment = await get_telegram_stars_payment(payment_id)

        # Если не найден по payment_id, ищем последний платеж пользователя
        if not payment and user_id:
            from db_com import get_telegram_stars_payments_by_user

            payments = await get_telegram_stars_payments_by_user(user_id, limit=1)
            if payments:
                payment = payments[0]

        if not payment:
            return {"success": False, "error": "Payment not found", "message": "Платеж не найден"}

        # Получаем информацию о пользователе
        user = await select_user(payment["user_id"])

        # Формируем ответ в зависимости от статуса платежа
        if payment["status"] == "success":
            subscription_info = ""
            if user and user.subscription:
                subscription_info = f" до {user.subscription.strftime('%Y-%m-%d %H:%M')} UTC"

            return {
                "success": True,
                "status": "success",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "original_price": payment["original_price"],
                "original_currency": payment["original_currency"],
                "telegram_charge_id": payment["telegram_charge_id"],
                "created_at": payment["created_at"].isoformat() if payment["created_at"] else None,
                "message": f"⭐ Платеж успешно обработан! Подписка активирована{subscription_info}",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        elif payment["status"] == "pending":
            return {
                "success": True,
                "status": "pending",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "message": "⏳ Платеж в обработке. Ожидайте подтверждения.",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        elif payment["status"] == "failed":
            return {
                "success": False,
                "status": "failed",
                "payment_id": payment["payment_id"],
                "user_id": payment["user_id"],
                "stars_amount": payment["stars_amount"],
                "message": "❌ Платеж отклонен. Попробуйте еще раз или обратитесь в поддержку.",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

        else:
            return {
                "success": False,
                "status": payment["status"],
                "payment_id": payment["payment_id"],
                "message": f"Неизвестный статус платежа: {payment['status']}",
                "subscription_active": bool(
                    user and user.subscription and user.subscription > datetime.utcnow()
                )
                if user
                else False,
            }

    except HTTPException:
        raise
    except ValueError as e:
        logger.error(f"Ошибка валидации данных в результате Telegram Stars платежа: {e}")
        raise HTTPException(status_code=400, detail="Invalid data format")
    except Exception as e:
        logger.error(f"Ошибка получения результата Telegram Stars платежа (POST): {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


async def activate_subscription_for_stars_payment(user_id: int, amount_usd: float):
    """
    Активирует подписку для пользователя после подтвержденного Telegram Stars платежа.
    """
    try:
        user = await select_user(user_id)
        if not user:
            logger.error(
                f"Пользователь {user_id} не найден при активации подписки (Telegram Stars)"
            )
            return

        # Проверяем, есть ли уже активная подписка
        if await check_user_subscription(user_id):
            logger.info(f"У пользователя {user_id} уже есть активная подписка")
            return

        # Активируем подписку
        subscription_end_date = datetime.utcnow() + timedelta(days=PROBATION_PERIOD_DAYS)
        await update_user_subscription(user_id, subscription_end_date)

        # Отправляем уведомление пользователю
        language_code = user.language_code or "en"
        messages = {
            "ru": f"⭐ Поздравляем! Ваша подписка активирована на {PROBATION_PERIOD_DAYS} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Спасибо за использование Telegram Stars!",
            "en": f"⭐ Congratulations! Your subscription has been activated for {PROBATION_PERIOD_DAYS} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Thank you for using Telegram Stars!",
            "es": f"⭐ ¡Felicitaciones! Tu suscripción ha sido activada por {PROBATION_PERIOD_DAYS} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. ¡Gracias por usar Telegram Stars!",
            "it": f"⭐ Congratulazioni! Il tuo abbonamento è stato attivato per {PROBATION_PERIOD_DAYS} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Grazie per aver usato Telegram Stars!",
            "uz": f"⭐ Табриклаймиз! Сизнинг обунангиз {PROBATION_PERIOD_DAYS} кунга {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC гача фаоллаштирилди. Telegram Stars ишлатганингиз учун рахмат!",
        }

        message = messages.get(language_code, messages["en"])

        try:
            await bot.send_message(chat_id=user_id, text=message)
            logger.info(
                f"Отправлено уведомление о подписке пользователю {user_id} (Telegram Stars)"
            )
        except Exception as e:
            logger.error(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
            await handle_bot_blocked_error(user_id, e)

        # Отправляем WebSocket уведомление
        success_message = f"Telegram Stars payment successful! Your subscription is activated until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC."

        await manager.send_payment_success(user_id, success_message)
        await manager.broadcast_payment_success(success_message)

        logger.info(
            f"Подписка активирована для пользователя {user_id} до {subscription_end_date} (Telegram Stars)"
        )

    except Exception as e:
        logger.error(
            f"Ошибка при активации подписки для пользователя {user_id} (Telegram Stars): {e}"
        )
        raise


@app.post("/api/ton-payment")
async def handle_ton_payment(request: Request):
    """
    Обрабатывает уведомления о TON платежах от фронтенда.
    Создает запись в базе данных для транзакции со статусом pending.
    """
    try:
        raw_data = await request.json()
        payment_data = TonPaymentNotification(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации TON платежа: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки TON платежа: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Конвертируем user_id в int
    user_id = int(payment_data.user_id)

    # Обновляем активность пользователя
    await update_user_activity(user_id)

    # Проверяем существование пользователя
    user = await select_user(user_id)
    if not user:
        logger.warning(f"Пользователь с ID {user_id} не найден")
        raise HTTPException(status_code=404, detail="User not found")

    # Проверяем активную подписку
    if await check_user_subscription(user_id):
        subscription_expires = user.subscription.isoformat() if user.subscription else None
        logger.info(f"Пользователь {user_id} уже имеет активную подписку до {subscription_expires}")
        return {
            "status": "subscription_active",
            "payment_id": payment_data.payment_id,
            "message": "У вас уже есть активная подписка",
        }

    try:
        # Извлекаем BOC данные
        boc_data = payment_data.transaction.get("boc", "")
        if not boc_data:
            logger.error("Отсутствуют BOC данные в транзакции")
            raise HTTPException(status_code=400, detail="Missing BOC data in transaction")

        # Сохраняем транзакцию в базу данных
        await save_ton_transaction(
            payment_id=payment_data.payment_id,
            user_id=user_id,
            transaction_hash=boc_data,
            wallet_address=payment_data.wallet_address,
            amount_ton=float(payment_data.amount),
            amount_usd=payment_data.price,
            status=payment_data.status,
            boc_data=boc_data,
            timestamp=payment_data.timestamp,
        )

        logger.info(
            f"Сохранена TON транзакция: payment_id={payment_data.payment_id}, user_id={user_id}, amount={payment_data.amount} TON"
        )

        # Если транзакция уже подтверждена, активируем подписку (после on-chain проверки)
        if payment_data.status == "confirmed":
            if not await verify_ton_transaction(
                payment_data.transaction.get("hash", ""), getattr(payment_data, "price", 0)
            ):
                logger.error("TON транзакция не прошла on-chain проверку")
                raise HTTPException(status_code=400, detail="TON transaction not verified")
            await activate_subscription_for_ton_payment(user_id, payment_data.price)
            logger.info(f"Подписка активирована для пользователя {user_id}")

        return {
            "status": "success",
            "payment_id": payment_data.payment_id,
            "message": "Payment notification received",
        }

    except Exception as e:
        logger.error(f"Ошибка при обработке TON платежа: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@app.post("/api/ton-transaction-status")
async def check_ton_transaction_status(request: Request):
    """
    Проверяет статус транзакции в блокчейне TON.
    Возвращает текущий статус транзакции.
    """
    try:
        raw_data = await request.json()
        status_request = TonTransactionStatusRequest(**raw_data)
    except ValidationError as e:
        logger.error(f"Ошибка валидации запроса статуса TON: {e.errors()}")
        raise HTTPException(
            status_code=422, detail={"message": "Validation error", "errors": e.errors()}
        )
    except Exception as e:
        logger.error(f"Ошибка обработки запроса статуса TON: {e}")
        raise HTTPException(status_code=400, detail="Invalid request data")

    # Конвертируем user_id в int
    user_id = int(status_request.user_id)

    # Обновляем активность пользователя
    await update_user_activity(user_id)

    try:
        # Получаем транзакцию из базы данных
        transaction = await get_ton_transaction(status_request.transaction_hash, user_id)

        if not transaction:
            logger.warning(
                f"Транзакция не найдена: hash={status_request.transaction_hash}, user_id={user_id}"
            )
            return TonTransactionStatusResponse(
                status="pending", transaction_hash=status_request.transaction_hash
            )

        # В реальном приложении здесь должна быть проверка через TON API
        # Для демонстрации возвращаем статус из базы данных
        current_status = transaction.get("status", "pending")

        # Если статус подтвержден, активируем подписку (если еще не активирована)
        if current_status == "confirmed":
            user = await select_user(user_id)
            if user and not await check_user_subscription(user_id):
                expected_ton = transaction.get("amount_ton") or transaction.get("amount") or 0
                if not await verify_ton_transaction(status_request.transaction_hash, expected_ton):
                    logger.error("TON транзакция не прошла on-chain проверку (status)")
                else:
                    await activate_subscription_for_ton_payment(
                        user_id, transaction.get("amount_usd", 0)
                    )
                    logger.info(
                        f"Подписка активирована для пользователя {user_id} при проверке статуса"
                    )

        return TonTransactionStatusResponse(
            status=current_status,
            transaction_hash=status_request.transaction_hash,
            block_id=transaction.get("block_id"),
            timestamp=transaction.get("timestamp"),
            amount=str(
                int(float(transaction.get("amount_ton", 0)) * 1_000_000_000)
            ),  # Конвертируем в nanoTON
            fee=transaction.get("fee"),
        )

    except Exception as e:
        logger.error(f"Ошибка при проверке статуса TON транзакции: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


async def activate_subscription_for_ton_payment(user_id: int, amount_usd: float):
    """
    Активирует подписку для пользователя после подтвержденного TON платежа.
    """
    try:
        user = await select_user(user_id)
        if not user:
            logger.error(f"Пользователь {user_id} не найден при активации подписки")
            return

        # Проверяем, есть ли уже активная подписка
        if await check_user_subscription(user_id):
            logger.info(f"У пользователя {user_id} уже есть активная подписка")
            return

        # Активируем подписку
        subscription_end_date = datetime.utcnow() + timedelta(days=PROBATION_PERIOD_DAYS)
        await update_user_subscription(user_id, subscription_end_date)

        # Отправляем уведомление пользователю
        language_code = user.language_code or "en"
        messages = {
            "ru": f"🎉 Поздравляем! Ваша подписка активирована на {PROBATION_PERIOD_DAYS} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Наслаждайтесь!",
            "en": f"🎉 Congratulations! Your subscription has been activated for {PROBATION_PERIOD_DAYS} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Enjoy!",
            "es": f"🎉 ¡Felicitaciones! Tu suscripción ha sido activada por {PROBATION_PERIOD_DAYS} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. ¡Disfrútala!",
            "it": f"🎉 Congratulazioni! Il tuo abbonamento è stato attivato per {PROBATION_PERIOD_DAYS} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Divertiti!",
            "uz": f"🎉 Табриклаймиз! Сизнинг обунангиз {PROBATION_PERIOD_DAYS} кунга {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC гача фаоллаштирилди. Бахр олинг!",
        }

        message = messages.get(language_code, messages["en"])

        try:
            await bot.send_message(chat_id=user_id, text=message)
            logger.info(f"Отправлено уведомление о подписке пользователю {user_id}")
        except Exception as e:
            logger.error(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
            await handle_bot_blocked_error(user_id, e)

        # Отправляем WebSocket уведомление
        success_message = f"TON payment successful! Your subscription is activated until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC."

        await manager.send_payment_success(user_id, success_message)
        await manager.broadcast_payment_success(success_message)

        logger.info(f"Подписка активирована для пользователя {user_id} до {subscription_end_date}")

    except Exception as e:
        logger.error(f"Ошибка при активации подписки для пользователя {user_id}: {e}")
        raise


@app.get("/api/circuit-breaker-status")
async def get_circuit_breaker_status_endpoint(username: str = None):
    """
    Получает состояние circuit breaker для мониторинга

    Args:
        username: Опциональное имя пользователя для проверки конкретного circuit breaker

    Returns:
        dict: Состояние circuit breaker(ов)
    """
    try:
        status = get_circuit_breaker_status(username)
        return {"success": True, "data": status, "timestamp": time.time()}
    except Exception as e:
        logger.error(f"Ошибка при получении статуса circuit breaker: {e}")
        return {"error": "Failed to get circuit breaker status"}


@app.post("/api/reset-circuit-breaker", dependencies=[Depends(require_admin)])
async def reset_circuit_breaker_endpoint(username: str):
    """
    Принудительно сбрасывает circuit breaker для указанного пользователя

    Args:
        username: Имя пользователя для сброса circuit breaker

    Returns:
        dict: Результат операции
    """
    try:
        if not username:
            return {"error": "Username is required"}

        result = reset_circuit_breaker(username)

        if result:
            return {
                "success": True,
                "message": f"Circuit breaker сброшен для {username}",
                "username": username,
                "timestamp": time.time(),
            }
        else:
            return {
                "success": False,
                "message": f"Circuit breaker не найден для {username}",
                "username": username,
            }
    except Exception as e:
        logger.error(f"Ошибка при сбросе circuit breaker: {e}")
        return {"error": "Failed to reset circuit breaker"}


@app.post("/api/gethighlights")
async def get_highlights(req_info: GetUser, request: Request):
    """
    Получает highlights (основные моменты) и stories пользователя Instagram

    Args:
        req_info: Объект с полями user_id и searched_username

    Returns:
        dict: Профиль пользователя, его highlights и stories в едином объекте
    """
    # Проверяем что username не пустой
    if not req_info.searched_username:
        logger.warning("Получен пустой username для highlights")
        return {"error": "Username cannot be empty", "status": "invalid_input"}

    username = req_info.searched_username.strip()
    logger.info(f"🎯 Запрос highlights и stories для пользователя: {username}")

    # Проверяем rate limiting
    if not rate_limiter.is_allowed(
        req_info.user_id, "highlights", window_seconds=60, max_requests=10
    ):
        logger.warning(
            f"Rate limit превышен для пользователя {req_info.user_id} на endpoint highlights"
        )
        return {"error": "Rate limit exceeded", "status": "rate_limited"}

    # Обновляем активность пользователя
    await update_user_activity(req_info.user_id)

    # Максимальное количество попыток
    max_retries = int(os.getenv("API_MAX_RETRIES", "3"))

    for attempt in range(1, max_retries + 1):
        try:
            logger.info(f"Попытка {attempt}/{max_retries} получения highlights для {username}")

            # Получаем highlights
            highlights_info = await get_user_highlights_with_profile(username)

            if highlights_info and highlights_info.get("user_info") is not None:
                logger.info(f"✅ Успешно получены highlights для {username} (попытка {attempt})")

                # Получаем также stories пользователя для совместимости с фронтендом
                stories = []
                try:
                    logger.info(f"📚 Получение stories для {username}")

                    # Используем ту же логику что и в /api/getstory
                    if os.getenv("test") == "false":
                        stories_info = await get_instagram_stories_direct(username)
                    else:
                        stories_info = await get_stories_with_fallback(username)

                    if stories_info and stories_info.get("stories"):
                        stories = stories_info.get("stories", [])
                        logger.info(f"✅ Получено {len(stories)} stories для {username}")

                        # Сохранение в БД как в /api/getstory
                        await write_to_db_searched_users(username, req_info.user_id)
                        await update_user_stories_async(req_info.user_id, stories_info)
                    else:
                        # Fallback через get_stories_with_fallback если первый способ не сработал
                        logger.info(
                            f"🔄 Fallback: получение stories через get_stories_with_fallback для {username}"
                        )
                        fallback_stories_info = await get_stories_with_fallback(username)
                        if fallback_stories_info and fallback_stories_info.get("stories"):
                            stories = fallback_stories_info.get("stories", [])
                            logger.info(
                                f"✅ Fallback: получено {len(stories)} stories для {username}"
                            )

                            # Сохранение в БД
                            await write_to_db_searched_users(username, req_info.user_id)
                            await update_user_stories_async(req_info.user_id, fallback_stories_info)
                        else:
                            logger.warning(
                                f"⚠️ Не удалось получить stories для {username} (все способы)"
                            )

                except Exception as e:
                    logger.warning(f"⚠️ Ошибка при получении stories для {username}: {e}")

                # Объединяем результаты в структуре, ожидаемой фронтендом
                combined_result = {
                    "user_info": highlights_info.get("user_info", {}),
                    "highlights": highlights_info.get("highlights", []),
                    "stories": stories,
                }

                # Сохранение пользователя в БД
                await save_user(
                    req_info.user_id,
                    combined_result.get("user_info", {}).get("username"),
                    "",  # first_name
                    "",  # last_name
                    "",  # language_code
                    get_client_ip(dict(request.headers)),
                )

                logger.info(
                    f"🎉 Успешно получены данные для {username}: {len(combined_result['highlights'])} highlights, {len(combined_result['stories'])} stories"
                )
                return combined_result
            else:
                logger.warning(
                    f"Нет данных highlights для пользователя {username} (попытка {attempt})"
                )
                if attempt < max_retries:
                    await asyncio.sleep(2)
                    continue
                return {"error": "No highlights data found", "status": "not_found"}

        except Exception as e:
            logger.error(
                f"Ошибка при получении highlights для {username}: {str(e)} (попытка {attempt})"
            )

            # Проверяем на circuit breaker ошибки
            if "Circuit breaker" in str(e):
                return {
                    "error": "Service temporarily unavailable for this user",
                    "status": "circuit_breaker_open",
                    "retry_after": 300,  # 5 минут
                }

            if attempt < max_retries:
                await asyncio.sleep(2)
                continue
            return {"error": str(e), "status": "error"}

    return {
        "error": "Failed to get highlights after maximum retries",
        "status": "max_retries_exceeded",
    }


# Убрал main() и periodic_task(), так как FastAPI запускается через uvicorn,
# а периодическая задача управляется APScheduler в on_startup.
# if __name__ == "__main__":
#     asyncio.run(main()) # Это не нужно для FastAPI + uvicorn
