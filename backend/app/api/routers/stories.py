"""Story routes — search and session bootstrap (moved from main.py, Phase 1, Slice 11).

These still call the scraper functions directly (get_stories_with_fallback /
get_instagram_stories_direct); they migrate to story_service.fetch_stories once the real
provider adapters are wired (Slice 8b).
"""

# Legacy provider fns (detail_req_to_*) are typed (str) but accept the Optional DetailUser
# fields at runtime; disable arg-type here until they move under _internal (Slice 8b).
# mypy: disable-error-code="arg-type"

import asyncio

from fastapi import APIRouter, HTTPException, Request

from app.api.deps import rate_limiter
from app.core.config import settings
from app.core.logging import logger
from app.schemas.user import DetailUser, GetUser, InitData
from conn_to_story import detail_req_to_storyviewer_sync
from db_com import (
    get_client_ip,
    get_user_notify,
    save_user,
    update_user_activity,
    update_user_stories_async,
    write_to_db_searched_users,
)
from instagram_direct import get_instagram_stories_direct
from storynavigationapi import (
    detail_req_to_storynavigation_sync,
    get_stories_with_fallback,
    get_user_highlights_with_profile,
)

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


@router.post("/api/detail")
async def get_detail(req_info_detail: DetailUser):
    logger.info(
        f"Запрос деталей для пользователя {req_info_detail.user_id}, highlight_id: {req_info_detail.highlight_id}"
    )

    # Обновляем активность пользователя
    await update_user_activity(req_info_detail.user_id)

    # Проверяем переменную окружения test
    if settings().is_test_true:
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


@router.post("/api/gethighlights")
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
    max_retries = settings().api_max_retries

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
                    if settings().is_test_false:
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
