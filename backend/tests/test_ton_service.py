"""Unit tests for the fail-closed paths of ton_service.verify_ton_transaction (Phase 3).

These exercise the security-critical short-circuits without any network: verification must
return False whenever it is disabled, misconfigured, or given an empty tx hash.
"""

import pytest

from app.core.config import settings
from app.services.ton_service import verify_ton_transaction


@pytest.mark.asyncio
async def test_verify_returns_false_when_disabled(monkeypatch):
    monkeypatch.setattr(settings(), "ton_verify_enabled", False)
    monkeypatch.setattr(settings(), "ton_wallet_address", "EQ_test_wallet")
    assert await verify_ton_transaction("somehash", 1.0) is False


@pytest.mark.asyncio
async def test_verify_returns_false_without_wallet(monkeypatch):
    monkeypatch.setattr(settings(), "ton_verify_enabled", True)
    monkeypatch.setattr(settings(), "ton_wallet_address", "")
    assert await verify_ton_transaction("somehash", 1.0) is False


@pytest.mark.asyncio
async def test_verify_returns_false_for_empty_hash(monkeypatch):
    monkeypatch.setattr(settings(), "ton_verify_enabled", True)
    monkeypatch.setattr(settings(), "ton_wallet_address", "EQ_test_wallet")
    assert await verify_ton_transaction("", 1.0) is False
