"""Unit tests for the WebSocket ConnectionManager (Phase 3) — no real sockets, AsyncMock only."""

from unittest.mock import AsyncMock

import pytest

from app.services.notification_service import ConnectionManager


def _ws():
    ws = AsyncMock()
    ws.accept = AsyncMock()
    ws.send_json = AsyncMock()
    ws.close = AsyncMock()
    return ws


@pytest.mark.asyncio
async def test_connect_then_disconnect_tracks_user():
    m = ConnectionManager()
    ws = _ws()
    await m.connect(ws, 42)
    assert m.active_connections.get(42) is ws
    ws.accept.assert_awaited_once()

    m.disconnect(42)
    assert 42 not in m.active_connections


@pytest.mark.asyncio
async def test_connect_closes_replaced_socket():
    m = ConnectionManager()
    old, new = _ws(), _ws()
    await m.connect(old, 7)
    await m.connect(new, 7)
    old.close.assert_awaited_once()  # replaced socket is closed
    assert m.active_connections[7] is new


@pytest.mark.asyncio
async def test_send_payment_success_to_connected_user():
    m = ConnectionManager()
    ws = _ws()
    await m.connect(ws, 1)
    assert await m.send_payment_success(1, "ok") is True
    ws.send_json.assert_awaited_once()


@pytest.mark.asyncio
async def test_send_payment_success_no_connection_returns_false():
    m = ConnectionManager()
    assert await m.send_payment_success(999, "ok") is False


@pytest.mark.asyncio
async def test_send_payment_success_prunes_dead_socket():
    m = ConnectionManager()
    ws = _ws()
    ws.send_json.side_effect = RuntimeError("socket closed")
    await m.connect(ws, 5)
    assert await m.send_payment_success(5, "ok") is False
    assert 5 not in m.active_connections  # dead socket removed


@pytest.mark.asyncio
async def test_broadcast_no_status_connections_returns_false():
    m = ConnectionManager()
    assert await m.broadcast_payment_success("ok") is False


@pytest.mark.asyncio
async def test_broadcast_to_status_connections():
    m = ConnectionManager()
    ws = _ws()
    await m.connect_status(ws)
    assert await m.broadcast_payment_success("ok") is True
    ws.send_json.assert_awaited_once()

    m.disconnect_status(ws)
    assert ws not in m.status_connections
