"""Telegram WebApp initData verification (Phase 2 — fixes the IDOR class of findings).

Several endpoints historically trusted a client-supplied ``user_id`` with no authentication,
so anyone could read any user's subscription/payment status (SECURITY-FINDINGS, Pass 5, HIGH).
The fix is to verify Telegram's signed ``initData`` and derive the user id from it instead of
trusting the request body.

This module implements the official algorithm
(https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app):

    secret_key = HMAC_SHA256(key="WebAppData", message=bot_token)
    data_check_string = "\\n".join(f"{k}={v}" for k, v in sorted(fields without `hash`))
    expected_hash = HMAC_SHA256(key=secret_key, message=data_check_string)
    valid <=> hmac.compare_digest(expected_hash, provided_hash)

It is fail-closed: any parsing/signature/age problem returns None. Strict leaf
(stdlib + app.core.config only).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from app.core.config import settings


def verify_telegram_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int | None = 86400,
) -> dict | None:
    """Validate Telegram WebApp initData. Returns the parsed fields on success, else None.

    On success the returned dict has the raw fields plus, if present, ``user`` parsed from its
    JSON string into a dict. ``max_age_seconds=None`` disables the auth_date freshness check.
    """
    if not init_data or not bot_token:
        return None

    try:
        # parse_qsl preserves the exact (already URL-decoded) values Telegram signed.
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=False)
    except (ValueError, UnicodeError):
        return None

    fields = dict(pairs)
    provided_hash = fields.pop("hash", None)
    if not provided_hash:
        return None

    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_hash, provided_hash):
        return None

    if max_age_seconds is not None:
        auth_date = fields.get("auth_date")
        try:
            issued_at = int(auth_date)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None
        if time.time() - issued_at > max_age_seconds:
            return None  # stale initData (replay window closed)

    # Parse the nested user JSON if present (Telegram sends it as a JSON string).
    if "user" in fields:
        try:
            fields["user"] = json.loads(fields["user"])
        except (ValueError, TypeError):
            return None

    return fields


def extract_user_id(init_data: str, bot_token: str | None = None) -> int | None:
    """Verify initData and return the Telegram user id, or None if invalid."""
    token = bot_token or settings().api_token
    data = verify_telegram_init_data(init_data, token)
    if not data:
        return None
    user = data.get("user")
    if isinstance(user, dict) and "id" in user:
        try:
            return int(user["id"])
        except (TypeError, ValueError):
            return None
    return None
