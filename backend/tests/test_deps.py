"""Unit tests for app.api.deps (rate limiter, admin auth, Telegram initData dependency)."""

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from fastapi import HTTPException

from app.api.deps import SimpleRateLimiter, require_admin, require_telegram_user
from app.core.config import settings


def test_rate_limiter_allows_up_to_limit_then_blocks():
    rl = SimpleRateLimiter()
    for _ in range(3):
        assert rl.is_allowed(1, "ep", window_seconds=100, max_requests=3) is True
    assert rl.is_allowed(1, "ep", window_seconds=100, max_requests=3) is False
    # A different user has an independent budget.
    assert rl.is_allowed(2, "ep", window_seconds=100, max_requests=3) is True


def test_rate_limiter_cache_roundtrip():
    rl = SimpleRateLimiter()
    rl.set_cache("k", {"v": 1})
    assert rl.get_cached("k") == {"v": 1}
    assert rl.get_cached("missing") is None


def test_require_admin_is_fail_closed_without_token():
    # No ADMIN_API_TOKEN configured (default "") -> every request is forbidden.
    with pytest.raises(HTTPException) as exc:
        require_admin("")
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException):
        require_admin("anything")


def _signed_init_data(token: str, user_id: int) -> str:
    fields = {"auth_date": str(int(time.time())), "user": json.dumps({"id": user_id})}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": digest})


def test_require_telegram_user_returns_id_for_valid_init_data():
    init_data = _signed_init_data(settings().api_token, 555)
    assert require_telegram_user(init_data) == 555


def test_require_telegram_user_rejects_invalid():
    with pytest.raises(HTTPException) as exc:
        require_telegram_user("garbage")
    assert exc.value.status_code == 401
