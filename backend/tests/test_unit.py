"""Self-contained unit tests — require no database, Redis, or network.

These run by default (`pytest`). The DB/HTTP integration tests in the other files
are marked `integration` and skipped unless a Postgres/Redis backend is available
(`pytest -m integration`).
"""

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

# Import from the canonical locations (Phase 1) rather than the legacy main facade.
from app.api.deps import require_admin
from app.schemas.payment import (
    CreateStripePayment,
    TelegramStarsInvoiceResponse,
    TonPaymentNotification,
    TonTransactionStatusRequest,
)
from app.services.ton_service import verify_ton_transaction

# ── Pydantic request/response models ─────────────────────────────────────────


def test_stripe_payment_rejects_nonpositive_price():
    with pytest.raises(ValidationError):
        CreateStripePayment(
            user_id=1, description="x", price=0, currency="USD", country="US", language="en"
        )


def test_stripe_payment_rejects_unsupported_currency():
    with pytest.raises(ValidationError):
        CreateStripePayment(
            user_id=1, description="x", price=4.99, currency="XYZ", country="US", language="en"
        )


def test_stripe_payment_normalizes_valid_input():
    m = CreateStripePayment(
        user_id=1, description="x", price=4.99, currency="usd", country="us", language="EN"
    )
    assert m.price == 4.99
    assert m.currency == "USD"  # uppercased by validator
    assert m.country == "US"
    assert m.language == "en"  # lowercased by validator


def test_ton_payment_notification_parses_and_coerces():
    m = TonPaymentNotification(user_id="123", payment_id="p1", transaction={"hash": "abc"})
    assert m.user_id == 123  # str coerced to int
    assert m.transaction["hash"] == "abc"
    assert m.currency == "TON"  # default


def test_ton_status_request_requires_hash_and_user():
    m = TonTransactionStatusRequest(transaction_hash="h", user_id="42")
    assert m.user_id == 42
    with pytest.raises(ValidationError):
        TonTransactionStatusRequest(user_id=1)  # missing transaction_hash


def test_stars_invoice_response_shape():
    r = TelegramStarsInvoiceResponse(
        invoice_link="https://t.me/x", payment_id="p", stars_amount=150
    )
    assert r.stars_amount == 150


# ── Admin auth dependency (fail-closed) ──────────────────────────────────────


def test_require_admin_blocks_when_token_unset(monkeypatch):
    # require_admin now reads settings().admin_api_token (Phase 1, app/api/deps.py).
    from app.core.config import settings

    monkeypatch.setattr(settings(), "admin_api_token", "")
    with pytest.raises(HTTPException) as exc:
        require_admin(x_admin_token="anything")
    assert exc.value.status_code == 403


def test_require_admin_allows_matching_token(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings(), "admin_api_token", "s3cret")
    assert require_admin(x_admin_token="s3cret") is True


def test_require_admin_rejects_wrong_token(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings(), "admin_api_token", "s3cret")
    with pytest.raises(HTTPException):
        require_admin(x_admin_token="wrong")


# ── TON on-chain verification is fail-closed ─────────────────────────────────


@pytest.mark.asyncio
async def test_verify_ton_is_fail_closed_without_wallet(monkeypatch):
    monkeypatch.setattr("main.TON_VERIFY_ENABLED", True)
    monkeypatch.setattr("main.TON_WALLET_ADDRESS", "")
    # No wallet configured → must refuse (no network call made).
    assert await verify_ton_transaction("somehash", 1.5) is False


@pytest.mark.asyncio
async def test_verify_ton_refuses_when_disabled(monkeypatch):
    monkeypatch.setattr("main.TON_VERIFY_ENABLED", False)
    monkeypatch.setattr("main.TON_WALLET_ADDRESS", "UQexample")
    assert await verify_ton_transaction("somehash", 1.5) is False
