"""Unit tests for the payment schemas + validators (moved from main.py, Phase 1, Slice 4c)."""

import pytest
from pydantic import ValidationError

from app.schemas.payment import (
    CreateRobokassaPayment,
    CreateStripePayment,
    CreateTonPayment,
)


def test_robokassa_normalizes_case():
    r = CreateRobokassaPayment(
        user_id=1, description="d", price=190.0, currency="rub", country="ru", language="RU"
    )
    assert r.currency == "RUB"
    assert r.country == "RU"
    assert r.language == "ru"


def test_robokassa_rejects_unsupported_currency():
    with pytest.raises(ValidationError):
        CreateRobokassaPayment(
            user_id=1, description="d", price=1.0, currency="JPY", country="JP", language="en"
        )


def test_price_must_be_positive():
    with pytest.raises(ValidationError):
        CreateStripePayment(
            user_id=1, description="d", price=0, currency="USD", country="US", language="en"
        )


def test_country_must_be_two_chars():
    with pytest.raises(ValidationError):
        CreateStripePayment(
            user_id=1, description="d", price=1.0, currency="USD", country="USA", language="en"
        )


def test_ton_only_accepts_ton_currency():
    ok = CreateTonPayment(
        user_id=1, description="d", price=1.5, currency="ton", country="RU", language="ru"
    )
    assert ok.currency == "TON"
    with pytest.raises(ValidationError):
        CreateTonPayment(
            user_id=1, description="d", price=1.5, currency="USD", country="RU", language="ru"
        )
