"""User routes — notify toggle and searched-username removal (moved from main.py, Slice 11)."""

from datetime import datetime

from fastapi import APIRouter, Body, Depends

from app.api.deps import enforce_user_id_match, optional_telegram_user, rate_limiter
from app.core.logging import logger
from app.schemas.user import NotifyData
from db_com import (
    change_notify,
    check_user_subscription,
    clear_searched_usernames,
    get_trial_notify_attempts,
    select_user,
    update_user_activity,
)

router = APIRouter(tags=["users"])


@router.post("/api/user/notify")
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


@router.post("/api/delete_username")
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


@router.post("/api/user/subscription-status")
async def get_user_subscription_status(
    data: dict = Body(...), trusted_uid: int | None = Depends(optional_telegram_user)
):
    """
    Возвращает статус подписки пользователя
    """
    user_id = data.get("user_id")
    if user_id is None:
        return {"success": False, "error": "user_id is required"}

    # IDOR-защита: если клиент прислал валидный initData, user_id обязан совпасть с проверенным.
    enforce_user_id_match(user_id, trusted_uid)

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
