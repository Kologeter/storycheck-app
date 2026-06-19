"""Payment activation helpers (moved from main.py, Phase 1).

Shared by the Telegram Stars webhook and the unified payment-webhook dispatcher.
"""

from datetime import datetime, timedelta

from app.bot.instance import get_bot
from app.core.config import settings
from app.core.logging import logger
from app.repositories.subscription_repo import update_user_subscription
from app.services.notification_service import manager
from db_com import check_user_subscription, handle_bot_blocked_error, select_user


async def activate_subscription_for_stars_payment(user_id: int, amount_usd: float):
    """
    Активирует подписку для пользователя после подтвержденного Telegram Stars платежа.
    """
    probation_days = settings().probation_period_days
    try:
        user = await select_user(user_id)
        if not user:
            logger.error(
                f"Пользователь {user_id} не найден при активации подписки (Telegram Stars)"
            )
            return

        # Проверяем, есть ли уже активная подписка
        if await check_user_subscription(user_id):
            logger.info(f"У пользователя {user_id} уже есть активная подписка")
            return

        # Активируем подписку
        subscription_end_date = datetime.utcnow() + timedelta(days=probation_days)
        await update_user_subscription(user_id, subscription_end_date)

        # Отправляем уведомление пользователю
        language_code = user.language_code or "en"
        messages = {
            "ru": f"⭐ Поздравляем! Ваша подписка активирована на {probation_days} дней до {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Спасибо за использование Telegram Stars!",
            "en": f"⭐ Congratulations! Your subscription has been activated for {probation_days} days until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Thank you for using Telegram Stars!",
            "es": f"⭐ ¡Felicitaciones! Tu suscripción ha sido activada por {probation_days} días hasta el {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. ¡Gracias por usar Telegram Stars!",
            "it": f"⭐ Congratulazioni! Il tuo abbonamento è stato attivato per {probation_days} giorni fino al {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC. Grazie per aver usato Telegram Stars!",
            "uz": f"⭐ Табриклаймиз! Сизнинг обунангиз {probation_days} кунга {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC гача фаоллаштирилди. Telegram Stars ишлатганингиз учун рахмат!",
        }

        message = messages.get(language_code, messages["en"])

        try:
            await get_bot().send_message(chat_id=user_id, text=message)
            logger.info(
                f"Отправлено уведомление о подписке пользователю {user_id} (Telegram Stars)"
            )
        except Exception as e:
            logger.error(f"Не удалось отправить уведомление пользователю {user_id}: {e}")
            await handle_bot_blocked_error(user_id, e)

        # Отправляем WebSocket уведомление
        success_message = f"Telegram Stars payment successful! Your subscription is activated until {subscription_end_date.strftime('%Y-%m-%d %H:%M')} UTC."

        await manager.send_payment_success(user_id, success_message)
        await manager.broadcast_payment_success(success_message)

        logger.info(
            f"Подписка активирована для пользователя {user_id} до {subscription_end_date} (Telegram Stars)"
        )

    except Exception as e:
        logger.error(
            f"Ошибка при активации подписки для пользователя {user_id} (Telegram Stars): {e}"
        )
        raise
