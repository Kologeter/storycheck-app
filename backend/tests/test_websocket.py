import pytest
pytestmark = pytest.mark.integration

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch
import json
from datetime import datetime, timedelta

from main import ConnectionManager

# Test the ConnectionManager class
def test_connection_manager_init():
    """Test that the ConnectionManager initializes correctly"""
    manager = ConnectionManager()
    assert isinstance(manager.active_connections, dict)
    assert isinstance(manager.status_connections, list)
    assert len(manager.active_connections) == 0
    assert len(manager.status_connections) == 0

@pytest.mark.asyncio
async def test_connection_manager_connect():
    """Test connecting a user to the ConnectionManager"""
    manager = ConnectionManager()
    websocket = MagicMock()
    websocket.accept = AsyncMock()
    
    user_id = 123456789
    await manager.connect(websocket, user_id)
    
    # Verify the websocket was accepted and stored
    websocket.accept.assert_called_once()
    assert user_id in manager.active_connections
    assert manager.active_connections[user_id] == websocket

@pytest.mark.asyncio
async def test_connection_manager_connect_status():
    """Test connecting a status websocket to the ConnectionManager"""
    manager = ConnectionManager()
    websocket = MagicMock()
    websocket.accept = AsyncMock()
    
    await manager.connect_status(websocket)
    
    # Verify the websocket was accepted and stored
    websocket.accept.assert_called_once()
    assert websocket in manager.status_connections
    assert len(manager.status_connections) == 1

def test_connection_manager_disconnect():
    """Test disconnecting a user from the ConnectionManager"""
    manager = ConnectionManager()
    websocket = MagicMock()
    user_id = 123456789
    
    # Add the connection first
    manager.active_connections[user_id] = websocket
    
    # Now disconnect
    manager.disconnect(user_id)
    
    # Verify the connection was removed
    assert user_id not in manager.active_connections

def test_connection_manager_disconnect_status():
    """Test disconnecting a status websocket from the ConnectionManager"""
    manager = ConnectionManager()
    websocket = MagicMock()
    
    # Add the connection first
    manager.status_connections.append(websocket)
    
    # Now disconnect
    manager.disconnect_status(websocket)
    
    # Verify the connection was removed
    assert websocket not in manager.status_connections

@pytest.mark.asyncio
async def test_connection_manager_send_payment_success():
    """Test sending a payment success message to a user"""
    manager = ConnectionManager()
    websocket = MagicMock()
    websocket.send_json = AsyncMock()
    user_id = 123456789
    message = "Payment successful!"
    
    # Add the connection first
    manager.active_connections[user_id] = websocket
    
    # Send the message
    result = await manager.send_payment_success(user_id, message)
    
    # Verify the message was sent and the result is True
    assert result is True
    websocket.send_json.assert_called_once()
    args, kwargs = websocket.send_json.call_args
    assert args[0]["status"] == "success"
    assert args[0]["message"] == message

@pytest.mark.asyncio
async def test_connection_manager_send_payment_success_no_connection():
    """Test sending a payment success message to a user with no connection"""
    manager = ConnectionManager()
    user_id = 123456789
    message = "Payment successful!"
    
    # Send the message without adding a connection
    result = await manager.send_payment_success(user_id, message)
    
    # Verify the result is False
    assert result is False

@pytest.mark.asyncio
async def test_connection_manager_broadcast_payment_success():
    """Test broadcasting a payment success message to all status connections"""
    manager = ConnectionManager()
    websocket1 = MagicMock()
    websocket1.send_json = AsyncMock()
    websocket2 = MagicMock()
    websocket2.send_json = AsyncMock()
    message = "Payment successful!"
    
    # Add the connections first
    manager.status_connections.append(websocket1)
    manager.status_connections.append(websocket2)
    
    # Broadcast the message
    result = await manager.broadcast_payment_success(message)
    
    # Verify the message was sent to both connections and the result is True
    assert result is True
    websocket1.send_json.assert_called_once()
    websocket2.send_json.assert_called_once()
    args1, kwargs1 = websocket1.send_json.call_args
    args2, kwargs2 = websocket2.send_json.call_args
    assert args1[0]["status"] == "success"
    assert args1[0]["message"] == message
    assert args2[0]["status"] == "success"
    assert args2[0]["message"] == message

@pytest.mark.asyncio
async def test_connection_manager_broadcast_payment_success_no_connections():
    """Test broadcasting a payment success message with no status connections"""
    manager = ConnectionManager()
    message = "Payment successful!"
    
    # Broadcast the message without adding any connections
    result = await manager.broadcast_payment_success(message)
    
    # Verify the result is False
    assert result is False

@pytest.mark.asyncio
async def test_connection_manager_broadcast_payment_success_with_exception():
    """Test broadcasting a payment success message with an exception"""
    manager = ConnectionManager()
    websocket1 = MagicMock()
    websocket1.send_json = AsyncMock()
    websocket2 = MagicMock()
    websocket2.send_json = AsyncMock(side_effect=Exception("Test exception"))
    message = "Payment successful!"
    
    # Add the connections first
    manager.status_connections.append(websocket1)
    manager.status_connections.append(websocket2)
    
    # Broadcast the message
    result = await manager.broadcast_payment_success(message)
    
    # Verify the message was sent to the first connection and the result is True
    assert result is True
    websocket1.send_json.assert_called_once()
    websocket2.send_json.assert_called_once()
    
    # Verify the failed connection was removed
    assert websocket1 in manager.status_connections
    assert websocket2 not in manager.status_connections

# Test the WebSocket endpoints
@pytest.mark.asyncio
async def test_websocket_endpoint(client):
    """Test the WebSocket endpoint for payment notifications"""
    with client.websocket_connect("/ws/payment/123456789") as websocket:
        # Send a message to keep the connection alive
        websocket.send_text("ping")
        
        # Verify we can receive a message
        data = websocket.receive_text()
        assert data == "ping"

@pytest.mark.asyncio
async def test_status_websocket_endpoint(client):
    """Test the WebSocket endpoint for payment status notifications"""
    with client.websocket_connect("/api/payment/status") as websocket:
        # Send a message to keep the connection alive
        websocket.send_text("ping")
        
        # Verify we can receive a message
        data = websocket.receive_text()
        assert data == "ping"

# Test WebSocket disconnection handling
@pytest.mark.asyncio
async def test_websocket_disconnect(client, mock_connection_manager):
    """Test handling WebSocket disconnection"""
    # Configure the mock
    mock_connection_manager.disconnect = MagicMock()
    
    # Connect and then disconnect
    with client.websocket_connect("/ws/payment/123456789") as websocket:
        pass  # WebSocket will be closed when exiting the context
    
    # Verify disconnect was called
    mock_connection_manager.disconnect.assert_called_once_with(123456789)

@pytest.mark.asyncio
async def test_status_websocket_disconnect(client, mock_connection_manager):
    """Test handling status WebSocket disconnection"""
    # Configure the mock
    mock_connection_manager.disconnect_status = MagicMock()
    
    # Connect and then disconnect
    with client.websocket_connect("/api/payment/status") as websocket:
        pass  # WebSocket will be closed when exiting the context
    
    # Verify disconnect_status was called
    mock_connection_manager.disconnect_status.assert_called_once()