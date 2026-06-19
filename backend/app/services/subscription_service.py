"""Subscription pricing helpers (moved from db_com.py, Phase 1 services layer).

Also addresses the FX finding (SECURITY-FINDINGS, "convert_price_to_stars hardcoded FX"):
the rates are now a single documented constant, and an **unknown currency no longer silently
prices as USD** — it logs a warning so the mispricing is visible. (A live FX feed computed at
request time is the longer-term fix; the table is the interim, now centralised, source.)
"""

from __future__ import annotations

from app.core.logging import logger

# Telegram's documented peg (~1 USD ≈ 77 Stars).
STARS_PER_USD = 77

# Approximate FX rates to USD. Interim until a live feed replaces them; kept in one place so
# pricing is consistent across every call site (was duplicated/implicit before).
CURRENCY_TO_USD_RATES: dict[str, float] = {
    "USD": 1.0,
    "EUR": 1.1,
    "GBP": 1.25,
    "RUB": 0.011,
    "BYN": 0.39,
    "KZT": 0.002,
    "TRY": 0.037,
    "UZS": 0.000081,
    "UAH": 0.027,
    "BRL": 0.2,
    "AED": 0.27,
    "SAR": 0.27,
    "CAD": 0.74,
    "AUD": 0.67,
    "SEK": 0.095,
    "NOK": 0.093,
    "DKK": 0.15,
}

KNOWN_CURRENCIES = frozenset(CURRENCY_TO_USD_RATES)


def convert_usd_to_stars(usd_amount: float) -> int:
    """Convert USD to Telegram Stars (minimum 1)."""
    return max(1, round(usd_amount * STARS_PER_USD))


def convert_price_to_stars(price: str, currency: str) -> int:
    """Convert a price in any supported currency to Telegram Stars via USD.

    Unknown currencies fall back to a 1:1 USD rate (legacy behaviour) but now emit a WARNING
    instead of silently mispricing. Invalid prices return the 1-star minimum.
    """
    try:
        price_float = float(price)
    except (ValueError, TypeError):
        return 1

    code = (currency or "").upper()
    if code not in CURRENCY_TO_USD_RATES:
        logger.warning(
            "convert_price_to_stars: unknown currency %r — falling back to USD 1:1 rate. "
            "Add it to CURRENCY_TO_USD_RATES or use a known currency.",
            currency,
        )
    rate = CURRENCY_TO_USD_RATES.get(code, 1.0)
    return convert_usd_to_stars(price_float * rate)
