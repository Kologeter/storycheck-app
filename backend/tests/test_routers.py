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
