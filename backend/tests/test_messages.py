"""Unit tests for the localized subscription-prompt copy (app/core/messages.py)."""

from app.core.messages import get_subscription_button_text, get_subscription_message


def test_subscription_message_localized_and_falls_back_to_english():
    assert get_subscription_message("ru").startswith("⏰")
    assert "trial subscription has expired" in get_subscription_message("en")
    # Unknown language falls back to English.
    assert get_subscription_message("xx") == get_subscription_message("en")
    # Default arg is English.
    assert get_subscription_message() == get_subscription_message("en")


def test_subscription_button_text_localized_and_falls_back():
    assert get_subscription_button_text("en") == "💎 Buy Subscription"
    assert get_subscription_button_text("ru") == "💎 Купить подписку"
    assert get_subscription_button_text("xx") == get_subscription_button_text("en")
