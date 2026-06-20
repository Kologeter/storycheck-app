"""Unit tests for the circuit-breaker dict bounding (Phase 2 — unbounded-dict finding)."""

from storynavigationapi import _CIRCUIT_BREAKER_CAP, _prune_circuit_breaker


def test_prune_drops_closed_entries_when_over_cap():
    now = 1000.0
    breaker = {
        f"closed{i}": {"failures": 0, "opened_until": now - 1}
        for i in range(_CIRCUIT_BREAKER_CAP + 50)
    }
    # A currently-open breaker must survive pruning.
    breaker["open"] = {"failures": 3, "opened_until": now + 100}

    _prune_circuit_breaker(breaker, now)

    assert "open" in breaker
    # The closed (expired) entries were dropped because the dict was over the cap.
    assert len(breaker) <= _CIRCUIT_BREAKER_CAP


def test_prune_is_noop_under_cap():
    now = 1000.0
    breaker = {f"k{i}": {"opened_until": now - 1} for i in range(10)}
    _prune_circuit_breaker(breaker, now)
    assert len(breaker) == 10
