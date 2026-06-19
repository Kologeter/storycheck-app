"""Payment routes (moved from main.py, Phase 1, Slice 11).

Starts with Telegram Stars invoice-link creation; the payment webhooks (robokassa/stripe/
ton/stars) migrate here in later slices.
"""

import time

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError

from app.api.deps import require_admin
from app.bot.instance import get_bot
from app.core.config import settings
from app.core.logging import logger
from app.repositories.payment_repo import (
    get_telegram_stars_payment,
    get_telegram_stars_payment_statistics,
    save_telegram_stars_payment,
)
from app.schemas.invoice import InvoiceRequest, InvoiceResponse
from app.schemas.payment import CreateTelegramStarsInvoice, TelegramStarsInvoiceResponse
from app.services.subscription_service import convert_usd_to_stars
from db_com import check_user_subscription, select_user, update_user_activity

router = APIRouter(tags=["payments"])


@router.post("/create-invoice", response_model=InvoiceResponse)
async def create_invoice(request_data: InvoiceRequest):
    logger.info(f"Получен запрос на создание инвойса: {request_data.dict()}")
    prices = [{"label": request_data.label, "amount": request_data.amount}]
    params = {
        "title": request_data.title,
        "description": request_data.description,
        "payload": request_data.payload,
        "currency": "XTR",
        "prices": prices,
    }
    api_url = settings().api_url
    try:
        logger.debug(f"Отправка запроса к Telegram API: {params}")
        # timeout added (was unbounded — Bandit B113) so a stuck Telegram call can't hang.
        resp = requests.post(api_url, json=params, timeout=10)
        resp.raise_for_status()
        result = resp.json()
        if not result.get("ok"):
            error_msg = result.get("description", "Unknown error")
            logger.error(f"Ошибка от Telegram API: {error_msg}")
            raise HTTPException(status_code=500, detail=error_msg)
        # В документации Telegram API v6.7 поле называется result, не result.invoice_link
        invoice_link = result["result"]
        logger.info(f"Успешно создан инвойс: {invoice_link}")
        return InvoiceResponse(invoiceLink=invoice_link)
    except requests.RequestException as e:
        logger.error(f"Ошибка при запросе к Telegram API: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/api/payment/telegram-stars/status/{payment_id}")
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
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/api/payment/telegram-stars/statistics", dependencies=[Depends(require_admin)])
async def get_telegram_stars_statistics(days: int = 30):
    """
    Возвращает статистику по платежам Telegram Stars за указанное количество дней.
    Доступен только администраторам.
    """
    try:
        stats = await get_telegram_stars_payment_statistics(days)
        return {"success": True, "statistics": stats}

    except Exception as e:
        logger.error(f"Ошибка получения статистики Telegram Stars платежей: {e}")
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.post(
    "/api/payment/telegram-stars/create-invoice", response_model=TelegramStarsInvoiceResponse
)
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
            invoice_link = await get_bot().create_invoice_link(
                title=invoice_data.title,
                description=invoice_data.description,
                payload=payload,
                provider_token="",  # Пустой для Telegram Stars
                currency="XTR",
                # aiogram types this as list[LabeledPrice]; a dict works at runtime (verbatim
                # from main.py) — keep behaviour, silence the stub mismatch.
                prices=[{"amount": stars_amount, "label": invoice_data.title}],  # type: ignore[list-item]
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
