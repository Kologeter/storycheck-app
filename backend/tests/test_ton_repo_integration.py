"""Integration tests for the extracted TON transaction persistence (payment_repo).

TON transactions are stored as rows in the payments table (payment_method="ton"). Runs against
live Postgres (docker-compose.test.yml). Marked `integration`, skipped by default.
"""

import pytest
from sqlalchemy import delete, func, select

from app.db.models import Payment
from app.db.session import engine
from app.repositories import payment_repo

pytestmark = pytest.mark.integration

PID = "ton-pmt-test-0001"
HASH = "ton-tx-hash-abc"
UID = 990003456


async def _cleanup():
    async with engine.begin() as conn:
        await conn.execute(delete(Payment).where(Payment.inv_id == PID))


@pytest.mark.asyncio
async def test_ton_transaction_lifecycle():
    await _cleanup()
    try:
        await payment_repo.save_ton_transaction(
            PID, UID, HASH, wallet_address="EQ...wallet", amount_ton=2.5, amount_usd=12.0
        )

        tx = await payment_repo.get_ton_transaction(HASH, UID)
        assert tx is not None
        assert tx["transaction_hash"] == HASH
        assert tx["amount_ton"] == 2.5
        assert tx["status"] == "pending"

        await payment_repo.update_ton_transaction_status(
            PID, "confirmed", block_id="blk1", fee="0.01"
        )
        tx2 = await payment_repo.get_ton_transaction(HASH, UID)
        assert tx2["status"] == "confirmed"
        assert tx2["fee"] == "0.01"

        by_user = await payment_repo.get_ton_transactions_by_user(UID)
        assert any(t["transaction_hash"] == HASH for t in by_user)
    finally:
        await _cleanup()


@pytest.mark.asyncio
async def test_save_ton_transaction_is_idempotent_on_payment_id():
    await _cleanup()
    try:
        await payment_repo.save_ton_transaction(PID, UID, HASH, amount_ton=1.0)
        await payment_repo.save_ton_transaction(PID, UID, HASH, amount_ton=1.0, status="confirmed")
        # Second call updates the existing row (matched by inv_id), does not duplicate.
        async with engine.begin() as conn:
            count = await conn.scalar(
                select(func.count()).select_from(Payment).where(Payment.inv_id == PID)
            )
        assert count == 1
    finally:
        await _cleanup()


@pytest.mark.asyncio
async def test_get_missing_ton_transaction_returns_none():
    await _cleanup()
    assert await payment_repo.get_ton_transaction(HASH, UID) is None
