"""Unit tests for the WebSocket ConnectionManager (Phase 1 services layer)."""

from unittest.mock import AsyncMock

import pytest

from app.services.notification_service import ConnectionManager


@pytest.mark.asyncio
async def test_connect_registers_and_accepts():
    m = ConnectionManager()
    ws = AsyncMock()
    await m.connect(ws, 1)
    ws.accept.assert_awaited_once()
    assert m.active_connections[1] is ws


@pytest.mark.asyncio
async def test_connect_replaces_and_closes_old_socket():
    m = ConnectionManager()
    old, new = AsyncMock(), AsyncMock()
    await m.connect(old, 1)
    await m.connect(new, 1)
    old.close.assert_awaited_once()
    assert m.active_connections[1] is new


@pytest.mark.asyncio
async def test_send_payment_success_delivers():
    m = ConnectionManager()
    ws = AsyncMock()
    await m.connect(ws, 1)
    assert await m.send_payment_success(1, "done") is True
    ws.send_json.assert_awaited_once_with({"status": "success", "message": "done"})


@pytest.mark.asyncio
async def test_send_to_missing_user_returns_false():
    assert await ConnectionManager().send_payment_success(99, "x") is False


@pytest.mark.asyncio
async def test_send_failure_prunes_dead_socket():
    m = ConnectionManager()
    ws = AsyncMock()
    ws.send_json.side_effect = RuntimeError("dead")
    await m.connect(ws, 1)
    assert await m.send_payment_success(1, "x") is False
    assert 1 not in m.active_connections  # dead socket pruned


def test_disconnect_removes_user():
    m = ConnectionManager()
    m.active_connections[1] = AsyncMock()
    m.disconnect(1)
    assert 1 not in m.active_connections


@pytest.mark.asyncio
async def test_broadcast_status_connections():
    m = ConnectionManager()
    ws = AsyncMock()
    await m.connect_status(ws)
    assert await m.broadcast_payment_success("hi") is True
    ws.send_json.assert_awaited_once()
    # No status connections -> False
    assert await ConnectionManager().broadcast_payment_success("x") is False
