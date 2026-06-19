"""Unit tests for story_service (Phase 1 services layer).

Under TESTING=1 (set by conftest) the provider chain is the network-free MockStoryProvider,
so these run with no DB/network/Playwright.
"""

import pytest

from app.services import story_service


def test_provider_chain_is_mock_under_testing():
    assert story_service.get_provider_chain().names == ["mock"]


@pytest.mark.asyncio
async def test_fetch_stories_returns_mock_result():
    res = await story_service.fetch_stories("john")
    assert res is not None
    assert res.provider == "mock"
    assert res.stories  # non-empty


@pytest.mark.asyncio
async def test_fetch_stories_miss_returns_none():
    # Reserved mock usernames model the private / not-found miss.
    assert await story_service.fetch_stories("private_account") is None


@pytest.mark.asyncio
async def test_fetch_highlights_returns_list():
    highlights = await story_service.fetch_highlights("john")
    assert isinstance(highlights, list)
    assert len(highlights) >= 1
