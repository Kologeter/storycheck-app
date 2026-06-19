"""Payment routes (moved from main.py, Phase 1, Slice 11).

Starts with Telegram Stars invoice-link creation; the payment webhooks (robokassa/stripe/
ton/stars) migrate here in later slices.
"""

import requests
from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_admin
from app.core.config import settings
from app.core.logging import logger
from app.repositories.payment_repo import (
    get_telegram_stars_payment,
    get_telegram_stars_payment_statistics,
)
from app.schemas.invoice import InvoiceRequest, InvoiceResponse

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
