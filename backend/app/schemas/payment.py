"""Payment request/response schemas (moved from inline main.py models, Phase 1, Slice 4c).

Validators modernized from pydantic V1 (@validator + class Config) to V2 (@field_validator +
model_config) — behaviour-equivalent.
"""

from typing import Any

from pydantic import BaseModel, field_validator

_SUPPORTED_LANGUAGES = ["ru", "en", "es", "de", "fr", "it", "pt-br", "tr", "uz", "ar", "uk"]


class CreateRobokassaPayment(BaseModel):
    user_id: int
    description: str
    price: float
    currency: str
    country: str
    language: str
    culture: str = "en"  # Добавляем параметр Culture с дефолтным значением
    encoding: str = "utf-8"  # Добавляем параметр Encoding с дефолтным значением

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123456789,
                "description": "Подписка на StoryCheck",
                "price": 190.00,
                "currency": "RUB",
                "country": "RU",
                "language": "ru",
                "culture": "ru",
                "encoding": "utf-8",
            }
        }
    }

    @field_validator("price")
    @classmethod
    def validate_price(cls, v):
        if v <= 0:
            raise ValueError("Цена должна быть положительным числом")
        return v

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v):
        # Поддерживаемые валюты Robokassa
        supported_currencies = [
            "RUB", "EUR", "USD", "KZT", "BYN", "UAH", "UZS", "TRY", "BRL",
            "AED", "SAR", "GBP", "CAD", "AUD", "SEK", "NOK", "DKK",
        ]  # fmt: skip
        if v.upper() not in supported_currencies:
            raise ValueError(
                f"Неподдерживаемая валюта: {v}. Поддерживаемые: {supported_currencies}"
            )
        return v.upper()

    @field_validator("country")
    @classmethod
    def validate_country(cls, v):
        if not v or len(v) != 2:
            raise ValueError("Код страны должен содержать 2 символа")
        return v.upper()

    @field_validator("language")
    @classmethod
    def validate_language(cls, v):
        if v.lower() not in _SUPPORTED_LANGUAGES:
            raise ValueError(f"Неподдерживаемый язык: {v}. Поддерживаемые: {_SUPPORTED_LANGUAGES}")
        return v.lower()


class CreateStripePayment(BaseModel):
    user_id: int
    description: str
    price: float
    currency: str
    country: str
    language: str

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123456789,
                "description": "StoryCheck Subscription",
                "price": 2.99,
                "currency": "USD",
                "country": "US",
                "language": "en",
            }
        }
    }

    @field_validator("price")
    @classmethod
    def validate_price(cls, v):
        if v <= 0:
            raise ValueError("Цена должна быть положительным числом")
        return v

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v):
        # Поддерживаемые валюты Stripe (основные)
        supported_currencies = [
            "USD", "EUR", "GBP", "CAD", "AUD", "RUB", "UAH",
            "TRY", "BRL", "AED", "SAR", "SEK", "NOK", "DKK",
        ]  # fmt: skip
        if v.upper() not in supported_currencies:
            raise ValueError(
                f"Неподдерживаемая валюта: {v}. Поддерживаемые: {supported_currencies}"
            )
        return v.upper()

    @field_validator("country")
    @classmethod
    def validate_country(cls, v):
        if not v or len(v) != 2:
            raise ValueError("Код страны должен содержать 2 символа")
        return v.upper()

    @field_validator("language")
    @classmethod
    def validate_language(cls, v):
        if v.lower() not in _SUPPORTED_LANGUAGES:
            raise ValueError(f"Неподдерживаемый язык: {v}. Поддерживаемые: {_SUPPORTED_LANGUAGES}")
        return v.lower()


class CreateTelegramStarsInvoice(BaseModel):
    user_id: int
    payment_id: str
    title: str
    description: str
    photo_url: str | None = None
    price: float
    currency: str = "USD"
    stars_amount: int | None = None
    payload: str | None = None


class TelegramStarsInvoiceResponse(BaseModel):
    invoice_link: str
    payment_id: str
    stars_amount: int


class TonPaymentNotification(BaseModel):
    user_id: int
    payment_id: str
    transaction: dict[str, Any]
    amount: float | None = None
    price: float | None = None
    currency: str = "TON"
    status: str | None = None
    wallet_address: str | None = None
    payment_type: str | None = None
    timestamp: int | None = None


class TonTransactionStatusRequest(BaseModel):
    transaction_hash: str
    user_id: int


class TonTransactionStatusResponse(BaseModel):
    status: str
    transaction_hash: str
    block_id: str | None = None
    timestamp: int | None = None
    amount: str | None = None
    fee: str | None = None


class CreateTonPayment(BaseModel):
    user_id: int
    description: str
    price: float
    currency: str = "TON"
    country: str
    language: str

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123456789,
                "description": "StoryCheck Subscription",
                "price": 1.5,
                "currency": "TON",
                "country": "RU",
                "language": "ru",
            }
        }
    }

    @field_validator("price")
    @classmethod
    def validate_price(cls, v):
        if v <= 0:
            raise ValueError("Цена должна быть положительным числом")
        return v

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v):
        # Для TON Connect поддерживается только TON
        if v.upper() != "TON":
            raise ValueError("Для TON Connect поддерживается только валюта TON")
        return v.upper()

    @field_validator("country")
    @classmethod
    def validate_country(cls, v):
        if not v or len(v) != 2:
            raise ValueError("Код страны должен содержать 2 символа")
        return v.upper()

    @field_validator("language")
    @classmethod
    def validate_language(cls, v):
        if v.lower() not in _SUPPORTED_LANGUAGES:
            raise ValueError(f"Неподдерживаемый язык: {v}. Поддерживаемые: {_SUPPORTED_LANGUAGES}")
        return v.lower()
