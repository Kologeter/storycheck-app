"""Telegram Stars payment persistence (moved verbatim from db_com.py, Phase 1, Slice 7).

Save/get/update lifecycle over the TelegramStarsPayment table; each opens its own AsyncSession
on the shared engine, unchanged. db_com.py re-exports them.
"""

# Legacy-style ORM (Column attributes, not Mapped[]): mypy mistypes instance attribute
# assignment/return as the Column descriptor. Disable those codes here until models migrate
# to SQLAlchemy 2.0 typed Mapped[] (tracked follow-up).
# mypy: disable-error-code="assignment, return-value"

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.db.models import TelegramStarsPayment
from app.db.session import engine


async def save_telegram_stars_payment(
    payment_id: str,
    user_id: int,
    stars_amount: int,
    original_price: float,
    original_currency: str,
    status: str = "pending",
    invoice_payload: str = None,
) -> int:
    """
    Сохраняет информацию о платеже Telegram Stars в базу данных.
    Возвращает ID созданной записи.
    """
    logger.info(
        f"Сохранение Telegram Stars платежа: payment_id={payment_id}, user_id={user_id}, stars={stars_amount}"
    )

    async with AsyncSession(engine) as session:
        try:
            payment = TelegramStarsPayment(
                payment_id=payment_id,
                user_id=user_id,
                stars_amount=stars_amount,
                original_price=original_price,
                original_currency=original_currency,
                status=status,
                invoice_payload=invoice_payload,
            )
            session.add(payment)
            await session.flush()  # Получаем ID до коммита
            payment_db_id = payment.id
            await session.commit()

            logger.info(f"Telegram Stars платеж сохранен с ID={payment_db_id}")
            return payment_db_id

        except Exception as e:
            logger.error(f"Ошибка сохранения Telegram Stars платежа: {e}")
            await session.rollback()
            raise


async def get_telegram_stars_payment(payment_id: str) -> dict | None:
    """
    Получает информацию о платеже Telegram Stars по payment_id.
    Возвращает словарь с данными платежа или None, если не найден.
    """
    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(TelegramStarsPayment).where(TelegramStarsPayment.payment_id == payment_id)
            )
            payment = result.scalars().first()

            if payment:
                return {
                    "id": payment.id,
                    "payment_id": payment.payment_id,
                    "user_id": payment.user_id,
                    "stars_amount": payment.stars_amount,
                    "original_price": payment.original_price,
                    "original_currency": payment.original_currency,
                    "status": payment.status,
                    "invoice_payload": payment.invoice_payload,
                    "telegram_charge_id": payment.telegram_charge_id,
                    "provider_charge_id": payment.provider_charge_id,
                    "created_at": payment.created_at,
                    "updated_at": payment.updated_at,
                }
            else:
                logger.warning(f"Telegram Stars платеж с ID {payment_id} не найден")
                return None

        except Exception as e:
            logger.error(f"Ошибка получения Telegram Stars платежа {payment_id}: {e}")
            return None


async def update_telegram_stars_payment_status(
    payment_id: str, status: str, telegram_charge_id: str = None, provider_charge_id: str = None
) -> bool:
    """
    Обновляет статус платежа Telegram Stars и добавляет ID транзакций.
    Возвращает True при успехе, False при ошибке.
    """
    logger.info(f"Обновление статуса Telegram Stars платежа {payment_id} на {status}")

    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(TelegramStarsPayment).where(TelegramStarsPayment.payment_id == payment_id)
            )
            payment = result.scalars().first()

            if payment:
                payment.status = status
                payment.updated_at = datetime.utcnow()

                if telegram_charge_id:
                    payment.telegram_charge_id = telegram_charge_id
                if provider_charge_id:
                    payment.provider_charge_id = provider_charge_id

                await session.commit()
                logger.info(f"Статус Telegram Stars платежа {payment_id} обновлен на {status}")
                return True
            else:
                logger.warning(
                    f"Telegram Stars платеж с ID {payment_id} не найден для обновления статуса"
                )
                return False

        except Exception as e:
            logger.error(f"Ошибка обновления статуса Telegram Stars платежа {payment_id}: {e}")
            await session.rollback()
            return False
