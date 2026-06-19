"""Unit tests for the StoryProvider interface, ProviderChain fallback and MockStoryProvider."""

import pytest

from app.providers.base import StoryProvider, StoryResult, UserInfo
from app.providers.chain import ProviderChain
from app.providers.mock_provider import MockStoryProvider


def _result(provider_name: str, n_stories: int = 1) -> StoryResult:
    from app.providers.base import StoryItem

    return StoryResult(
        user_info=UserInfo(user_id=1, username="u"),
        stories=[StoryItem(id=str(i), media_type="image", source="x") for i in range(n_stories)],
        provider=provider_name,
    )


class _FakeProvider:
    """Configurable StoryProvider for chain tests."""

    def __init__(self, name, *, available=True, result=None, raises=False):
        self.name = name
        self._available = available
        self._result = result
        self._raises = raises
        self.called = False

    async def is_available(self):
        return self._available

    async def fetch_stories(self, username):
        self.called = True
        if self._raises:
            raise RuntimeError("boom")
        return self._result

    async def fetch_highlights(self, username, user_id=None):
        return self._result.highlights if self._result else []

    async def fetch_highlight_detail(self, username, highlight_id):
        return self._result


def test_mock_provider_conforms_to_protocol():
    assert isinstance(MockStoryProvider(), StoryProvider)


@pytest.mark.asyncio
async def test_mock_returns_data_and_misses():
    mock = MockStoryProvider()
    hit = await mock.fetch_stories("john")
    assert hit is not None and hit.stories and hit.provider == "mock"
    # Reserved misses fall through (return None).
    assert await mock.fetch_stories("private_account") is None
    assert await mock.fetch_stories("ghost_user_404") is None
    assert await mock.fetch_stories("  ") is None


@pytest.mark.asyncio
async def test_chain_returns_first_non_empty():
    p1 = _FakeProvider("p1", result=None)  # miss
    p2 = _FakeProvider("p2", result=_result("p2", 2))  # hit
    p3 = _FakeProvider("p3", result=_result("p3", 5))
    chain = ProviderChain([p1, p2, p3])
    res = await chain.fetch_stories("u")
    assert res.provider == "p2"
    assert p3.called is False  # short-circuits after the first hit


@pytest.mark.asyncio
async def test_chain_skips_unavailable_providers():
    down = _FakeProvider("down", available=False, result=_result("down"))
    up = _FakeProvider("up", result=_result("up"))
    chain = ProviderChain([down, up])
    res = await chain.fetch_stories("u")
    assert res.provider == "up"
    assert down.called is False


@pytest.mark.asyncio
async def test_chain_swallows_provider_exceptions():
    boom = _FakeProvider("boom", raises=True)
    ok = _FakeProvider("ok", result=_result("ok"))
    chain = ProviderChain([boom, ok])
    res = await chain.fetch_stories("u")
    assert res.provider == "ok"


@pytest.mark.asyncio
async def test_chain_returns_none_when_all_miss():
    chain = ProviderChain([_FakeProvider("a", result=None), _FakeProvider("b", result=None)])
    assert await chain.fetch_stories("u") is None


def test_chain_requires_at_least_one_provider():
    with pytest.raises(ValueError):
        ProviderChain([])
