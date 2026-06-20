"""Integration regression tests for the Phase 2 concurrency fixes, against real Postgres.

Marked `integration` (run with `-m integration` against docker-compose.test.yml). These would
fail on the old read-modify-write code (lost updates) and pass on the atomic UPDATE..RETURNING.
"""

import asyncio

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

import db_com
from app.db.models.user import User

pytestmark = pytest.mark.integration

_TID = 990000777  # test telegram_id, unlikely to collide with seeded data


async def _reset_user(attempts: int) -> None:
    async with AsyncSession(db_com.engine) as s:
        await s.execute(delete(User).where(User.telegram_id == _TID))
        s.add(
            User(telegram_id=_TID, notify=False, trial_notify_attempts=attempts, language_code="en")
        )
        await s.commit()


async def _attempts() -> int:
    async with AsyncSession(db_com.engine) as s:
        user = (await s.execute(select(User).where(User.telegram_id == _TID))).scalars().first()
        return user.trial_notify_attempts


async def _cleanup() -> None:
    async with AsyncSession(db_com.engine) as s:
        await s.execute(delete(User).where(User.telegram_id == _TID))
        await s.commit()


@pytest.mark.asyncio
async def test_decrement_trial_attempts_is_atomic_under_concurrency():
    """5 concurrent decrements from 5 must land exactly at 0 — no lost updates."""
    await _reset_user(5)
    try:
        results = await asyncio.gather(
            *[db_com.decrement_trial_notify_attempts(_TID) for _ in range(5)]
        )
        assert await _attempts() == 0
        # Exactly one caller observes the transition to 0.
        assert sum(1 for r in results if r["just_expired"]) == 1
    finally:
        await _cleanup()


@pytest.mark.asyncio
async def test_decrement_trial_attempts_floors_at_zero():
    """Never goes below 0, even with more concurrent callers than remaining attempts."""
    await _reset_user(2)
    try:
        await asyncio.gather(*[db_com.decrement_trial_notify_attempts(_TID) for _ in range(5)])
        assert await _attempts() == 0
    finally:
        await _cleanup()


@pytest.mark.asyncio
async def test_change_notify_is_atomic_under_concurrency():
    """An even number of concurrent notify toggles returns the flag to its starting value."""
    await _reset_user(3)  # the helper creates the user with notify=False
    try:
        await asyncio.gather(*[db_com.change_notify(_TID) for _ in range(4)])
        async with AsyncSession(db_com.engine) as s:
            user = (await s.execute(select(User).where(User.telegram_id == _TID))).scalars().first()
        # 4 atomic NOT-toggles from False -> False; the old read-modify-write would lose toggles.
        assert user.notify is False
    finally:
        await _cleanup()
