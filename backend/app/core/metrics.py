"""Prometheus metrics (Phase 4 — observability).

Exposes default HTTP metrics (request count/latency per handler) plus a few domain counters
that the provider chain and payment service can increment. ``setup_metrics(app)`` instruments
the FastAPI app and mounts ``/metrics``. Strict leaf: stdlib + prometheus + fastapi only.
"""

from __future__ import annotations

from fastapi import FastAPI
from prometheus_client import Counter, Gauge, Histogram
from prometheus_fastapi_instrumentator import Instrumentator

# ── Domain metrics (incremented from services as they migrate) ──
provider_requests_total = Counter(
    "storycheck_provider_requests_total",
    "Story-provider fetch attempts by provider and outcome.",
    labelnames=("provider", "outcome"),  # outcome: hit|miss|error
)

story_fetch_duration_seconds = Histogram(
    "storycheck_story_fetch_duration_seconds",
    "End-to-end story fetch latency through the provider chain.",
    buckets=(0.25, 0.5, 1, 2, 4, 8, 16, 32),
)

payment_events_total = Counter(
    "storycheck_payment_events_total",
    "Payment lifecycle events by provider and status.",
    labelnames=("provider", "status"),  # status: created|success|failed
)

circuit_breaker_open = Gauge(
    "storycheck_circuit_breaker_open",
    "1 while a provider's circuit breaker is open, else 0.",
    labelnames=("provider",),
)


def setup_metrics(app: FastAPI) -> None:
    """Instrument the app with default HTTP metrics and expose /metrics."""
    Instrumentator(
        should_group_status_codes=True,
        should_ignore_untemplated=True,
        excluded_handlers=["/metrics"],
    ).instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
