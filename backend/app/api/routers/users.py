"""User routes — notify toggle and searched-username removal (moved from main.py, Slice 11)."""

from datetime import datetime

from fastapi import APIRouter, Body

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
