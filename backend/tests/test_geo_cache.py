"""Regression tests for the async geolocation wrapper (Phase 2 — blocking-I/O finding).

get_country_by_ip is a blocking urllib call; get_country_by_ip_async must offload it to an
executor (so it never blocks the event loop) and cache successful lookups per IP.
"""

from unittest.mock import patch

import pytest

import db_com


@pytest.mark.asyncio
async def test_country_by_ip_async_caches_successful_lookups():
    db_com._country_by_ip_cache.clear()
    calls = []

    def fake(ip):
        calls.append(ip)
        return "US"

    with patch("db_com.get_country_by_ip", side_effect=fake):
        first = await db_com.get_country_by_ip_async("8.8.8.8")
        second = await db_com.get_country_by_ip_async("8.8.8.8")

    assert first == "US"
    assert second == "US"
    # Second call is served from the cache — the blocking lookup runs only once.
    assert calls == ["8.8.8.8"]


@pytest.mark.asyncio
async def test_country_by_ip_async_does_not_cache_failures():
    db_com._country_by_ip_cache.clear()
    calls = []

    def fake(ip):
        calls.append(ip)
        return None

    with patch("db_com.get_country_by_ip", side_effect=fake):
        await db_com.get_country_by_ip_async("1.2.3.4")
        await db_com.get_country_by_ip_async("1.2.3.4")

    # Failed lookups are not cached, so a transient API error retries next time.
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_country_by_ip_async_short_circuits_empty_ip():
    db_com._country_by_ip_cache.clear()
    with patch("db_com.get_country_by_ip") as sync_lookup:
        result = await db_com.get_country_by_ip_async("")
    assert result is None
    sync_lookup.assert_not_called()
