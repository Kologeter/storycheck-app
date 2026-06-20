# from aiogram.fsm.context import FSMContext # Если не используется в main.py напрямую, можно убрать
import ipaddress
import logging
import os
from contextlib import asynccontextmanager

# from starlette.requests import Request # Request is already imported from fastapi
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
    FastAPI,
    Request,
)
from fastapi.responses import JSONResponse

# from aiogram.filters import Command # Если не используется в main.py напрямую
from starlette.middleware.cors import CORSMiddleware

# Простая защита от спама запросов
# Rate limiter, admin auth and the Telegram-initData dependency moved to app/api/deps.py
# (Phase 1); re-exported so existing references (Depends(require_admin), rate_limiter.*) resolve.
from app.api.deps import (  # noqa: F401
    SimpleRateLimiter,
    rate_limiter,
    require_admin,
    require_telegram_user,
)

# Импортируем router из нового файла bot_handlers.py
from bot_handlers import create_router

# ИСПРАВЛЕНО: Импорт Celery из отдельного файла для избежания циклических импортов
from celery_config import celery_app
from constants import SITE_URL
from db_com import (
    init_db,
)
from logger_config import logger

# Импортируем роутер stars для обработки платежей
from stars import router as stars_router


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


# Payment schemas moved to app/schemas/payment.py (Phase 1, Slice 4c); imported here because
# the payment routes (still inline below) use them.
from app.schemas.payment import (  # noqa: F401
    CreateRobokassaPayment,
    CreateStripePayment,
    CreateTelegramStarsInvoice,
    CreateTonPayment,
    TelegramStarsInvoiceResponse,
    TonPaymentNotification,
    TonTransactionStatusRequest,
    TonTransactionStatusResponse,
)

# LanguageRequest / UserPriceRequest now live in app/schemas/user.py and are used by the
# subscription router (Phase 1, Slice 11) — no longer imported here.
# WebSocket ConnectionManager moved to app/services/notification_service.py (Phase 1);
# re-exported so `from main import ConnectionManager, manager` (conftest/tests) keeps working.
from app.services.notification_service import ConnectionManager, manager  # noqa: F401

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

# Extracted routers (Phase 1, Slice 11). Routes migrate group by group; the rest stay inline
# in this module until moved.
from app.api.routers.admin import router as admin_router
from app.api.routers.diagnostics import router as diagnostics_router
from app.api.routers.payments import router as payments_router
from app.api.routers.payments_ws import router as payments_ws_router
from app.api.routers.stories import router as stories_router
from app.api.routers.subscription import router as subscription_router
from app.api.routers.users import router as users_router

app.include_router(diagnostics_router)
app.include_router(admin_router)
app.include_router(users_router)
app.include_router(subscription_router)
app.include_router(stories_router)
app.include_router(payments_router)
app.include_router(payments_ws_router)

# require_admin moved to app/api/deps.py (Phase 1), imported above.


# --- On-chain проверка TON-платежей ---
# Активация TON-подписки должна подтверждаться on-chain, иначе любой может прислать
# выдуманный hash и получить подписку. Fail-closed: без TON_WALLET_ADDRESS отклоняем.
# ВНИМАНИЕ: формат hash в toncenter (base64) может отличаться от присланного фронтом —
# проверьте сопоставление под свой кошелёк перед продакшеном.
TON_VERIFY_ENABLED = os.getenv("TON_VERIFY_ENABLED", "true").lower() == "true"
TON_WALLET_ADDRESS = os.getenv("TON_WALLET_ADDRESS", "")
TONCENTER_API = os.getenv("TONCENTER_API", "https://toncenter.com/api/v2")
TONCENTER_API_KEY = os.getenv("TONCENTER_API_KEY", "")


# verify_ton_transaction moved to app/services/ton_service.py (Slice C); imported below for
# the TON routes/handlers still inline in this module.
from app.services.ton_service import verify_ton_transaction  # noqa: E402, F401

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Эндпоинты FastAPI остаются здесь
# /create-invoice moved to app/api/routers/payments.py (Phase 1, Slice 11).


# /api/getstory moved to app/api/routers/stories.py (Phase 1, Slice 11).


# /api/start moved to app/api/routers/stories.py (Phase 1, Slice 11).


# /api/subscription/prices moved to app/api/routers/subscription.py (Phase 1, Slice 11).


# /api/user/notify moved to app/api/routers/users.py (Phase 1, Slice 11).


# /api/detail moved to app/api/routers/stories.py (Phase 1, Slice 11).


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


# /api/delete_username moved to app/api/routers/users.py (Phase 1, Slice 11).


# handle_telegram_payment_webhook moved to app/services/payment_service.py (Slice D).


# handle_robokassa_webhook moved to app/services/payment_service.py (Slice D).


# handle_stripe_webhook moved to app/services/payment_service.py (Slice D).


# handle_ton_webhook moved to app/services/payment_service.py (Slice C3).


# handle_telegram_stars_webhook moved to app/services/payment_service.py (Slice D).


# /api/payment/webhook (unified dispatcher) moved to app/api/routers/payments.py (Slice E).


# /api/payment/robokassa/create moved to app/api/routers/payments.py (Slice A).


# /api/payment/stripe/create-payment-intent moved to app/api/routers/payments.py (Slice B).


# /api/ton-payment/notify moved to app/api/routers/payments.py (Slice C4).


# notify_admins_payment_failed moved to app/services/payment_service.py (Slice A).


# notify_admins_stripe_payment_failed moved to app/services/payment_service.py (Slice D).


# notify_admins_ton_payment_failed moved to app/services/payment_service.py (Slice C2).


# /api/payment/robokassa/webhook moved to app/api/routers/payments.py (Slice A).


# /api/payment/ton/webhook moved to app/api/routers/payments.py (Slice C4).


# WebSocket payment routes moved to app/api/routers/payments_ws.py (Phase 1, Slice 11).


# /api/subscription/price/user moved to app/api/routers/subscription.py (Phase 1, Slice 11).


# /api/subscription/price moved to app/api/routers/subscription.py (Phase 1, Slice 11).


# admin/debug routes moved to app/api/routers/admin.py (Phase 1, Slice 11).


# /api/user/subscription-status moved to app/api/routers/users.py (Phase 1, Slice 11).


# /api/subscription/price/ton moved to app/api/routers/subscription.py (Phase 1, Slice 11).


# /api/subscription/price/stars moved to app/api/routers/subscription.py (Phase 1, Slice 11).


# /api/payment/telegram-stars/create-invoice moved to app/api/routers/payments.py (Slice 11).


# /api/payment/telegram-stars/webhook moved to app/api/routers/payments.py (Slice 11).


# telegram-stars status/statistics routes moved to app/api/routers/payments.py (Slice 11).


# GET /api/payment/telegram-stars/result moved to app/api/routers/payments.py (Slice 11).


# POST /api/payment/telegram-stars/result moved to app/api/routers/payments.py (Slice 11).


# activate_subscription_for_stars_payment moved to app/services/payment_service.py (Phase 1);
# imported below for the payment-webhook routes still inline in this module.
from app.services.payment_service import (  # noqa: F401, E402
    activate_subscription_for_stars_payment,
    activate_subscription_for_ton_payment,
    handle_ton_webhook,
    notify_admins_ton_payment_failed,
)


# /api/ton-payment and /api/ton-transaction-status moved to app/api/routers/payments.py (Slice C4).


# activate_subscription_for_ton_payment moved to app/services/payment_service.py (Slice C2).


# circuit-breaker routes moved to app/api/routers/diagnostics.py (Phase 1, Slice 11).


# /api/gethighlights moved to app/api/routers/stories.py (Phase 1, Slice 11).


# Убрал main() и periodic_task(), так как FastAPI запускается через uvicorn,
# а периодическая задача управляется APScheduler в on_startup.
# if __name__ == "__main__":
#     asyncio.run(main()) # Это не нужно для FastAPI + uvicorn
