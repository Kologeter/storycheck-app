"""The single shared aiogram Bot instance (Phase 1, Slice 6).

Previously three separate ``Bot(token=...)`` objects existed (main.py, db_com.py, tasks.py).
They are consolidated here behind a cached ``get_bot()`` so the whole process shares one Bot
(one HTTP session). Strict leaf: imports only aiogram + app.core.config.
"""

from functools import lru_cache

from aiogram import Bot

from app.core.config import settings


@lru_cache
def get_bot() -> Bot:
    """Return the process-wide Bot singleton (built lazily on first access)."""
    return Bot(token=settings().api_token)
