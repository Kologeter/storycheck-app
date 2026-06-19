import asyncio
import os
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

# TESTING=1 makes the app's lifespan skip DB init / scheduler / webhook so the
# TestClient can start the app without external infrastructure.
os.environ.setdefault("TESTING", "1")

# Set up environment variables for testing BEFORE importing `main`.
# db_com.py constructs Bot(token=API_TOKEN) at import time, so a VALID-FORMAT token
# must exist before the import (otherwise aiogram raises TokenValidationError).
# setdefault lets a CI environment override these.
os.environ.setdefault("API_TOKEN", "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
os.environ.setdefault("REDIS_PASSWORD", "test_password")
os.environ.setdefault("ROBOKASSA_MERCHANT_LOGIN", "test_merchant")
os.environ.setdefault("ROBOKASSA_PASSWORD_1", "test_password1")
os.environ.setdefault("ROBOKASSA_PASSWORD_2", "test_password2")
os.environ.setdefault("STRIPE_SECRET_KEY", "sk_test_123456789")
os.environ.setdefault("STRIPE_PUBLISHABLE_KEY", "pk_test_123456789")
os.environ.setdefault("STRIPE_WEBHOOK_SECRET", "whsec_test_123456789")
os.environ.setdefault("PROBATION_PERIOD_DAYS", "7")
os.environ.setdefault("HOST", "localhost")
os.environ.setdefault("PORT", "5432")
os.environ.setdefault("USER", "test")
os.environ.setdefault("PASSWORD", "test")
os.environ.setdefault("DATABASE", "test")
# Required by app.core.config.Settings once config is centralised (Phase 1, Slice 1):
# api_token/site_url/stars_price become required fields, so the test env must supply
# them before `main` (and later `app.main`) is imported.
os.environ.setdefault("SITE_URL", "https://test.example.com")
os.environ.setdefault("STARS_PRICE", "100")

# Import the FastAPI app and other necessary components
from main import ConnectionManager, app, bot, celery_app, manager


# Create a fixture for the test client
@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


# Mock the bot for testing
@pytest.fixture
def mock_bot():
    with patch("main.bot") as mock:
        mock.send_message = AsyncMock()
        mock.set_webhook = AsyncMock()
        mock.delete_webhook = AsyncMock()
        mock.session.close = AsyncMock()
        yield mock


# Mock the celery app for testing
@pytest.fixture
def mock_celery():
    with patch("main.celery_app") as mock:
        mock.send_task = MagicMock()
        mock.AsyncResult = MagicMock()
        yield mock


# Mock the database functions
@pytest.fixture
def mock_db():
    with (
        patch("main.init_db", new_callable=AsyncMock) as init_db,
        patch("main.select_user", new_callable=AsyncMock) as select_user,
        patch("main.update_user_subscription", new_callable=AsyncMock) as update_user_subscription,
        patch("main.check_user_subscription", new_callable=AsyncMock) as check_user_subscription,
        patch(
            "main.get_trial_notify_attempts", new_callable=AsyncMock
        ) as get_trial_notify_attempts,
        patch(
            "main.decrement_trial_notify_attempts", new_callable=AsyncMock
        ) as decrement_trial_notify_attempts,
        patch("main.save_payment", new_callable=AsyncMock) as save_payment,
        patch(
            "main.get_subscription_by_language", new_callable=AsyncMock
        ) as get_subscription_by_language,
        patch("main.get_all_subscriptions", new_callable=AsyncMock) as get_all_subscriptions,
        patch("main.change_notify", new_callable=AsyncMock) as change_notify,
        patch("main.save_user", new_callable=AsyncMock) as save_user,
        patch("main.get_user_notify", new_callable=AsyncMock) as get_user_notify,
        patch("main.clear_searched_usernames", new_callable=AsyncMock) as clear_searched_usernames,
    ):
        # Configure default return values for mocks
        user_mock = MagicMock()
        user_mock.subscription = datetime.utcnow() + timedelta(days=7)
        user_mock.language_code = "en"
        select_user.return_value = user_mock

        check_user_subscription.return_value = True
        get_trial_notify_attempts.return_value = 3

        subscription_mock = MagicMock()
        subscription_mock.price = "100.00"
        subscription_mock.currency = "USD"
        subscription_mock.description = "Test Subscription"
        subscription_mock.language_code = "en"
        get_subscription_by_language.return_value = subscription_mock
        get_all_subscriptions.return_value = [subscription_mock]

        change_notify.return_value = True
        clear_searched_usernames.return_value = True

        yield {
            "init_db": init_db,
            "select_user": select_user,
            "update_user_subscription": update_user_subscription,
            "check_user_subscription": check_user_subscription,
            "get_trial_notify_attempts": get_trial_notify_attempts,
            "decrement_trial_notify_attempts": decrement_trial_notify_attempts,
            "save_payment": save_payment,
            "get_subscription_by_language": get_subscription_by_language,
            "get_all_subscriptions": get_all_subscriptions,
            "change_notify": change_notify,
            "save_user": save_user,
            "get_user_notify": get_user_notify,
            "clear_searched_usernames": clear_searched_usernames,
        }


# Mock the connection manager
@pytest.fixture
def mock_connection_manager():
    with patch("main.manager") as mock:
        mock.send_payment_success = AsyncMock(return_value=True)
        mock.broadcast_payment_success = AsyncMock(return_value=True)
        mock.connect = AsyncMock()
        mock.connect_status = AsyncMock()
        mock.disconnect = MagicMock()
        mock.disconnect_status = MagicMock()
        yield mock


# Mock external API requests
@pytest.fixture
def mock_requests():
    with patch("main.requests") as mock:
        response_mock = MagicMock()
        response_mock.json.return_value = {"ok": True, "result": "https://test.invoice.link"}
        response_mock.raise_for_status = MagicMock()
        mock.post.return_value = response_mock
        yield mock


# Mock the conn_to_story module
@pytest.fixture
def mock_conn_to_story():
    with (
        patch("main.req_to_storyviewer", new_callable=AsyncMock) as req_to_storyviewer,
        patch(
            "main.detail_req_to_storyviewer_sync", new_callable=AsyncMock
        ) as detail_req_to_storyviewer_sync,
    ):
        req_to_storyviewer.return_value = {"user_info": {"username": "test_user"}}
        detail_req_to_storyviewer_sync.return_value = {"highlight_info": {"id": "123"}}

        yield {
            "req_to_storyviewer": req_to_storyviewer,
            "detail_req_to_storyviewer_sync": detail_req_to_storyviewer_sync,
        }


# Setup and teardown for event loop
@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()
