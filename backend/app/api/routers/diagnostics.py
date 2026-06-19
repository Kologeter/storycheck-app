"""Diagnostics routes — circuit-breaker status/reset (moved from main.py, Phase 1, Slice 11)."""

import time

from fastapi import APIRouter, Depends

from app.api.deps import require_admin
from app.core.logging import logger
from storynavigationapi import get_circuit_breaker_status, reset_circuit_breaker

router = APIRouter(tags=["diagnostics"])


@router.get("/api/circuit-breaker-status")
async def get_circuit_breaker_status_endpoint(username: str | None = None):
    """
    Получает состояние circuit breaker для мониторинга

    Args:
        username: Опциональное имя пользователя для проверки конкретного circuit breaker

    Returns:
        dict: Состояние circuit breaker(ов)
    """
    try:
        # Legacy provider fn is typed (str) but accepts None at runtime (whole-breaker view);
        # typing tightens when it moves under app/providers/_internal (Slice 8b).
        status = get_circuit_breaker_status(username)  # type: ignore[arg-type]
        return {"success": True, "data": status, "timestamp": time.time()}
    except Exception as e:
        logger.error(f"Ошибка при получении статуса circuit breaker: {e}")
        return {"error": "Failed to get circuit breaker status"}


@router.post("/api/reset-circuit-breaker", dependencies=[Depends(require_admin)])
async def reset_circuit_breaker_endpoint(username: str):
    """
    Принудительно сбрасывает circuit breaker для указанного пользователя

    Args:
        username: Имя пользователя для сброса circuit breaker

    Returns:
        dict: Результат операции
    """
    try:
        if not username:
            return {"error": "Username is required"}

        result = reset_circuit_breaker(username)

        if result:
            return {
                "success": True,
                "message": f"Circuit breaker сброшен для {username}",
                "username": username,
                "timestamp": time.time(),
            }
        else:
            return {
                "success": False,
                "message": f"Circuit breaker не найден для {username}",
                "username": username,
            }
    except Exception as e:
        logger.error(f"Ошибка при сбросе circuit breaker: {e}")
        return {"error": "Failed to reset circuit breaker"}
