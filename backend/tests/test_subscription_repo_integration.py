"""Integration tests for the extracted subscription_repo against a real PostgreSQL.

Reads the subscriptions seeded by init_db (see docker-compose.test.yml / tests/README).
Marked `integration` so it's skipped by default.
"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import delete

from app.db.models import User
from app.db.session import engine
from app.repositories import subscription_repo, user_repo

pytestmark = pytest.mark.integration

_SUB_TID = 990002345


async def _cleanup_user():
    async with engine.begin() as conn:
        await conn.execute(delete(User).where(User.telegram_id == _SUB_TID))


@pytest.mark.asyncio
async def test_get_all_subscriptions_returns_seeded_active_rows():
    subs = await subscription_repo.get_all_subscriptions()
    assert len(subs) >= 1
    assert all(s.active for s in subs)


@pytest.mark.asyncio
async def test_lookup_by_country_and_language():
    subs = await subscription_repo.get_all_subscriptions()
    sample = subs[0]

    by_country = await subscription_repo.get_subscription_by_country(sample.country_code)
    assert by_country is not None
    assert by_country.country_code == sample.country_code.upper()

    if sample.language_code:
        by_lang = await subscription_repo.get_subscription_by_language(sample.language_code)
        assert by_lang is not None


@pytest.mark.asyncio
async def test_unknown_country_returns_none():
    assert await subscription_repo.get_subscription_by_country("QQ") is None


@pytest.mark.asyncio
async def test_update_and_check_user_subscription():
    await _cleanup_user()
    try:
        await user_repo.write_to_db_searched_users("x", _SUB_TID)  # create the user
        await subscription_repo.update_user_subscription(
            _SUB_TID, datetime.utcnow() + timedelta(days=5)
        )
        assert await subscription_repo.check_user_subscription(_SUB_TID) is True

        await subscription_repo.update_user_subscription(
            _SUB_TID, datetime.utcnow() - timedelta(days=1)
        )
        assert await subscription_repo.check_user_subscription(_SUB_TID) is False
    finally:
        await _cleanup_user()


@pytest.mark.asyncio
async def test_check_subscription_missing_user_is_false():
    await _cleanup_user()
    assert await subscription_repo.check_user_subscription(_SUB_TID) is False
