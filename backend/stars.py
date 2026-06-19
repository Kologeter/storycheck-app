import json
import os

# Стандартные библиотеки
from datetime import datetime, timedelta

import aiohttp
from aiogram import F, Router

# Aiogram
from aiogram.filters import Command
from aiogram.types import LabeledPrice, Message, PreCheckoutQuery, SuccessfulPayment

from constants import ADMIN_IDS

# --- DB функции и константы ---
from db_com import handle_bot_blocked_error, save_payment, select_user, update_user_subscription

# Логи
from logger_config import logger

# Период пробной подписки / длительность подписки после оплаты (дней)
PROBATION_PERIOD_DAYS = int(os.getenv("PROBATION_PERIOD_DAYS", "7"))

# Создаем роутер для модуля Stars
router = Router()


# Условный "товар", который можно купить за звезды
# В реальном боте это может быть что угодно: подписка, цифровой контент и т.д.
def get_stars_product(user_id: int):
    return {
        "id": "premium_access_1m",
        "title": "Storycheck Premium 1 месяц",
        "description": (
            "Premium подписка открывает возможности:\n\n"
            "🔔 Мгновенные уведомления о выходе новых историй\n"
            "⚡️ Турбо-загрузка историй\n"
            "💾 Сохранение и скачивание любого контента\n"
            "🤝 Техподдержка 24/7\n"
            "Попробуйте прямо сейчас и почувствуйте разницу"
        ),
        "payload": f"premium_access_1m_payload_user_{user_id}",
        "prices": [
            LabeledPrice(label="Премиум на 1 месяц", amount=int(os.getenv("STARS_PRICE")))
        ],  # 100 звезд
    }


async def create_stars_invoice(message: Message):
    """
    Отправляет пользователю счет на оплату в Telegram Stars.
    """
    product = get_stars_product(message.from_user.id)
    logger.info(
        f"Создание счёта Telegram Stars для пользователя {message.from_user.id}, цена: {product['prices'][0].amount} звёзд"
    )

    try:
        await message.bot.send_invoice(
            chat_id=message.chat.id,
            title=product["title"],
            description=product["description"],
            payload=product["payload"],
            provider_token="",  # Для Stars оставляем пустым согласно документации Bot API
            currency="XTR",
            prices=product["prices"],
        )
        logger.info(f"Счёт Telegram Stars успешно отправлен пользователю {message.from_user.id}")
    except Exception as e:
        logger.error(
            f"Ошибка при отправке счёта Telegram Stars пользователю {message.from_user.id}: {e}"
        )
        await message.answer(f"Произошла ошибка при создании счёта: {e}")


@router.pre_checkout_query()
async def pre_checkout_query_handler(pre_checkout_query: PreCheckoutQuery):
    """
    Обрабатывает предварительный запрос на оплату.
    Здесь можно проверить, доступен ли товар, и подтвердить или отклонить платеж.
    """
    logger.info(
        f"Получен pre_checkout_query от {pre_checkout_query.from_user.id}, payload: {pre_checkout_query.invoice_payload}"
    )

    try:
        # В данном примере мы всегда подтверждаем платеж
        await pre_checkout_query.answer(ok=True)
        logger.info(
            f"Предварительный платёж подтверждён для пользователя {pre_checkout_query.from_user.id}"
        )
    except Exception as e:
        logger.error(
            f"Ошибка при подтверждении предварительного платежа для пользователя {pre_checkout_query.from_user.id}: {e}"
        )
        await pre_checkout_query.answer(
            ok=False, error_message="Произошла ошибка при обработке платежа"
        )


@router.message(F.successful_payment)
async def successful_payment_handler(message: Message):
    """
    Обрабатывает сообщение об успешной оплате.
    Здесь нужно предоставить пользователю купленный товар/услугу.
    """
    successful_payment: SuccessfulPayment = message.successful_payment
    logger.info(
        f"Получен successful_payment от {message.from_user.id}: {successful_payment.total_amount} {successful_payment.currency}, payload: {successful_payment.invoice_payload}"
    )

    # Определяем товар для конкретного пользователя
    product = get_stars_product(message.from_user.id)

    # Поддерживаем как новый JSON формат, так и старый строковый
    payload_matches = False
    payment_id = None

    try:
        # Пытаемся парсить как JSON (новый формат)
        payload_data = json.loads(successful_payment.invoice_payload)
        payment_id = payload_data.get("pid")
        # JSON payload считается валидным если содержит корректные данные
        if payment_id and payload_data.get("uid") == message.from_user.id:
            payload_matches = True
            logger.info(
                f"Обработка JSON payload для пользователя {message.from_user.id}: {payment_id}"
            )
    except (json.JSONDecodeError, KeyError):
        # Fallback к старому строковому формату
        if successful_payment.invoice_payload == product["payload"]:
            payload_matches = True
            logger.info(f"Обработка строкового payload для пользователя {message.from_user.id}")

    # Защита от подделанных/повторных webhook'ов: валюта, сумма и анти-replay.
    if payload_matches:
        if successful_payment.currency != "XTR":
            logger.error(f"Отклонён Stars-платёж: валюта {successful_payment.currency} != XTR")
            payload_matches = False
        elif payment_id:
            from db_com import get_telegram_stars_payment

            pending = await get_telegram_stars_payment(payment_id)
            if not pending:
                logger.error(f"Отклонён Stars-платёж: pending {payment_id} не найден")
                payload_matches = False
            elif pending.get("status") == "success":
                logger.warning(f"Повторный Stars webhook для {payment_id} — пропускаем")
                return
            elif int(pending.get("stars_amount") or 0) != int(successful_payment.total_amount):
                logger.error(
                    f"Отклонён Stars-платёж: сумма {successful_payment.total_amount} != "
                    f"ожидаемой {pending.get('stars_amount')} (payment {payment_id})"
                )
                payload_matches = False
        else:
            expected = int(os.getenv("STARS_PRICE", "0") or 0)
            if expected and int(successful_payment.total_amount) != expected:
                logger.error(
                    f"Отклонён Stars-платёж: сумма {successful_payment.total_amount} != STARS_PRICE {expected}"
                )
                payload_matches = False

    # Проверяем payload, чтобы понять, что именно было куплено
    if payload_matches:
        user_id = message.from_user.id
        logger.info(
            f"Payload проверен успешно, начинаем сохранение подписки для пользователя {user_id}"
        )

        try:
            # 1. Получаем пользователя из БД
            user = await select_user(user_id)

            # 2. Если подписка отсутствует или истекла — продлеваем
            if user and (user.subscription is None or user.subscription < datetime.utcnow()):
                subscription_end_date = datetime.utcnow() + timedelta(days=PROBATION_PERIOD_DAYS)
                await update_user_subscription(user_id, subscription_end_date)
                logger.info(
                    f"Для пользователя {user_id} активирована подписка до {subscription_end_date}."
                )
            else:
                logger.info(
                    f"У пользователя {user_id} уже есть активная подписка до {user.subscription if user else '?'}."
                )

            # 3. Сохраняем платёж в базе
            try:
                await save_payment(
                    user_id=user_id,
                    out_sum=str(successful_payment.total_amount),  # сумма в XTR
                    inv_id=successful_payment.telegram_payment_charge_id,
                    fee="0",
                    email="",
                    payment_method="telegram_stars",
                    inc_curr_label=successful_payment.currency,
                    signature_value=successful_payment.provider_payment_charge_id,
                    status="success",
                    raw_data=successful_payment.model_dump(),
                )
                logger.info(f"Платеж Stars сохранен в старой таблице для пользователя {user_id}")
            except Exception as e:
                logger.error(
                    f"Не удалось сохранить информацию о платеже Stars для пользователя {user_id}: {e}"
                )

            # 4. Если есть payment_id, обновляем статус в новой системе тоже
            if payment_id:
                try:
                    from db_com import update_telegram_stars_payment_status

                    await update_telegram_stars_payment_status(
                        payment_id=payment_id,
                        status="success",
                        telegram_charge_id=successful_payment.telegram_payment_charge_id,
                        provider_charge_id=successful_payment.provider_payment_charge_id,
                    )
                    logger.info(f"Статус платежа Stars обновлен в новой системе: {payment_id}")
                except Exception as e:
                    logger.error(
                        f"Не удалось обновить статус в новой системе для {payment_id}: {e}"
                    )

            # 5. Отправляем подтверждение пользователю
            try:
                await message.answer(
                    f"Спасибо за покупку! 🎉\n\n"
                    f"Вы успешно приобрели {product['title']}. "
                    f"Премиум активирован на {PROBATION_PERIOD_DAYS} дней."
                )
            except Exception as e:
                logger.error(
                    f"Не удалось отправить сообщение пользователю {user_id} о премиуме: {e}"
                )
                await handle_bot_blocked_error(user_id, e)

            logger.info(f"Подтверждение об успешной покупке отправлено пользователю {user_id}")
        except Exception as e:
            logger.error(
                f"Ошибка во время обработки успешного платежа Stars для пользователя {user_id}: {e}"
            )
    else:
        logger.warning(
            f"Payload не совпадает для пользователя {message.from_user.id}: получен {successful_payment.invoice_payload}, ожидался {product['payload']} или валидный JSON"
        )


# Тестовая команда для проверки работы роутера
@router.message(Command("test_stars"))
async def test_stars_router(message: Message):
    logger.info(f"Тестовая команда stars вызвана пользователем {message.from_user.id}")
    await message.answer("✅ Роутер stars работает корректно!")


# =======================
#  Команды администратора
# =======================


# /stars_balance — показать текущий баланс звёзд бота
@router.message(Command("stars_balance"))
async def cmd_stars_balance(message: Message):
    """Показывает текущий баланс Stars для бота (только для админов)."""
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("🚫 Команда доступна только администраторам")
        return

    api_token = os.getenv("API_TOKEN")
    if not api_token:
        await message.answer("API_TOKEN не настроен в переменных окружения")
        return

    url = f"https://api.telegram.org/bot{api_token}/getMyStarsBalance"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as resp:
                data = await resp.json()

        if not data.get("ok"):
            await message.answer(f"Ошибка Telegram API: {data.get('description', 'unknown error')}")
            return

        balance = data["result"].get("balance")
        await message.answer(f"⭐️ Текущий баланс бота: <b>{balance}</b> звёзд", parse_mode="HTML")
        logger.info(f"Администратор {message.from_user.id} запросил баланс Stars: {balance}")
    except Exception as e:
        logger.error(f"Ошибка при получении Stars-баланса: {e}")
        await message.answer(f"Ошибка при получении баланса: {e}")


# /stars_transactions — показать последние 10 транзакций
@router.message(Command("stars_transactions"))
async def cmd_stars_transactions(message: Message):
    """Показывает последние 10 транзакций Stars (только для админов)."""
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("🚫 Команда доступна только администраторам")
        return

    api_token = os.getenv("API_TOKEN")
    if not api_token:
        await message.answer("API_TOKEN не настроен в переменных окружения")
        return

    url = f"https://api.telegram.org/bot{api_token}/getMyStarsTransactions"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json={"limit": 10}) as resp:
                data = await resp.json()

        if not data.get("ok"):
            await message.answer(f"Ошибка Telegram API: {data.get('description', 'unknown error')}")
            return

        transactions = data["result"].get("transactions", [])
        if not transactions:
            await message.answer("Транзакций не найдено 🔎")
            return

        lines = []
        for tx in transactions:
            # Предполагаем, что API возвращает timestamp в поле date
            ts = tx.get("date")
            date_str = datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "unknown"
            amount = tx.get("amount", 0)
            direction = "➕" if amount >= 0 else "➖"
            payload = tx.get("payload", "-")
            lines.append(f"{date_str} | {direction} {abs(amount)} ⭐ | {payload}")

        msg = "<b>Последние 10 транзакций Stars:</b>\n" + "\n".join(lines)
        await message.answer(msg, parse_mode="HTML")
        logger.info(f"Администратор {message.from_user.id} запросил список транзакций Stars")
    except Exception as e:
        logger.error(f"Ошибка при получении списка транзакций Stars: {e}")
        await message.answer(f"Ошибка при получении транзакций: {e}")


# Как интегрировать этот модуль:
# 1. В главном файле (например, main.py) импортируйте роутер:
#    from stars import router as stars_router
#
# 2. Подключите роутер к диспетчеру:
#    dp.include_router(stars_router)
#
# 3. Создайте команду (например, /buy_premium), которая будет вызывать функцию create_stars_invoice:
#    from stars import create_stars_invoice
#
#    @router.message(Command("buy_premium"))
#    async def cmd_buy_premium(message: Message):
#        await create_stars_invoice(message)
