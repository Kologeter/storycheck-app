"""Integration tests for extracted routers that need a real DB (Phase 1, Slice 11).

Run against live Postgres seeded by init_db (docker-compose.test.yml). Marked integration.
"""

import pytest

pytestmark = pytest.mark.integration


def test_subscription_prices_served(client):
    """subscription router is mounted and returns the seeded prices from the real DB."""
    resp = client.post("/api/subscription/prices")
    assert resp.status_code == 200
    prices = resp.json()["prices"]
    assert isinstance(prices, dict)
    assert len(prices) >= 1
    # Every entry carries the normalized shape the frontend expects.
    sample = next(iter(prices.values()))
    assert {"price", "currency", "description", "stars_amount"} <= set(sample)
