"""Payment-status WebSocket routes (moved from main.py, Phase 1, Slice 11).

Use the shared ConnectionManager singleton (app.services.notification_service).
"""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.logging import logger
from app.services.notification_service import manager

router = APIRouter(tags=["payments-ws"])


@router.websocket("/ws/payment/{user_id}")
async def websocket_endpoint(websocket: WebSocket, user_id: int):
    """
    WebSocket endpoint for payment notifications.
    Client should connect to this endpoint during payment process.
    When payment is successful, a success message will be sent through this connection.
    """
    try:
        await manager.connect(websocket, user_id)
        logger.info(f"WebSocket connection established for user {user_id}")

        try:
            # Keep the connection open until client disconnects
            while True:
                # Wait for any message from client (just to keep connection alive)
                data = await websocket.receive_text()  # noqa: F841
        except WebSocketDisconnect:
            logger.info(f"WebSocket disconnected for user {user_id}")
        finally:
            # Clean up the connection
            manager.disconnect(user_id)
    except Exception as e:
        logger.error(f"Error in WebSocket connection for user {user_id}: {e}")
        if user_id in manager.active_connections:
            manager.disconnect(user_id)


@router.websocket("/api/payment/status")
async def status_websocket_endpoint(websocket: WebSocket):
    """
    WebSocket endpoint for payment status notifications without user_id.
    This endpoint is used by the frontend to receive payment status updates.
    """
    try:
        await manager.connect_status(websocket)
        logger.info("WebSocket status connection established")

        try:
            # Keep the connection open until client disconnects
            while True:
                # Wait for any message from client (just to keep connection alive)
                data = await websocket.receive_text()  # noqa: F841
        except WebSocketDisconnect:
            logger.info("WebSocket status connection disconnected")
        finally:
            # Clean up the connection
            manager.disconnect_status(websocket)
    except Exception as e:
        logger.error(f"Error in WebSocket status connection: {e}")
        manager.disconnect_status(websocket)
