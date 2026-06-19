"""Story-fetching service (Phase 1 services layer).

Orchestrates the StoryProvider chain and exposes a small, typed surface to the API layer,
decoupling routes from the scraper internals. The chain is built by `build_provider_chain()`,
which honours `settings().story_provider` / `settings().testing` to select the network-free
MockStoryProvider for demo/E2E.

NOTE: the real scraper adapters (cloudscraper / storynavigation / insta_viewer) are wired in
when those modules move under app/providers/_internal (Slice 8b). Until then the chain uses the
MockStoryProvider so the service surface and tests are stable.
"""

from __future__ import annotations

from functools import lru_cache

from app.core.config import settings
from app.core.logging import logger
from app.providers.base import StoryProvider, StoryResult
from app.providers.chain import ProviderChain
from app.providers.mock_provider import MockStoryProvider


def _use_mock() -> bool:
    cfg = settings()
    return cfg.testing or cfg.story_provider.lower() == "mock"


def build_default_providers() -> list[StoryProvider]:
    if _use_mock():
        return [MockStoryProvider()]
    # TODO(Slice 8b): real adapters in fallback order
    # [CloudscraperProvider(), StoryNavigationProvider(), InstaViewerProvider()]
    logger.warning(
        "story_service: real provider adapters not wired yet; using MockStoryProvider. "
        "Set STORY_PROVIDER=mock to silence this, or wire adapters in Slice 8b."
    )
    return [MockStoryProvider()]


@lru_cache
def get_provider_chain() -> ProviderChain:
    """Process-wide ProviderChain singleton (built lazily)."""
    return ProviderChain(build_default_providers())


async def fetch_stories(username: str) -> StoryResult | None:
    """Fetch normalized stories for a username via the provider chain (None on a miss)."""
    return await get_provider_chain().fetch_stories(username)


async def fetch_highlights(username: str, user_id: str | int | None = None) -> list[dict]:
    """Fetch normalized highlights for a username via the provider chain."""
    return await get_provider_chain().fetch_highlights(username, user_id)
