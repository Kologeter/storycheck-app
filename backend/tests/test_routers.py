"""Smoke tests for extracted API routers (Phase 1, Slice 11)."""


def test_circuit_breaker_status_endpoint_served(client):
    """The diagnostics router is mounted and the status endpoint responds."""
    resp = client.get("/api/circuit-breaker-status")
    assert resp.status_code == 200
    assert resp.json()["success"] is True


def test_reset_circuit_breaker_requires_admin(client):
    """Without a valid admin token the reset endpoint is fail-closed (403)."""
    resp = client.post("/api/reset-circuit-breaker", params={"username": "someone"})
    assert resp.status_code == 403


def test_admin_routes_are_fail_closed_without_token(client):
    """The admin router is mounted and every route is gated by require_admin (403)."""
    assert client.get("/api/admin/expiring_subscriptions").status_code == 403
    assert client.post("/api/admin/test_subscription_reminders").status_code == 403
    assert client.get("/api/debug/headers").status_code == 403


def test_delete_username_validates_required_fields(client):
    """users router mounted: missing user_id/username short-circuits before any DB call."""
    resp = client.post("/api/delete_username", json={})
    assert resp.status_code == 200
    assert resp.json() == {"success": False, "error": "user_id and username are required"}


def test_getstory_rejects_empty_username(client):
    """stories router mounted: an empty username short-circuits before any scraper/DB call."""
    resp = client.post("/api/getstory", json={"user_id": 1, "searched_username": "   "})
    assert resp.status_code == 200
    assert resp.json() == {"error": "Username cannot be empty", "status": "invalid_input"}


def test_gethighlights_rejects_empty_username(client):
    """gethighlights mounted: empty username short-circuits before any scraper/DB call."""
    resp = client.post("/api/gethighlights", json={"user_id": 1, "searched_username": ""})
    assert resp.status_code == 200
    assert resp.json() == {"error": "Username cannot be empty", "status": "invalid_input"}


def test_create_invoice_returns_link(client, monkeypatch):
    """payments router mounted: create-invoice maps the Telegram API result (requests mocked)."""
    from unittest.mock import MagicMock

    fake_resp = MagicMock()
    fake_resp.json.return_value = {"ok": True, "result": "https://t.me/$invoice_xyz"}
    fake_resp.raise_for_status.return_value = None
    monkeypatch.setattr("app.api.routers.payments.requests.post", lambda *a, **k: fake_resp)

    resp = client.post(
        "/create-invoice",
        json={"title": "t", "description": "d", "payload": "p", "amount": 100, "label": "Stars"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"invoiceLink": "https://t.me/$invoice_xyz"}


def test_telegram_stars_statistics_requires_admin(client):
    """payments router mounted: the stars statistics route is fail-closed (403) without admin."""
    assert client.get("/api/payment/telegram-stars/statistics").status_code == 403


def test_telegram_stars_create_invoice_validates_body(client):
    """payments router mounted: invalid create-invoice body fails validation (422) before any DB/bot call."""
    resp = client.post("/api/payment/telegram-stars/create-invoice", json={})
    assert resp.status_code == 422


def test_telegram_stars_webhook_rejects_untrusted_ip(client):
    """payments router mounted: the stars webhook rejects an unparseable client IP (400) up front."""
    resp = client.post("/api/payment/telegram-stars/webhook", json={})
    assert resp.status_code == 400
    assert resp.json() == {"ok": False}


def test_robokassa_webhook_rejects_untrusted_ip(client):
    """payments router mounted: robokassa webhook rejects an IP not in the whitelist (403) up front."""
    resp = client.post(
        "/api/payment/robokassa/webhook",
        headers={"X-Forwarded-For": "1.2.3.4"},
        data={"OutSum": "100", "InvId": "1", "SignatureValue": "x"},
    )
    assert resp.status_code == 403
    assert resp.text == "bad request"


def test_robokassa_create_validates_body(client):
    """payments router mounted: robokassa create rejects an invalid body (422) before any DB call."""
    resp = client.post("/api/payment/robokassa/create", json={"user_id": 1})
    assert resp.status_code == 422


def test_stripe_create_validates_body(client):
    """payments router mounted: stripe create rejects an invalid body (422) before any Stripe call."""
    resp = client.post("/api/payment/stripe/create-payment-intent", json={"user_id": 1})
    assert resp.status_code == 422


def test_ton_routes_validate_body(client):
    """payments router mounted: TON routes reject invalid bodies (422) before any DB/chain call."""
    assert client.post("/api/ton-payment/notify", json={}).status_code == 422
    assert client.post("/api/ton-payment", json={}).status_code == 422
    assert client.post("/api/ton-transaction-status", json={}).status_code == 422


def test_stars_result_requires_auth(client):
    """payments router mounted: the stars result route is fail-closed (401 without Telegram initData).

    H2 hardening — without verified initData the client-supplied user_id path is unreachable, so a
    payment record can no longer be enumerated unauthenticated.
    """
    assert client.get("/api/payment/telegram-stars/result").status_code == 401


def test_payment_webhook_dispatcher_rejects_bad_ip(client):
    """payments router mounted: the unified /api/payment/webhook dispatcher rejects an unparseable IP (400)."""
    resp = client.post("/api/payment/webhook", json={})
    assert resp.status_code == 400


def test_telegram_webhook_rejects_untrusted_ip(client):
    """telegram router mounted: /api/webhook rejects an unparseable client IP (400) up front."""
    resp = client.post("/api/webhook", json={})
    assert resp.status_code == 400
    assert resp.json() == {"ok": False}


def test_subscription_status_blocks_idor_with_mismatched_init_data(client):
    """IDOR hardening: valid initData for a different user blocks the request (403, before any DB)."""
    import hashlib
    import hmac
    import json
    import time
    from urllib.parse import urlencode

    from app.core.config import settings

    token = settings().api_token
    fields = {"auth_date": str(int(time.time())), "user": json.dumps({"id": 999})}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    init_data = urlencode({**fields, "hash": digest})

    resp = client.post(
        "/api/user/subscription-status",
        json={"user_id": 555},  # client claims 555, but initData proves 999
        headers={"X-Telegram-Init-Data": init_data},
    )
    assert resp.status_code == 403


def test_payment_ws_connect_and_disconnect(client):
    """payments_ws router mounted: the connect/disconnect lifecycle runs (no client receive)."""
    with client.websocket_connect("/ws/payment/777"):
        pass
    with client.websocket_connect("/api/payment/status"):
        pass
