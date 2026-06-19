"""Unit tests for Stars currency conversion (Phase 1 services + Phase 2 FX fix)."""

from app.services.subscription_service import (
    KNOWN_CURRENCIES,
    STARS_PER_USD,
    convert_price_to_stars,
    convert_usd_to_stars,
)


def test_convert_usd_to_stars():
    assert convert_usd_to_stars(1) == STARS_PER_USD
    assert convert_usd_to_stars(10) == 770
    assert convert_usd_to_stars(0) == 1  # clamped to the 1-star minimum
    assert convert_usd_to_stars(-5) == 1


def test_convert_price_known_currencies():
    assert convert_price_to_stars("1", "USD") == 77
    assert convert_price_to_stars("100", "RUB") == 85  # 100 * 0.011 * 77 = 84.7 -> 85
    assert convert_price_to_stars("10", "EUR") == 847  # 10 * 1.1 * 77 = 847


def test_convert_price_is_case_insensitive():
    assert convert_price_to_stars("1", "usd") == convert_price_to_stars("1", "USD")


def test_unknown_currency_falls_back_to_usd_rate():
    # No longer silent (logs a warning) but still returns a value (no 500 in payment flows).
    assert convert_price_to_stars("100", "JPY") == convert_usd_to_stars(100.0)
    assert "JPY" not in KNOWN_CURRENCIES


def test_invalid_price_returns_minimum():
    assert convert_price_to_stars("not-a-number", "USD") == 1
    assert convert_price_to_stars("", "USD") == 1


def test_known_currencies_exposed():
    assert {"USD", "EUR", "RUB", "SAR"} <= KNOWN_CURRENCIES
