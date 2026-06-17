import os
import random
from dotenv import load_dotenv
# ИСПРАВЛЕНО: Избегаем циклических импортов, используя отдельный файл конфигурации
from celery_config import celery_app
from conn_to_story import req_to_storyviewer
from db_com import get_story_by_schedule_from_storyviewer, select_user, write_to_db_searched_users, update_user_stories_async, select_users, set_block_status_user, handle_bot_blocked_error
from logger_config import logger
import asyncio
from aiogram import Bot, Dispatcher
from aiogram.types import Update
from celery.signals import after_setup_logger
import logging
import datetime # Added for time calculation
from constants import ADMIN_IDS, PRIMARY_ADMIN_ID # Import admin config
from db_com import get_users_with_expiring_subscription # Import for reminders

# Предполагается, что bot_handlers.py будет создан и будет содержать router
from bot_handlers import create_router
# Импортируем роутер stars для обработки платежей
from stars import router as stars_router

load_dotenv()

API_TOKEN = str(os.getenv('API_TOKEN'))
bot = Bot(token=API_TOKEN)

# Инициализация Dispatcher для задач Celery
# Если используете FSM и хранилище не MemoryStorage, его нужно указать здесь, например:
# from aiogram.fsm.storage.redis import RedisStorage
# storage = RedisStorage.from_url(os.getenv('REDIS_FSM_URL', 'redis://localhost:6379/1'))
# dp = Dispatcher(storage=storage)
dp = Dispatcher() # Для начала без FSM storage, если не используется или используется MemoryStorage
dp.include_router(create_router())
dp.include_router(stars_router) # Регистрируем роутер из bot_handlers.py

# Настройка логирования Celery - БОЛЬШЕ НЕ НУЖНА, ТАК КАК CELERY ИСПОЛЬЗУЕТ НАШ ГЛАВНЫЙ ЛОГГЕР
# @after_setup_logger.connect
# def setup_loggers(*args, **kwargs):
#     logger_obj = kwargs.get('logger')
#     if logger_obj is None and args:
#         logger_obj = args[0]
#     if logger_obj is None:
#         # Неизвестный вызов, просто return
#         return
#     logger_obj.setLevel(logging.DEBUG)
#     formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
#     console_handler = logging.StreamHandler()
#     console_handler.setLevel(logging.DEBUG)
#     console_handler.setFormatter(formatter)
#     logger_obj.addHandler(console_handler)

# ИСПРАВЛЕНО: Конфигурация Celery теперь в celery_config.py

# DEPRECATED: Task больше не используется для пользовательских запросов.
# Обработка историй теперь происходит напрямую в FastAPI endpoint /api/getstory
@celery_app.task(name='tasks.process_update')
def process_update(update_json: dict):
    """
    Processes Telegram updates in Celery worker using aiogram Dispatcher
    ИСПРАВЛЕНО: Улучшена обработка event loop для предотвращения блокировок
    """
    logger.info("Celery: received update for dispatcher processing")
    logger.debug(f"Update JSON: {update_json}")
    
    # Исправленная обработка event loop
    try:
        # Получаем существующий loop или создаем новый
        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                raise RuntimeError("Event loop is closed")
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        update = Update.model_validate(update_json, context={"bot": bot})
        
        async def main_process_update():
            try:
                await dp.feed_update(bot, update)
                logger.info("Celery: update successfully processed by dispatcher.")
            except Exception as e:
                logger.error(f"Celery: error in dispatcher processing: {e}")
                raise

        # Выполняем async операцию с таймаутом для предотвращения зависаний
        try:
            # Таймаут для обработки входящего сообщения. Длительные операции должны выполняться в отдельных задачах.
            timeout_seconds = float(os.getenv('CELERY_TASK_TIMEOUT', '60.0'))
            loop.run_until_complete(asyncio.wait_for(main_process_update(), timeout=timeout_seconds))
        except asyncio.TimeoutError:
            logger.error(f"Celery: update processing timed out after {timeout_seconds} seconds")
            raise
        except asyncio.CancelledError:
            logger.warning("Celery: update processing was cancelled")
            raise

    except Exception as e:
        logger.exception("Celery: critical error processing update with dispatcher.")
        # Помечаем задачу как failed для мониторинга
        raise e
    finally:
        # Не закрываем loop, так как он может использоваться другими задачами
        pass

@celery_app.task(name='tasks.process_user_batch', soft_time_limit=3600, time_limit=3660)
def process_user_batch(user_batch_data: list):
    """
    Обрабатывает один батч пользователей для рассылки уведомлений.
    Это дочерняя задача, вызываемая из send_notifications.
    """
    logger.info(f"Starting processing for a batch of {len(user_batch_data)} users.")
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        
        # Запускаем и ожидаем завершения асинхронной функции
        result = loop.run_until_complete(_process_user_batch_async(user_batch_data))
        return result
    except asyncio.TimeoutError:
        logger.error("Timeout in process_user_batch task")
        raise
    except Exception as e:
        logger.exception("Critical error in process_user_batch sync wrapper")
        raise

async def _process_user_batch_async(user_batch_data: list):
    """Асинхронная логика обработки одного батча."""
    from db_com import User # Локальный импорт для избежания циклических зависимостей
    # Преобразуем словари обратно в объекты User
    user_batch = [User(**data) for data in user_batch_data]

    try:
        logger.info(f"Processing batch with {len(user_batch)} users")
        
        # Добавляем небольшую задержку между батчами для снижения нагрузки на Playwright
        await asyncio.sleep(random.uniform(1, 3))
        
        # get_story_by_schedule_from_storyviewer уже содержит логику обработки
        # и отправки уведомлений.
        batch_result = await get_story_by_schedule_from_storyviewer(user_batch)
        
        logger.info(f"Batch processed. Result: {batch_result}")
        return batch_result
        
    except asyncio.TimeoutError:
        logger.error(f"Timeout processing batch, task will be marked as failed.")
        raise
    except Exception as e:
        logger.error(f"Error processing batch: {e}", exc_info=True)
        # Добавляем очистку ресурсов при ошибке
        try:
            from conn_to_story import cleanup_temp_files
            await cleanup_temp_files()
        except Exception as cleanup_error:
            logger.warning(f"Error during cleanup: {cleanup_error}")
        raise

def serialize_user(user) -> dict:
    """Преобразует объект User SQLAlchemy в словарь для сериализации."""
    return {
        "id": user.id,
        "telegram_id": user.telegram_id,
        "notify": user.notify,
        "username": user.username,
        "searched_username": user.searched_username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "language_code": user.language_code,
        "ip_address": user.ip_address,
        "country_code": user.country_code,
        "stories_id": user.stories_id,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "blocked": user.blocked,
        "subscription": user.subscription.isoformat() if user.subscription else None,
        "trial_notify_attempts": user.trial_notify_attempts,
        "last_activity": user.last_activity.isoformat() if user.last_activity else None,
    }

@celery_app.task(name='tasks.send_notifications', soft_time_limit=14400, time_limit=14460)
def send_notifications():
    """
    Главная задача для рассылки.
    Получает пользователей, делит их на батчи и запускает дочерние задачи для каждого батча.
    """
    logger.info("Celery: preparing to run send_notifications task")
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        
        result = loop.run_until_complete(_send_notifications_async_spawner())
        return result
    except Exception as e:
        logger.exception("Critical error in send_notifications spawner wrapper")
        raise

async def _send_notifications_async_spawner():
    """
    Асинхронная логика, которая разделяет пользователей и запускает дочерние задачи.
    """
    logger.info("Celery: spawning notification tasks for user batches")
    start_time = datetime.datetime.now()
    
    users = await select_users()
    users_with_notify = [u for u in users if u.notify]
    
    if not users_with_notify:
        logger.info("No users with active notifications found for periodic run")
        return {"status": "no_users"}

    BATCH_SIZE = 25
    user_batches = [users_with_notify[i:i + BATCH_SIZE] for i in range(0, len(users_with_notify), BATCH_SIZE)]
    logger.info(f"Splitting {len(users_with_notify)} users into {len(user_batches)} batches of {BATCH_SIZE}")

    for batch_num, user_batch in enumerate(user_batches, 1):
        # Сериализуем объекты User в словари для передачи в Celery
        user_batch_data = [serialize_user(user) for user in user_batch]
        process_user_batch.delay(user_batch_data)
        logger.info(f"Dispatched batch {batch_num}/{len(user_batches)} to a separate Celery task.")
        await asyncio.sleep(0.1) # Небольшая задержка, чтобы не перегружать брокер

    end_time = datetime.datetime.now()
    duration = (end_time - start_time).total_seconds()
    
    summary_message = (
        f"📣 Запуск плановой рассылки:\n\n"
        f"Разделено {len(users_with_notify)} пользователей на {len(user_batches)} задач.\n"
        f"Затраченное время на запуск: {duration:.2f} сек."
    )
    logger.info(summary_message)

    # Отправляем уведомление о ЗАПУСКЕ только первому админу из ADMIN_IDS
    if PRIMARY_ADMIN_ID:
        try:
            await asyncio.wait_for(
                bot.send_message(PRIMARY_ADMIN_ID, summary_message),
                timeout=float(os.getenv('TELEGRAM_REQUEST_TIMEOUT', '30'))
            )
            logger.info("Sent notification to primary admin")
        except Exception as e:
            logger.error(f"Failed to send notification to primary admin: {e}")

    return {"status": "spawned_tasks", "task_count": len(user_batches)}


# Удаляем старую логику, она теперь в _process_user_batch_async
async def _send_notifications_async():
    pass


@celery_app.task(name='tasks.send_subscription_reminders', soft_time_limit=900, time_limit=960)
def send_subscription_reminders():
    """
    Отправляет напоминания пользователям, у которых подписка заканчивается через 1 день.
    Sync wrapper for the async logic.
    """
    logger.info("Celery: preparing to run send_subscription_reminders task")
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
        result = loop.run_until_complete(_send_subscription_reminders_async())
        return result
    except Exception as e:
        logger.exception("Critical error in send_subscription_reminders sync wrapper")
        raise

async def _send_subscription_reminders_async():
    """
    Асинхронная логика для отправки напоминаний.
    """
    logger.info("Celery: starting subscription reminder task")
    start_time = datetime.datetime.now()
    
    try:
        users_with_expiring_subscription = await get_users_with_expiring_subscription(days_before_expiry=1)
        
        reminders_sent = 0
        failed_reminders = 0
        
        max_concurrent_sends = int(os.getenv('MAX_CONCURRENT_SENDS', '5'))
        send_delay = float(os.getenv('SEND_DELAY_SECONDS', '0.1'))
        semaphore = asyncio.Semaphore(max_concurrent_sends)

        async def send_reminder_with_semaphore(user):
            async with semaphore:
                try:
                    expiry_date = user.subscription.strftime("%d.%m.%Y в %H:%M")
                    reminder_message = (
                        f"⚠️ Напоминание о подписке\n\n"
                        f"Ваша подписка на StoryCheck заканчивается завтра: {expiry_date}\n\n"
                        f"Чтобы продолжить получать уведомления о новых историях, "
                        f"пожалуйста, продлите подписку.\n\n"
                        f"Для продления подписки используйте команду в боте или веб-приложение."
                    )
                    
                    await asyncio.wait_for(
                        bot.send_message(user.telegram_id, reminder_message),
                        timeout=float(os.getenv('TELEGRAM_REQUEST_TIMEOUT', '30'))
                    )
                    logger.info(f"Sent subscription reminder to user {user.telegram_id}")
                    await asyncio.sleep(send_delay)
                    return (user.telegram_id, "success", None)
                except Exception as e:
                    logger.error(f"Failed to send subscription reminder to user {user.telegram_id}: {e}")
                    return (user.telegram_id, "failure", e)

        tasks = [send_reminder_with_semaphore(u) for u in users_with_expiring_subscription]
        results = await asyncio.gather(*tasks)

        for tg_id, status, error in results:
            if status == 'success':
                reminders_sent += 1
            else:
                failed_reminders += 1
                is_blocked = await handle_bot_blocked_error(tg_id, error)
                if is_blocked:
                    logger.warning(f"User {tg_id} has blocked the bot. Updated status in DB.")

        end_time = datetime.datetime.now()
        duration = end_time - start_time
        duration_minutes = duration.total_seconds() / 60
        
        summary_message = (
            f"🔔 Результаты рассылки напоминаний о подписке:\n\n"
            f"Пользователей с истекающей подпиской: {len(users_with_expiring_subscription)}\n"
            f"Напоминаний отправлено: {reminders_sent}\n"
            f"Ошибок при отправке: {failed_reminders}\n"
            f"Затраченное время: {duration_minutes:.2f} минут(ы)"
        )
        
        logger.info(f"Subscription reminders completed: {reminders_sent} sent, {failed_reminders} failed, duration: {duration_minutes:.2f} minutes")
        
        async def _safe_admin_send(admin_id):
            try:
                return await asyncio.wait_for(
                    bot.send_message(admin_id, summary_message),
                    timeout=float(os.getenv('TELEGRAM_REQUEST_TIMEOUT', '30'))
                )
            except Exception as e:
                return e
        admin_tasks = [_safe_admin_send(admin_id) for admin_id in ADMIN_IDS]
        admin_results = await asyncio.gather(*admin_tasks, return_exceptions=True)

        for i, res in enumerate(admin_results):
            admin_id = ADMIN_IDS[i]
            if isinstance(res, Exception):
                logger.error(f"Failed to send subscription reminder summary to admin {admin_id}: {res}")
            else:
                logger.debug(f"Sent subscription reminder summary to admin {admin_id}")

        return {"success": True, "reminders_sent": reminders_sent, "failed_reminders": failed_reminders}
        
    except Exception as e:
        logger.exception("Critical error in send_subscription_reminders task")
        return {"success": False, "error": str(e)}
