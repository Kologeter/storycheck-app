"""Payment routes (moved from main.py, Phase 1, Slice 11).

Starts with Telegram Stars invoice-link creation; the payment webhooks (robokassa/stripe/
ton/stars) migrate here in later slices.
"""

import requests
from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.core.logging import logger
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
