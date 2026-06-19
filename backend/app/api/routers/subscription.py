"""Subscription routes (moved from main.py, Phase 1, Slice 11).

Uses the new layers directly: subscription_repo for reads, subscription_service for the
Stars conversion.
"""

# get_subscription_for_user (legacy db_com) is annotated `-> object | None`; this router reads
# the Subscription attributes off it (correct at runtime). Disable attr-defined until that
# helper is extracted/typed.
# mypy: disable-error-code="attr-defined"

from fastapi import APIRouter, HTTPException, Request

from app.api.deps import rate_limiter
from app.core.logging import logger
from app.repositories.subscription_repo import get_all_subscriptions, get_subscription_by_language
from app.repositories.user_repo import select_user
from app.schemas.user import LanguageRequest, UserPriceRequest
from app.services.subscription_service import convert_price_to_stars
from db_com import get_client_ip, get_subscription_for_user, update_user_activity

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


@router.post("/api/subscription/price/user")
async def get_subscription_price_for_user(request: UserPriceRequest, http_request: Request):
    """
    Возвращает цену подписки для пользователя на основе его IP адреса.
    """
    # Проверяем rate limiting (максимум 5 запросов в 10 секунд)
    if not rate_limiter.is_allowed(
        request.user_id, "price-user", window_seconds=10, max_requests=5
    ):
        logger.warning(f"Rate limit превышен для пользователя {request.user_id} (price-user)")
        raise HTTPException(status_code=429, detail="Too many requests, please wait")

    # Проверяем кеш
    cache_key = f"price_user_{request.user_id}"
    cached_result = rate_limiter.get_cached(cache_key)
    if cached_result:
        logger.debug(f"Возвращаем кешированную цену для пользователя {request.user_id}")
        return cached_result

    logger.info(f"POST запрос цены подписки для пользователя: {request.user_id}")

    # Обновляем активность пользователя
    await update_user_activity(request.user_id)

    # Получаем заголовки запроса для определения IP
    request_headers = dict(http_request.headers)
    client_ip = get_client_ip(request_headers)
    logger.debug(f"IP адрес запроса: {client_ip}")

    # Получаем подходящую подписку для пользователя
    subscription = await get_subscription_for_user(request.user_id, request_headers)

    if not subscription:
        logger.error(f"Не найдена подписка для пользователя {request.user_id}")
        raise HTTPException(status_code=404, detail="Subscription not found")

    # Определяем страну и язык пользователя
    user = await select_user(request.user_id)
    country_code = user.country_code if user else "DEFAULT"
    language_code = user.language_code if user else subscription.language_code or "en"

    logger.info(
        f"Возвращаем цену для пользователя {request.user_id}: {subscription.price} {subscription.currency} (страна: {country_code})"
    )

    response_data = {
        "country": country_code,
        "language": language_code,
        "price": float(subscription.price),
        "currency": subscription.currency,
        "description": subscription.description,
        "stars_amount": subscription.stars_amount
        or convert_price_to_stars(subscription.price, subscription.currency),
    }

    logger.debug(f"Ответ: {response_data}")

    # Кешируем результат
    rate_limiter.set_cache(cache_key, response_data)
    return response_data


@router.post("/api/subscription/price")
async def get_subscription_price_by_language(request: LanguageRequest):
    """
    УСТАРЕВШИЙ ENDPOINT: Возвращает цену подписки в зависимости от языка пользователя.
    Рекомендуется использовать /api/subscription/price/user для более точного определения цены по IP.
    """
    logger.warning(f"УСТАРЕВШИЙ ENDPOINT: запрос цены подписки для языка: {request.language_code}")

    # Валидация входных данных
    if not request.language_code or not request.language_code.strip():
        logger.warning("Получен пустой language_code")
        raise HTTPException(status_code=400, detail="language_code is required and cannot be empty")

    language = request.language_code.lower().strip()
    logger.debug(f"Обработанный язык: {language}")

    # Получаем подписку из базы данных
    subscription = await get_subscription_by_language(language)

    # Если язык не найден, используем английский по умолчанию
    if not subscription:
        logger.info(
            f"Подписка для языка '{language}' не найдена, используем английский по умолчанию"
        )
        subscription = await get_subscription_by_language("en")
        language = "en"

    if not subscription:
        logger.error(
            f"Не найдена подписка для языка {request.language_code} и английского по умолчанию"
        )
        raise HTTPException(status_code=404, detail="Subscription not found")

    logger.info(
        f"Возвращаем цену для языка {language}: {subscription.price} {subscription.currency}"
    )

    response_data = {
        "language": language,
        "price": float(subscription.price),
        "currency": subscription.currency,
        "description": subscription.description,
        "stars_amount": subscription.stars_amount
        or convert_price_to_stars(subscription.price, subscription.currency),
    }

    logger.debug(f"Ответ: {response_data}")
    return response_data
