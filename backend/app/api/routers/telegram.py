"""Telegram bot update webhook (moved from main.py, Phase 1).

Receives Telegram updates and hands them to the Celery worker; on Celery failure it falls
back to feeding the update directly into the web process's Dispatcher (request.app.state.dp,
set in main) so no import cycle on main is needed.
"""

import asyncio
import ipaddress

from aiogram.types import Update
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.bot.instance import get_bot
from app.core.celery import celery_app
from app.core.config import settings
from app.core.logging import logger

router = APIRouter(tags=["telegram"])


@router.post("/api/webhook")
async def webhook(request: Request):  # request уже используется как имя аргумента
    client_ip = request.headers.get("X-Forwarded-For", request.client.host)  # type: ignore[union-attr]
    try:
        client_ip_obj = ipaddress.ip_address(client_ip)
        if not any(
            client_ip_obj in ipaddress.ip_network(ip_net, strict=False)
            for ip_net in settings().white_list_ips
        ):
            logger.warning(
                f"Ненадёжный IP {client_ip_obj} не в белом списке {settings().white_list_ips}"
            )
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
            update = Update.model_validate(update_json, context={"bot": get_bot()})

            # Создаем background task для обработки без блокировки ответа
            async def process_update_direct():
                try:
                    await request.app.state.dp.feed_update(get_bot(), update)
                    logger.info("Webhook обработан напрямую (без Celery)")
                except Exception as e:
                    logger.error(f"Ошибка при прямой обработке webhook: {e}")

            # Запускаем обработку в фоне
            asyncio.create_task(process_update_direct())

        except Exception as direct_error:
            logger.error(f"Ошибка при прямой обработке webhook: {direct_error}")

    return JSONResponse(content={"ok": True})  # Немедленный ответ Telegram
