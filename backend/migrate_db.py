#!/usr/bin/env python3
"""
Скрипт миграции базы данных для обновления trial_notify_attempts до 3
и удаления неиспользуемого поля trial_search_attempts
"""
import asyncio
import os
from dotenv import load_dotenv
from sqlalchemy import text
from db_com import engine, AsyncSession, select, User, logger

async def migrate_database():
    """
    Выполняет миграцию базы данных:
    1. Удаляет столбец trial_search_attempts (если существует)
    2. Обновляет trial_notify_attempts для всех пользователей до 3
    """
    logger.info("🚀 Начало миграции базы данных...")
    
    async with AsyncSession(engine) as session:
        try:
            # 1. Проверяем и удаляем столбец trial_search_attempts (если существует)
            try:
                await session.execute(text("ALTER TABLE users DROP COLUMN trial_search_attempts"))
                await session.commit()
                logger.info("✅ Столбец trial_search_attempts успешно удален")
            except Exception as e:
                await session.rollback()
                if "does not exist" in str(e).lower() or "doesn't exist" in str(e).lower():
                    logger.info("ℹ️ Столбец trial_search_attempts уже отсутствует")
                else:
                    logger.warning(f"⚠️ Ошибка при удалении столбца trial_search_attempts: {e}")
            
            # 2. Обновляем trial_notify_attempts для всех пользователей
            stmt = select(User).where(
                (User.trial_notify_attempts > 3) | 
                (User.trial_notify_attempts.is_(None)) |
                (User.trial_notify_attempts == 0)
            )
            result = await session.execute(stmt)
            users_to_update = result.scalars().all()
            
            updated_count = 0
            for user in users_to_update:
                old_value = user.trial_notify_attempts
                user.trial_notify_attempts = 3
                session.add(user)
                updated_count += 1
                logger.debug(f"Пользователь {user.telegram_id}: {old_value} → 3")
            
            await session.commit()
            logger.info(f"✅ Обновлено {updated_count} пользователей с trial_notify_attempts = 3")
            
            # 3. Статистика после миграции
            total_users_stmt = select(User)
            total_result = await session.execute(total_users_stmt)
            total_users = len(total_result.scalars().all())
            
            logger.info(f"📊 Статистика после миграции:")
            logger.info(f"   • Всего пользователей: {total_users}")
            logger.info(f"   • Обновлено записей: {updated_count}")
            logger.info(f"🎉 Миграция завершена успешно!")
            
        except Exception as e:
            await session.rollback()
            logger.error(f"❌ Ошибка при выполнении миграции: {e}")
            raise

async def main():
    """Главная функция"""
    # Загружаем переменные окружения
    load_dotenv()
    
    logger.info("🔄 Запуск миграции базы данных...")
    logger.info("📋 Изменения:")
    logger.info("   • Удаление trial_search_attempts (если существует)")
    logger.info("   • Установка trial_notify_attempts = 3 для всех пользователей")
    logger.info("   • Поиск историй теперь безлимитный")
    logger.info("   • Уведомления ограничены 3 попытками")
    
    try:
        await migrate_database()
        logger.info("✨ Миграция завершена! Можете перезапускать приложение.")
    except Exception as e:
        logger.error(f"💥 Критическая ошибка миграции: {e}")
        return 1
    
    return 0

if __name__ == "__main__":
    exit_code = asyncio.run(main())
    exit(exit_code) 