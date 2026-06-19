"""Subscription read functions (moved verbatim from db_com.py, Phase 1, Slice 7).

Self-contained reads over the Subscription table; they open their own AsyncSession on the
shared engine, unchanged. db_com.py re-exports them.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Subscription
from app.db.session import engine


async def get_subscription_by_country(country_code: str):
    """Получает подписку по коду страны"""
    async with AsyncSession(engine) as session:
        result = await session.execute(
            select(Subscription)
            .where(Subscription.country_code == country_code.upper(), Subscription.active == True)
            .limit(1)  # Добавляем limit для дополнительной защиты
        )
        return result.scalars().first()  # Безопасное получение первой записи


async def get_subscription_by_language(language_code: str):
    """Устаревшая функция для совместимости. Теперь ищет по country_code"""
    async with AsyncSession(engine) as session:
        result = await session.execute(
            select(Subscription)
            .where(Subscription.language_code == language_code.lower(), Subscription.active == True)
            .limit(1)  # Ограничиваем до одной записи
        )
        return result.scalars().first()  # Возвращаем первую найденную запись или None


async def get_all_subscriptions():
    async with AsyncSession(engine) as session:
        result = await session.execute(select(Subscription).where(Subscription.active == True))
        return result.scalars().all()
