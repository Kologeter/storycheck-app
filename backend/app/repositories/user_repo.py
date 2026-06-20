"""User data-access functions (moved verbatim from db_com.py, Phase 1, Slice 7).

These were a self-contained cluster in db_com (all cross-calls stay within this module). They
open their own AsyncSession on the shared engine, exactly as before. db_com.py re-exports them.
"""

import re

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.db.models import User
from app.db.session import engine


async def select_user(user_id, session=None):
    if session is None:
        async with AsyncSession(engine) as session:
            query = select(User).where(User.telegram_id == user_id)
            result = await session.execute(query)
            user = result.scalars().first()
            return user
    else:
        query = select(User).where(User.telegram_id == user_id)
        result = await session.execute(query)
        user = result.scalars().first()
        return user


async def select_selected_username(username: str) -> list[int]:
    """
    Вернёт список telegram_id всех пользователей,
    у которых в поле User.searched_username (строка через ';')
    встречается данный username и включены уведомления (notify=True).
    """
    async with AsyncSession(engine) as session:
        pattern = f"(^|;){re.escape(username)}(;|$)"
        stmt = select(User.telegram_id).where(
            User.searched_username.op("~")(pattern), User.notify == True
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


async def register_user(user_id):
    async with AsyncSession(engine) as session:
        stmt = User(telegram_id=user_id)


async def write_to_db_searched_users(searched_username: str | None, user_id: int):
    logger.info(f"Добавление поискового запроса {searched_username} для пользователя {user_id}")
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None:
            existing = user.searched_username.rstrip(";") if user.searched_username else ""
            usernames = existing.split(";") if existing else []
            if searched_username and searched_username not in usernames:
                logger.debug(f"Добавление нового поискового запроса {searched_username}")
                if existing:
                    user.searched_username = f"{existing};{searched_username};"
                else:
                    user.searched_username = f"{searched_username};"
        else:
            logger.warning(f"Пользователь {user_id} не найден, создание новой записи")
            user = User(telegram_id=user_id, searched_username=f"{searched_username or ''};")
        session.add(user)
        await session.commit()
        logger.info(
            f"Поисковый запрос {searched_username} успешно добавлен для пользователя {user_id}"
        )


async def get_user_notify(user_id: int):
    usernames = []
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None:
            for username in (user.searched_username or "").split(";"):
                if username.strip():
                    usernames.append(username)
            res = {"usernames": usernames, "notify": user.notify}
            return res
        else:
            return None


async def change_notify(user_id: int):
    """Атомарно инвертирует флаг notify (UPDATE ... SET notify = NOT notify ... RETURNING).

    Без read-modify-write гонки: два параллельных переключения не «теряют» инверсию.
    Возвращает True, если пользователь найден (строка обновлена), иначе False.
    """
    async with AsyncSession(engine) as session:
        result = await session.execute(
            update(User)
            .where(User.telegram_id == user_id)
            .values(notify=~User.notify)
            .returning(User.notify)
        )
        row = result.first()
        await session.commit()
        return row is not None


async def set_block_status_user(user_id: int):
    logger.info(
        f"Установка статуса блокировки для пользователя {user_id} и отключение уведомлений."
    )
    async with AsyncSession(engine) as session:
        stmt = update(User).where(User.telegram_id == user_id).values(blocked=True, notify=False)
        await session.execute(stmt)
        await session.commit()
        logger.info(f"Пользователь {user_id} успешно заблокирован, уведомления отключены.")
        return True
