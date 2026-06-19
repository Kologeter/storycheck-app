"""Admin / diagnostics routes (moved from main.py, Phase 1, Slice 11). All gated by require_admin."""

from fastapi import APIRouter, Depends, Request

from app.api.deps import require_admin
from app.core.celery import celery_app
from app.core.logging import logger
from db_com import get_client_ip

router = APIRouter(tags=["admin"], dependencies=[Depends(require_admin)])


@router.post("/api/admin/test_subscription_reminders")
async def test_subscription_reminders():
    """
    Эндпоинт для ручного тестирования системы напоминаний о подписке.
    Доступен только администраторам.
    """
    logger.info("Ручной запуск тестирования системы напоминаний о подписке")

    try:
        # Запускаем задачу напоминаний через Celery
        task = celery_app.send_task("tasks.send_subscription_reminders")
        task_id = task.id

        logger.info(f"Задача напоминаний запущена с ID: {task_id}")

        return {
            "success": True,
            "message": "Задача отправки напоминаний запущена",
            "task_id": task_id,
        }

    except Exception as e:
        logger.error(f"Ошибка при запуске задачи напоминаний: {e}")
        return {"success": False, "error": str(e)}


@router.get("/api/admin/expiring_subscriptions")
async def get_expiring_subscriptions(days: int = 1):
    """
    Эндпоинт для просмотра пользователей с истекающими подписками.
    Параметр days определяет, через сколько дней ищем истекающие подписки.
    """
    logger.info(f"Запрос пользователей с подпиской, истекающей через {days} дн.")

    try:
        from db_com import get_users_with_expiring_subscription

        users = await get_users_with_expiring_subscription(days_before_expiry=days)

        # Формируем ответ с информацией о пользователях
        users_info = []
        for user in users:
            users_info.append(
                {
                    "telegram_id": user.telegram_id,
                    "username": user.username,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "subscription_expires": user.subscription.isoformat()
                    if user.subscription
                    else None,
                }
            )

        logger.info(f"Найдено {len(users)} пользователей с подпиской, истекающей через {days} дн.")

        return {
            "success": True,
            "days_before_expiry": days,
            "users_count": len(users),
            "users": users_info,
        }

    except Exception as e:
        logger.error(f"Ошибка при получении пользователей с истекающими подписками: {e}")
        return {"success": False, "error": str(e)}


@router.get("/api/debug/headers")
async def debug_headers(request: Request):
    """
    Debug endpoint для проверки заголовков HTTP запроса
    """
    headers_dict = dict(request.headers)
    client_ip = get_client_ip(headers_dict)

    return {
        "all_headers": headers_dict,
        "client_ip": client_ip,
        "raw_client": getattr(request.client, "host", "unknown")
        if hasattr(request, "client")
        else "no_client",
        "x_forwarded_for": headers_dict.get("x-forwarded-for"),
        "x_real_ip": headers_dict.get("x-real-ip"),
        "cf_connecting_ip": headers_dict.get("cf-connecting-ip"),
        "host": headers_dict.get("host"),
    }
