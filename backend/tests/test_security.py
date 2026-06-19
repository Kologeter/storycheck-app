"""Unit tests for Telegram WebApp initData verification (Phase 2 IDOR fix)."""

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from app.core.security import extract_user_id, verify_telegram_init_data

BOT_TOKEN = "123456:TEST-bot-token-abcdef"


def _sign(bot_token: str, fields: dict) -> str:
    """Build a valid signed initData query string from decoded fields (no hash)."""
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": digest})


def _fields(user_id: int = 42, auth_date: int | None = None) -> dict:
    return {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAH",
        "user": json.dumps({"id": user_id, "username": "alice", "first_name": "Alice"}),
    }


def test_valid_init_data_passes_and_parses_user():
    init_data = _sign(BOT_TOKEN, _fields(user_id=777))
    result = verify_telegram_init_data(init_data, BOT_TOKEN)
    assert result is not None
    assert isinstance(result["user"], dict)
    assert result["user"]["id"] == 777


def test_tampered_hash_is_rejected():
    init_data = _sign(BOT_TOKEN, _fields())
    tampered = init_data.replace("hash=", "hash=deadbeef")  # corrupt the signature
    assert verify_telegram_init_data(tampered, BOT_TOKEN) is None


def test_tampered_payload_is_rejected():
    init_data = _sign(BOT_TOKEN, _fields(user_id=1))
    # Swap the signed user id for someone else's — signature no longer matches (the IDOR attack).
    forged = init_data.replace("%22id%22%3A+1", "%22id%22%3A+999").replace(
        "%22id%22:+1", "%22id%22:+999"
    )
    assert verify_telegram_init_data(forged, BOT_TOKEN) is None


def test_wrong_bot_token_is_rejected():
    init_data = _sign(BOT_TOKEN, _fields())
    assert verify_telegram_init_data(init_data, "999999:other-token") is None


def test_missing_hash_is_rejected():
    assert verify_telegram_init_data(urlencode(_fields()), BOT_TOKEN) is None


def test_empty_inputs_are_rejected():
    assert verify_telegram_init_data("", BOT_TOKEN) is None
    assert verify_telegram_init_data(_sign(BOT_TOKEN, _fields()), "") is None


def test_stale_auth_date_is_rejected():
    old = int(time.time()) - 100_000
    init_data = _sign(BOT_TOKEN, _fields(auth_date=old))
    assert verify_telegram_init_data(init_data, BOT_TOKEN, max_age_seconds=86400) is None
    # ...but disabling the age check accepts it.
    assert verify_telegram_init_data(init_data, BOT_TOKEN, max_age_seconds=None) is not None


def test_extract_user_id():
    init_data = _sign(BOT_TOKEN, _fields(user_id=12345))
    assert extract_user_id(init_data, BOT_TOKEN) == 12345
    assert extract_user_id("garbage", BOT_TOKEN) is None
