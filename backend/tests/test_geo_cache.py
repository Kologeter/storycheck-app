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


@pytest.mark.asyncio
async def test_country_by_ip_async_evicts_oldest_at_capacity():
    """At capacity the cache evicts the single oldest entry (FIFO), not the whole cache."""
    db_com._country_by_ip_cache.clear()
    with (
        patch.object(db_com, "_COUNTRY_CACHE_MAX", 3),
        patch("db_com.get_country_by_ip", return_value="US"),
    ):
        for octet in range(3):  # fill to capacity: 0.0.0.0, 0.0.0.1, 0.0.0.2
            await db_com.get_country_by_ip_async(f"0.0.0.{octet}")
        assert len(db_com._country_by_ip_cache) == 3
        await db_com.get_country_by_ip_async("0.0.0.9")  # overflow → evict oldest

    # Oldest ("0.0.0.0") evicted; newest kept; size stays bounded (no full clear).
    assert len(db_com._country_by_ip_cache) == 3
    assert "0.0.0.0" not in db_com._country_by_ip_cache
    assert "0.0.0.9" in db_com._country_by_ip_cache
    assert "0.0.0.2" in db_com._country_by_ip_cache
