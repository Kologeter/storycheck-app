"""Phase 4: the /metrics endpoint serves Prometheus text and domain metrics are usable."""


def test_metrics_endpoint_serves_prometheus(client):
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    assert "# HELP" in resp.text


def test_domain_metrics_are_defined_and_incrementable():
    from app.core.metrics import (
        circuit_breaker_open,
        payment_events_total,
        provider_requests_total,
        story_fetch_duration_seconds,
    )

    provider_requests_total.labels(provider="mock", outcome="hit").inc()
    payment_events_total.labels(provider="stars", status="success").inc()
    circuit_breaker_open.labels(provider="storynavigation").set(1)
    story_fetch_duration_seconds.observe(0.5)
    # Reaching here without raising means the metric families are registered correctly.
