"""A network-free StoryProvider backed by in-memory fixtures (Phase 1, Slice 8).

Lets the app run end to end — demo mode, local development and E2E tests — without touching
Instagram, any proxy, Playwright or Redis. Selected when ``settings().testing`` is set or via
an explicit ``STORY_PROVIDER=mock`` switch in the chain factory.
"""

from __future__ import annotations

from app.providers.base import StoryItem, StoryProvider, StoryResult, UserInfo

# A couple of deterministic public accounts for demos/tests. Anything not listed returns a
# generic non-empty result; the reserved usernames below model the private / not-found misses.
_PRIVATE = "private_account"
_NOT_FOUND = "ghost_user_404"


def _default_result(username: str) -> StoryResult:
    return StoryResult(
        user_info=UserInfo(
            user_id=1000,
            username=username,
            is_private=False,
            full_name=f"Mock {username}",
            profile_pic_url="https://cdn.example.test/mock/avatar.jpg",
            followers=1234,
            following=321,
            posts=42,
        ),
        stories=[
            StoryItem(
                id="mock-story-1",
                media_type="image",
                source="https://cdn.example.test/mock/story1.jpg",
                taken_at="2026-06-19T10:00:00Z",
            ),
            StoryItem(
                id="mock-story-2",
                media_type="video",
                source="https://cdn.example.test/mock/story2.mp4",
                taken_at="2026-06-19T11:30:00Z",
            ),
        ],
        highlights=[{"id": "mock-hl-1", "title": "Travel", "cover": ""}],
        provider="mock",
    )


class MockStoryProvider:
    """In-memory StoryProvider. Implements the StoryProvider Protocol structurally."""

    name = "mock"

    def __init__(self, fixtures: dict[str, StoryResult] | None = None):
        self._fixtures = fixtures or {}

    async def is_available(self) -> bool:
        return True

    async def fetch_stories(self, username: str) -> StoryResult | None:
        if username in self._fixtures:
            return self._fixtures[username]
        if username in (_PRIVATE, _NOT_FOUND) or not username.strip():
            return None  # miss -> chain falls through
        return _default_result(username)

    async def fetch_highlights(self, username: str, user_id: str | int | None = None) -> list[dict]:
        result = await self.fetch_stories(username)
        return result.highlights if result else []

    async def fetch_highlight_detail(self, username: str, highlight_id: str) -> StoryResult | None:
        return await self.fetch_stories(username)


# Structural conformance guard (fails fast at import if the Protocol drifts).
_: StoryProvider = MockStoryProvider()
