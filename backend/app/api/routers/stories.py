"""Story routes — search and session bootstrap (moved from main.py, Phase 1, Slice 11).

These still call the scraper functions directly (get_stories_with_fallback /
get_instagram_stories_direct); they migrate to story_service.fetch_stories once the real
provider adapters are wired (Slice 8b).
"""

import asyncio

from fastapi import APIRouter, HTTPException, Request

from app.api.deps import rate_limiter
from app.core.config import settings
from app.core.logging import logger
from app.schemas.user import GetUser, InitData
from db_com import (
    get_client_ip,
    get_user_notify,
    save_user,
    update_user_activity,
    update_user_stories_async,
    write_to_db_searched_users,
)
from instagram_direct import get_instagram_stories_direct
from storynavigationapi import get_stories_with_fallback

router = APIRouter(tags=["stories"])


@router.post("/api/getstory")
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
            if settings().is_test_true:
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


@router.post("/api/start")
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
