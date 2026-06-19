"""Ordered fallback orchestrator over multiple StoryProviders (Phase 1, Slice 8).

Reproduces the legacy behaviour: try providers in order, skip unavailable ones, swallow a
single provider's failure (never let it kill the chain), and return the first non-empty
result. The default chain order mirrors today's fallback:
cloudscraper -> storynavigation -> insta_viewer -> (instagram_direct, opt-in).
"""

from __future__ import annotations

from app.core.logging import get_logger
from app.providers.base import StoryProvider, StoryResult

logger = get_logger()


class ProviderChain:
    def __init__(self, providers: list[StoryProvider]):
        if not providers:
            raise ValueError("ProviderChain requires at least one provider")
        self._providers = providers

    @property
    def names(self) -> list[str]:
        return [p.name for p in self._providers]

    async def fetch_stories(self, username: str) -> StoryResult | None:
        for provider in self._providers:
            try:
                if not await provider.is_available():
                    continue
                result = await provider.fetch_stories(username)
            except Exception as exc:  # one provider must never break the chain
                logger.warning("provider %s failed for %s: %s", provider.name, username, exc)
                continue
            if result and result.stories:
                return result
        return None

    async def fetch_highlights(self, username: str, user_id: str | int | None = None) -> list[dict]:
        for provider in self._providers:
            try:
                if not await provider.is_available():
                    continue
                highlights = await provider.fetch_highlights(username, user_id)
            except Exception as exc:
                logger.warning(
                    "provider %s highlights failed for %s: %s", provider.name, username, exc
                )
                continue
            if highlights:
                return highlights
        return []
