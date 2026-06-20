"""Endpoint tests for payment creation + webhook guards against the refactored app/ layer.

Replaces the old test_payment_processing.py, which patched ``main.*`` symbols that moved out of
main during the Phase 1 split (a mock-on-main no longer reaches the app/ handlers, and the file had
duplicate test names + dict/attr fixture confusion). These patch the actual consumer bindings in
``app.api.routers.payments`` and run without a DB, so they live in the unit suite.
"""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, Mock, patch


def test_robokassa_create_returns_signed_params(client):
    """The Robokassa create endpoint returns the signed invoice params for a user with no sub."""
    with (
        patch("app.api.routers.payments.update_user_activity", new=AsyncMock()),
        patch("app.api.routers.payments.select_user", new=AsyncMock(return_value=None)),
        patch(
            "app.api.routers.payments.check_user_subscription",
            new=AsyncMock(return_value=False),
        ),
    ):
        resp = client.post(
            "/api/payment/robokassa/create",
            json={
                "user_id": 123456789,
                "description": "Test subscription",
                "price": 190.00,
                "currency": "RUB",
                "country": "RU",
                "language": "ru",
            },
        )

    assert resp.status_code == 200
    data = resp.json()
    for key in (
        "MerchantLogin",
        "OutSum",
        "InvId",
        "Description",
        "OutSumCurrency",
        "Shp_userId",
        "SignatureValue",
        "IsTest",
    ):
        assert key in data
    assert data["OutSum"] == "190.00"
    assert data["OutSumCurrency"] == "RUB"
    assert data["Shp_userId"] == 123456789


def test_robokassa_create_short_circuits_for_active_subscriber(client):
    """A user with an active subscription gets subscription_active instead of a new invoice."""
    user = Mock()
    user.subscription = datetime.utcnow() + timedelta(days=5)
    with (
        patch("app.api.routers.payments.update_user_activity", new=AsyncMock()),
        patch("app.api.routers.payments.select_user", new=AsyncMock(return_value=user)),
        patch(
            "app.api.routers.payments.check_user_subscription",
            new=AsyncMock(return_value=True),
        ),
    ):
        resp = client.post(
            "/api/payment/robokassa/create",
            json={
                "user_id": 123456789,
                "description": "x",
                "price": 190.0,
                "currency": "RUB",
                "country": "RU",
                "language": "ru",
            },
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "subscription_active"
    assert body["has_subscription"] is True


def test_stripe_create_payment_intent(client):
    """The Stripe create endpoint returns the PaymentIntent client secret + amount in cents."""
    # The endpoint reads attributes (intent.id / .client_secret / .status), so mock an object.
    intent = Mock(
        id="pi_test_123",
        client_secret="pi_test_123_secret",
        status="requires_payment_method",
    )
    with (
        patch("app.api.routers.payments.update_user_activity", new=AsyncMock()),
        patch("app.api.routers.payments.select_user", new=AsyncMock(return_value=None)),
        patch(
            "app.api.routers.payments.check_user_subscription",
            new=AsyncMock(return_value=False),
        ),
        patch("stripe.PaymentIntent.create", return_value=intent),
    ):
        resp = client.post(
            "/api/payment/stripe/create-payment-intent",
            json={
                "user_id": 123456789,
                "description": "x",
                "price": 2.99,
                "currency": "USD",
                "country": "US",
                "language": "en",
            },
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["payment_intent_id"] == "pi_test_123"
    assert data["client_secret"] == "pi_test_123_secret"
    assert data["amount"] == 299  # price in cents


def test_stripe_create_rejects_invalid_payload(client):
    """Negative price + unsupported currency are rejected by schema validation (422)."""
    resp = client.post(
        "/api/payment/stripe/create-payment-intent",
        json={
            "user_id": 123456789,
            "description": "x",
            "price": -1.0,
            "currency": "INVALID",
            "country": "US",
            "language": "en",
        },
    )
    assert resp.status_code == 422


def test_payment_webhook_rejects_non_whitelisted_ip(client):
    """The unified webhook dispatcher rejects a request from a non-whitelisted IP before any work."""
    resp = client.post(
        "/api/payment/webhook",
        json={},
        headers={"X-Forwarded-For": "192.168.1.1"},
    )
    assert resp.status_code == 400
