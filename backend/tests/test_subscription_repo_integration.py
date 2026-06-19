"""Integration tests for the extracted subscription_repo against a real PostgreSQL.

Reads the subscriptions seeded by init_db (see docker-compose.test.yml / tests/README).
Marked `integration` so it's skipped by default.
"""

import pytest

from app.repositories import subscription_repo

pytestmark = pytest.mark.integration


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
