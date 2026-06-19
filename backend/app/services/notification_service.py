"""WebSocket connection manager for real-time payment status (moved from main.py, Phase 1).

Tracks per-user sockets and anonymous status sockets, closing a replaced socket and pruning
dead ones (the Pass-3 hardening). main.py re-exports ConnectionManager + the `manager` singleton.
"""

from __future__ import annotations

from fastapi import WebSocket

from app.core.logging import logger


class ConnectionManager:
    def __init__(self):
        # Dictionary to store active connections by user_id
        self.active_connections: dict[int, WebSocket] = {}
        # List to store connections without user_id (for /api/payment/status endpoint)
        self.status_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket, user_id: int):
        await websocket.accept()
        # Закрываем предыдущий сокет этого пользователя, чтобы не оставлять висящих соединений
        old = self.active_connections.get(user_id)
        if old is not None and old is not websocket:
            try:
                await old.close()
            except Exception:
                pass
        self.active_connections[user_id] = websocket
        logger.info(f"WebSocket connection established for user {user_id}")

    async def connect_status(self, websocket: WebSocket):
        await websocket.accept()
        self.status_connections.append(websocket)
        logger.info("WebSocket status connection established")

    def disconnect(self, user_id: int):
        if user_id in self.active_connections:
            del self.active_connections[user_id]
            logger.info(f"WebSocket connection closed for user {user_id}")

    def disconnect_status(self, websocket: WebSocket):
        if websocket in self.status_connections:
            self.status_connections.remove(websocket)
            logger.info("WebSocket status connection closed")

    async def send_payment_success(self, user_id: int, message: str):
        if user_id in self.active_connections:
            try:
                await self.active_connections[user_id].send_json(
                    {"status": "success", "message": message}
                )
                logger.info(f"Payment success message sent to user {user_id}")
                return True
            except Exception as e:
                logger.error(f"Error sending payment success message to user {user_id}: {e}")
                self.disconnect(user_id)  # убираем мёртвый сокет
                return False
        else:
            logger.warning(f"No active WebSocket connection for user {user_id}")
            return False

    async def broadcast_payment_success(self, message: str):
        """Send success message to all status connections"""
        if not self.status_connections:
            logger.warning("No active status WebSocket connections")
            return False

        success = False
        for websocket in self.status_connections[
            :
        ]:  # Create a copy to avoid modification during iteration
            try:
                await websocket.send_json({"status": "success", "message": message})
                success = True
                logger.info("Payment success message broadcast to status connection")
            except Exception as e:
                logger.error(f"Error sending payment success message to status connection: {e}")
                # Remove failed connection
                try:
                    self.status_connections.remove(websocket)
                except ValueError:
                    pass

        return success


# Process-wide connection manager instance.
manager = ConnectionManager()
