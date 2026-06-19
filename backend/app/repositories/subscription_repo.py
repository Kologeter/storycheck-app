"""Subscription read functions (moved verbatim from db_com.py, Phase 1, Slice 7).

Self-contained reads over the Subscription table; they open their own AsyncSession on the
shared engine, unchanged. db_com.py re-exports them.
"""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.db.models import Subscription, User
from app.db.session import engine
from app.repositories.user_repo import select_user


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


async def update_user_subscription(user_id: int, subscription_end_date: datetime):
    logger.info(f"Обновление подписки для пользователя {user_id} до {subscription_end_date}.")
    async with AsyncSession(engine) as session:
        stmt = (
            update(User)
            .where(User.telegram_id == user_id)
            .values(subscription=subscription_end_date)
        )
        await session.execute(stmt)
        await session.commit()
        logger.info(f"Подписка пользователя {user_id} успешно обновлена.")
        return True


async def check_user_subscription(user_id: int) -> bool:
    """
    Проверяет, активна ли подписка у пользователя.
    """
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user and user.subscription and user.subscription > datetime.utcnow():
            logger.debug(f"Подписка пользователя {user_id} активна до {user.subscription}.")
            return True
        else:
            logger.debug(
                f"Подписка пользователя {user_id} неактивна или истекла. (Subscription: {user.subscription if user else 'N/A'})"
            )
            return False
