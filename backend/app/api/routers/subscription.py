"""Subscription routes (moved from main.py, Phase 1, Slice 11).

Uses the new layers directly: subscription_repo for reads, subscription_service for the
Stars conversion.
"""

from fastapi import APIRouter

from app.core.logging import logger
from app.repositories.subscription_repo import get_all_subscriptions
from app.services.subscription_service import convert_price_to_stars

router = APIRouter(tags=["subscription"])


@router.post("/api/subscription/prices")
async def get_all_subscription_prices():
    """
    Возвращает все доступные цены подписки для всех языков из базы данных
    """
    logger.info("Запрошены все цены подписки")
    subscriptions = await get_all_subscriptions()

    # Преобразуем в формат словаря для совместимости с фронтендом
    prices = {}
    for sub in subscriptions:
        prices[sub.language_code] = {
            "price": float(sub.price),
            "currency": sub.currency,
            "description": sub.description,
            "stars_amount": sub.stars_amount or convert_price_to_stars(sub.price, sub.currency),
        }

    return {"prices": prices}
