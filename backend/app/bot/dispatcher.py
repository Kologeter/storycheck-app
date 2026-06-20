"""Aiogram Dispatcher builder (moved from the duplicated setup in main.py + tasks.py, Phase 1).

R4 note — intentional dual dispatcher: the web process (main) and the Celery worker (tasks)
each build their OWN Dispatcher; that is correct, they run in separate processes. Because
build_dispatcher() attaches the module-singleton `stars_router`, and aiogram forbids attaching
one Router to two Dispatchers within a single process, build_dispatcher() must be called at
most once per process. Tests import main (one call) but never tasks alongside it.
"""

from aiogram import Dispatcher

from bot_handlers import create_router
from stars import router as stars_router


def build_dispatcher() -> Dispatcher:
    """Create a Dispatcher with the bot-handler router (fresh) + the stars router (singleton)."""
    dp = Dispatcher()
    dp.include_router(create_router())
    dp.include_router(stars_router)
    return dp
