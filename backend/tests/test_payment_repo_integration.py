"""Integration tests for the extracted payment_repo against a real PostgreSQL.

Exercises the Telegram Stars payment save/get/update lifecycle on live Postgres
(docker-compose.test.yml; see tests/README). Marked `integration`, skipped by default.
"""

import pytest
from sqlalchemy import delete

from app.db.models import TelegramStarsPayment
from app.db.session import engine
from app.repositories import payment_repo

pytestmark = pytest.mark.integration

PID = "test-stars-pmt-0001"


async def _cleanup():
    async with engine.begin() as conn:
        await conn.execute(
            delete(TelegramStarsPayment).where(TelegramStarsPayment.payment_id == PID)
        )


@pytest.mark.asyncio
async def test_stars_payment_lifecycle():
    await _cleanup()
    try:
        db_id = await payment_repo.save_telegram_stars_payment(
            PID, 12345, 100, 1.99, "USD", invoice_payload="payload-x"
        )
        assert isinstance(db_id, int)

        rec = await payment_repo.get_telegram_stars_payment(PID)
        assert rec is not None
        assert rec["status"] == "pending"
        assert rec["stars_amount"] == 100
        assert rec["user_id"] == 12345

        ok = await payment_repo.update_telegram_stars_payment_status(
            PID, "success", telegram_charge_id="tch_1", provider_charge_id="pch_1"
        )
        assert ok is True

        rec2 = await payment_repo.get_telegram_stars_payment(PID)
        assert rec2["status"] == "success"
        assert rec2["telegram_charge_id"] == "tch_1"
        assert rec2["provider_charge_id"] == "pch_1"
    finally:
        await _cleanup()


@pytest.mark.asyncio
async def test_get_missing_payment_returns_none():
    await _cleanup()
    assert await payment_repo.get_telegram_stars_payment(PID) is None


@pytest.mark.asyncio
async def test_update_missing_payment_returns_false():
    await _cleanup()
    assert await payment_repo.update_telegram_stars_payment_status(PID, "success") is False
