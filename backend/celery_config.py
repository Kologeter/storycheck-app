"""Backward-compatibility shim.

The Celery app moved to ``app.core.celery`` in Phase 1, Slice 3. Existing importers do
``from celery_config import celery_app``; this keeps that working. New code should import from
``app.core.celery`` directly. Removed in the final cleanup slice.
"""

from dotenv import load_dotenv

# Preserve the legacy env-load side effect: this module historically called load_dotenv() at
# import, populating os.environ for the not-yet-migrated os.getenv consumers in worker startup.
load_dotenv()

from app.core.celery import celery_app
from app.core.config import settings

# Legacy module-level names (kept for parity; only celery_app has known importers).
CELERY_BROKER_URL = settings().effective_celery_broker_url
CELERY_RESULT_BACKEND = settings().effective_celery_result_backend

__all__ = ["CELERY_BROKER_URL", "CELERY_RESULT_BACKEND", "celery_app"]
