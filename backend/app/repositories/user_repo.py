"""User data-access functions (moved verbatim from db_com.py, Phase 1, Slice 7).

These were a self-contained cluster in db_com (all cross-calls stay within this module). They
open their own AsyncSession on the shared engine, exactly as before. db_com.py re-exports them.
"""

import re
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.geo import get_country_by_ip_async, get_country_by_language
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


# ── Searched-username list + trial-attempt counters (moved from db_com.py, Phase 1 split) ──


async def update_user_stories_async(user_id: int, resp: dict[str, Any]) -> None:
    """
    Функция принимает user_id (Telegram ID) и ответ от API storyviewer.
    Извлекает идентификаторы историй из ответа и обновляет поле stories_id
    для соответствующего пользователя в базе данных.
    """
    async with AsyncSession(engine) as session:
        user_info = resp.get("user_info")
        if not user_info:
            print("Нет информации о пользователе в ответе.")
            return

        # Находим пользователя по telegram_id
        result = await session.execute(select(User).where(User.telegram_id == user_id))
        user = result.scalars().first()
        if not user:
            print(f"Пользователь с telegram_id {user_id} не найден.")
            return

        # Извлекаем идентификаторы историй из ответа API
        stories = resp.get("stories", [])
        stories = stories or []  # Добавлено: если stories == None, делаем пустой список
        story_ids = [story.get("id") for story in stories if story.get("id")]
        if not story_ids:
            print("Истории не найдены в ответе.")
            return

        # Объединяем идентификаторы в одну строку через ';'
        user.stories_id = ";".join(story_ids)

        await session.commit()
        username = user_info.get("username", "неизвестно")
        print(
            f"Обновлены истории для пользователя telegram_id {user_id}. "
            f"Новые истории для {username}: {story_ids}"
        )


async def get_searched_username_by_user_id(user_id: int) -> list[str]:
    """
    Получает список искомых username для данного user_id.
    """
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)

        if user and user.searched_username:
            return [u for u in user.searched_username.split(";") if u.strip()]
        return []


async def clear_searched_usernames(user_id: int, username: str):
    """
    Удаляет указанный username из списка searched_username для данного user_id.
    """
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None and user.searched_username:
            usernames = [
                u for u in user.searched_username.split(";") if u.strip() and u.strip() != username
            ]
            user.searched_username = ";".join(usernames) + (";" if usernames else "")
            session.add(user)
            await session.commit()
            logger.info(f"Удалён username '{username}' из searched_username пользователя {user_id}")
            return True
        else:
            logger.warning(
                f"Пользователь {user_id} не найден или список пуст для удаления username '{username}'"
            )
            return False


async def get_trial_notify_attempts(user_id: int) -> int:
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None:
            return user.trial_notify_attempts or 0
        return 0


async def decrement_trial_notify_attempts(user_id: int) -> dict:
    """
    Атомарно уменьшает количество пробных попыток уведомлений на 1 (если их > 0).

    Использует `UPDATE ... WHERE trial_notify_attempts > 0 ... RETURNING` — декремент считается
    в БД, без read-modify-write гонки (две параллельные рассылки больше не «теряют» декремент).
    """
    async with AsyncSession(engine) as session:
        result = await session.execute(
            update(User)
            .where(User.telegram_id == user_id, User.trial_notify_attempts > 0)
            .values(trial_notify_attempts=User.trial_notify_attempts - 1)
            .returning(User.trial_notify_attempts, User.language_code)
        )
        row = result.first()
        await session.commit()

        if row is not None:
            remaining, language_code = row
            return {
                "remaining_attempts": remaining,
                "just_expired": remaining == 0,
                "user_language": language_code or "en",
            }

        # Декремента не было (попыток уже 0 или пользователь не найден) — берём язык для сообщения.
        # Свежая сессия: не переиспользуем закоммиченную (избегаем чтения в окне после commit).
        user = await select_user(user_id)
        return {
            "remaining_attempts": 0,
            "just_expired": False,
            "user_language": (user.language_code or "en") if user else "en",
        }


async def reset_trial_notify_attempts(user_id: int, value: int = 3):
    async with AsyncSession(engine) as session:
        user = await select_user(user_id, session)
        if user is not None:
            user.trial_notify_attempts = value
            await session.commit()
            return user.trial_notify_attempts
        return 0


# ── User lifecycle (moved from db_com.py, Phase 1 split) ──


async def select_users():
    async with AsyncSession(engine) as session:
        query = select(User)
        result = await session.execute(query)
        users = result.scalars().all()
        return users


async def update_user_activity(user_id: int):
    """
    Обновляет время последней активности пользователя в API
    """
    try:
        async with AsyncSession(engine) as session:
            current_time = datetime.utcnow()
            stmt = (
                update(User).where(User.telegram_id == user_id).values(last_activity=current_time)
            )
            await session.execute(stmt)
            await session.commit()
            logger.debug(f"Обновлена активность пользователя {user_id}: {current_time}")
            return True
    except Exception as e:
        logger.error(f"Ошибка при обновлении активности пользователя {user_id}: {e}")
        return False


async def save_user(
    telegram_id: int,
    username: str | None,
    first_name: str | None,
    last_name: str | None,
    language_code: str | None,
    ip_address: str | None = None,
):
    logger.info(f"Сохранение/обновление пользователя {telegram_id}")

    # Определяем страну по IP адресу
    country_code = None
    if ip_address:
        country_code = await get_country_by_ip_async(ip_address)
        logger.debug(f"IP {ip_address} определен как страна: {country_code}")

    # Если не удалось определить страну по IP, пытаемся по языку
    if not country_code and language_code:
        country_code = get_country_by_language(language_code)
        logger.debug(f"Fallback: определена страна {country_code} по языку {language_code}")

    async with AsyncSession(engine) as session:
        result = await session.execute(select(User).filter_by(telegram_id=telegram_id))
        existing_user = result.scalar_one_or_none()
        if not existing_user:
            logger.debug(f"Создание нового пользователя {telegram_id}")
            new_user = User(
                telegram_id=telegram_id,
                username=username or "",
                searched_username="",
                first_name=first_name or "",
                last_name=last_name or "",
                language_code=language_code or "",
                ip_address=ip_address,
                country_code=country_code,
                trial_notify_attempts=3,
            )
            session.add(new_user)
        else:
            logger.debug(f"Обновление существующего пользователя {telegram_id}")
            existing_user.username = username or ""
            existing_user.first_name = first_name or ""
            existing_user.last_name = last_name or ""
            existing_user.language_code = language_code or ""

            # Обновляем IP и страну только если предоставлен новый IP или если страна не была определена ранее
            if ip_address:
                existing_user.ip_address = ip_address
                # Не затираем уже определённую страну значением None при сбое гео-API
                if country_code:
                    existing_user.country_code = country_code
            elif not existing_user.country_code and country_code:
                # Если страна не была определена ранее, но теперь определилась по языку
                existing_user.country_code = country_code

            session.add(existing_user)
        await session.commit()
        logger.info(f"Пользователь {telegram_id} успешно сохранен")
