"""Integration tests for extracted routers that need a real DB (Phase 1, Slice 11).

Run against live Postgres seeded by init_db (docker-compose.test.yml). Marked integration.
"""

import pytest

pytestmark = pytest.mark.integration


def test_subscription_pricing_routes_served(client):
    """The subscription router serves both pricing routes against the real seeded DB.

    Both calls live in one test (one TestClient -> one event loop): SQLAlchemy's async engine
    pools connections per loop, so separate TestClient tests would clash on the session loop.
    """
    # /api/subscription/prices — all seeded prices, normalized shape.
    r1 = client.post("/api/subscription/prices")
    assert r1.status_code == 200
    prices = r1.json()["prices"]
    assert isinstance(prices, dict) and len(prices) >= 1
    sample = next(iter(prices.values()))
    assert {"price", "currency", "description", "stars_amount"} <= set(sample)

    # /api/subscription/price — by-language lookup (en is seeded).
    r2 = client.post("/api/subscription/price", json={"language_code": "en"})
    assert r2.status_code == 200
    body = r2.json()
    assert body["language"] == "en"
    assert {"price", "currency", "stars_amount"} <= set(body)
