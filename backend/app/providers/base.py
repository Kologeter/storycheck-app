"""The StoryProvider interface and its normalized result types (Phase 1, Slice 8).

Every legacy scraper returns the same loose dict shape
``{user_info/user_profile, stories:[{id,media_type,source,taken_at}], highlights:[...]}``.
``StoryResult`` formalises that so services depend on a typed contract, not on each
provider's quirks. Strict leaf: stdlib only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class StoryItem:
    id: str
    media_type: str  # "image" | "video"
    source: str  # CDN-prefixed image URL or decoded video URL
    taken_at: str | None = None


@dataclass(frozen=True)
class UserInfo:
    user_id: str | int | None
    username: str | None
    is_private: bool = False
    full_name: str | None = None
    profile_pic_url: str | None = None
    followers: int | None = None
    following: int | None = None
    posts: int | None = None
    biography: str | None = None


@dataclass(frozen=True)
class StoryResult:
    user_info: UserInfo
    stories: list[StoryItem] = field(default_factory=list)
    highlights: list[dict] = field(default_factory=list)
    provider: str = ""  # which provider produced this (telemetry)


@runtime_checkable
class StoryProvider(Protocol):
    """One Instagram story source. Implementations must be safe to call concurrently."""

    name: str

    async def is_available(self) -> bool:
        """Cheap liveness / circuit-breaker check; the chain skips unavailable providers."""
        ...

    async def fetch_stories(self, username: str) -> StoryResult | None:
        """Normalized stories + profile, or None on a miss so the chain falls through."""
        ...

    async def fetch_highlights(self, username: str, user_id: str | int | None = None) -> list[dict]:
        """Normalized highlights list (may be empty)."""
        ...

    async def fetch_highlight_detail(self, username: str, highlight_id: str) -> StoryResult | None:
        """Detailed media for one highlight reel."""
        ...
