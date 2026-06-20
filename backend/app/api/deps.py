"""Shared FastAPI dependencies (moved from main.py, Phase 1 api layer).

- SimpleRateLimiter / rate_limiter: in-process per-user rate limiting + a 5s response cache.
  (Per-process only; moving to Redis for multi-worker correctness is a tracked Phase 2 item.)
- require_admin: token (X-Admin-Token) auth for /api/admin/*, fail-closed.
- require_telegram_user: validates Telegram WebApp initData and returns the trusted user id
  (wires the Phase 2 IDOR fix as a reusable dependency).
"""

from __future__ import annotations

import hmac
import time
from collections import defaultdict
from typing import Any

from fastapi import Header, HTTPException

from app.core.config import settings
from app.core.security import extract_user_id


class SimpleRateLimiter:
    def __init__(self):
        self.requests = defaultdict(list)
        self.cache = {}  # Кеш для некоторых эндпоинтов

    def is_allowed(
        self, user_id: int, endpoint: str, window_seconds: int = 10, max_requests: int = 5
    ) -> bool:
        """Проверяет, разрешен ли запрос (простой rate limiting)"""
        now = time.time()
        key = f"{user_id}:{endpoint}"

        # Убираем старые запросы
        self.requests[key] = [
            req_time for req_time in self.requests[key] if now - req_time < window_seconds
        ]

        # Проверяем лимит
        if len(self.requests[key]) >= max_requests:
            return False

        # Добавляем текущий запрос
        self.requests[key].append(now)
        return True

    def get_cached(self, cache_key: str) -> Any | None:
        """Получает данные из кеша"""
        if cache_key in self.cache:
            data, timestamp = self.cache[cache_key]
            # Кеш действителен 5 секунд
            if time.time() - timestamp < 5:
                return data
            else:
                del self.cache[cache_key]
        return None

    def set_cache(self, cache_key: str, data: Any):
        """Сохраняет данные в кеш"""
        self.cache[cache_key] = (data, time.time())


rate_limiter = SimpleRateLimiter()


def require_admin(x_admin_token: str = Header(default="")):
    """Fail-closed admin auth: requires X-Admin-Token to match settings.admin_api_token."""
    token = settings().admin_api_token
    if not token or not hmac.compare_digest(x_admin_token or "", token):
        raise HTTPException(status_code=403, detail="Forbidden")
    return True


def require_telegram_user(x_telegram_init_data: str = Header(default="")) -> int:
    """Validate Telegram WebApp initData and return the TRUSTED user id (Phase 2 IDOR fix).

    Use on endpoints that must not trust a client-supplied user_id. Fail-closed: 401 when the
    initData is missing or its HMAC signature is invalid.
    """
    user_id = extract_user_id(x_telegram_init_data)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid Telegram initData")
    return user_id


def optional_telegram_user(x_telegram_init_data: str = Header(default="")) -> int | None:
    """Backward-compatible variant of require_telegram_user for the IDOR hardening.

    Returns the TRUSTED user id when valid initData is present, None when it is absent (so older
    clients that don't send `X-Telegram-Init-Data` yet keep working). A PRESENT-but-INVALID
    initData is still rejected (401) — a client that tries to authenticate must do so correctly.
    Lets an endpoint enforce "the client user_id must equal the verified one" without breaking
    clients that haven't adopted initData.
    """
    if not x_telegram_init_data:
        return None
    user_id = extract_user_id(x_telegram_init_data)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid Telegram initData")
    return user_id


def enforce_user_id_match(client_user_id, trusted_user_id: int | None) -> None:
    """Block IDOR: if a verified Telegram user is known, the client-supplied user_id must match it.

    No-op when trusted_user_id is None (no initData — backward compatible). Raises 403 on mismatch.
    """
    if trusted_user_id is None:
        return
    try:
        if int(client_user_id) != int(trusted_user_id):
            raise HTTPException(status_code=403, detail="user_id does not match authenticated user")
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid user_id")
