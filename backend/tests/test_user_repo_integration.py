"""Integration tests for the extracted user_repo against a real PostgreSQL.

Validates that the Phase 1 repository extraction works end-to-end on live Postgres (run with
docker-compose.test.yml; see tests/README). Marked `integration` so it's skipped by default.
"""

import pytest
from sqlalchemy import delete

from app.db.models import User
from app.db.session import engine
from app.repositories import user_repo

pytestmark = pytest.mark.integration

TEST_TID = 990001234


async def _cleanup():
    async with engine.begin() as conn:
        await conn.execute(delete(User).where(User.telegram_id == TEST_TID))


@pytest.mark.asyncio
async def test_user_repo_roundtrip_on_real_db():
    await _cleanup()
    try:
        # create (write_to_db_searched_users creates the user if absent)
        await user_repo.write_to_db_searched_users("targetuser", TEST_TID)

        user = await user_repo.select_user(TEST_TID)
        assert user is not None
        assert user.telegram_id == TEST_TID
        assert "targetuser" in (user.searched_username or "")

        # get_user_notify returns the watched usernames regardless of the notify flag
        info = await user_repo.get_user_notify(TEST_TID)
        assert info is not None
        assert "targetuser" in info["usernames"]

        # change_notify toggles and persists
        before = user.notify
        assert await user_repo.change_notify(TEST_TID) is True
        toggled = await user_repo.select_user(TEST_TID)
        assert toggled.notify != before

        # set_block_status_user blocks and disables notifications
        assert await user_repo.set_block_status_user(TEST_TID) is True
        blocked = await user_repo.select_user(TEST_TID)
        assert blocked.blocked is True
        assert blocked.notify is False
    finally:
        await _cleanup()


@pytest.mark.asyncio
async def test_select_user_missing_returns_none():
    await _cleanup()
    assert await user_repo.select_user(TEST_TID) is None
