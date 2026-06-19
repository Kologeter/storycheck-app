"""Backward-compatibility shim.

Logging moved to ``app.core.logging`` in Phase 1, Slice 2. Existing importers do
``from logger_config import logger``; this keeps that working. New code should import from
``app.core.logging`` directly. This shim will be removed in the final cleanup slice.
"""

from app.core.logging import get_logger, logger, setup_logging

# Legacy alias (the old function was named setup_logger).
setup_logger = setup_logging

__all__ = ["get_logger", "logger", "setup_logger", "setup_logging"]
