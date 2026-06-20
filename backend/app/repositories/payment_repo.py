"""Telegram Stars payment persistence (moved verbatim from db_com.py, Phase 1, Slice 7).

Save/get/update lifecycle over the TelegramStarsPayment table; each opens its own AsyncSession
on the shared engine, unchanged. db_com.py re-exports them.
"""

# Legacy-style ORM (Column attributes, not Mapped[]): mypy mistypes instance attribute
# assignment/return as the Column descriptor. Disable those codes here until models migrate
# to SQLAlchemy 2.0 typed Mapped[] (tracked follow-up).
# mypy: disable-error-code="assignment, return-value, operator"

from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.db.models import Payment, ProcessedPayment, TelegramStarsPayment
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


# ── TON transactions (stored as rows in the payments table, payment_method="ton") ──


async def save_ton_transaction(
    payment_id: str,
    user_id: int,
    transaction_hash: str,
    wallet_address: str = None,
    amount_ton: float = 0.0,
    amount_usd: float = 0.0,
    status: str = "pending",
    boc_data: str = None,
    timestamp: int = None,
):
    """
    Сохраняет TON транзакцию в таблицу payments используя SQLAlchemy async ORM.
    """
    try:
        async with AsyncSession(engine) as session:
            # Формируем данные для сохранения в payments
            ton_raw_data = {
                "payment_type": "ton",
                "transaction_hash": transaction_hash,
                "wallet_address": wallet_address,
                "amount_ton": amount_ton,
                "amount_usd": amount_usd,
                "boc_data": boc_data,
                "timestamp": timestamp,
                "payment_id": payment_id,
            }

            # Проверяем, существует ли уже запись с таким payment_id
            existing_result = await session.execute(
                select(Payment).where(Payment.inv_id == payment_id)
            )
            existing_payment = existing_result.scalar_one_or_none()

            if existing_payment:
                # Обновляем существующую запись
                existing_payment.status = status
                existing_payment.raw_data = ton_raw_data
                logger.info(
                    f"Обновлена TON транзакция: payment_id={payment_id}, user_id={user_id}, status={status}"
                )
                await session.commit()
                return existing_payment
            else:
                # Создаем новую запись
                payment = Payment(
                    user_id=user_id,
                    out_sum=f"{amount_ton:.9f}",  # Сумма в TON
                    inv_id=payment_id,
                    fee="0",
                    email="",
                    payment_method="ton",
                    inc_curr_label="TON",
                    signature_value=transaction_hash,
                    status=status,
                    raw_data=ton_raw_data,
                )
                session.add(payment)
                await session.flush()
                payment_id_db = payment.id
                await session.commit()

                logger.info(
                    f"Сохранена TON транзакция: payment_id={payment_id}, user_id={user_id}, status={status}"
                )
                return payment

    except Exception as e:
        logger.error(f"Ошибка при сохранении TON транзакции: {e}")
        raise


async def get_ton_transaction(transaction_hash: str, user_id: int):
    """
    Получает TON транзакцию по хешу и ID пользователя из таблицы payments.
    """
    try:
        async with AsyncSession(engine) as session:
            # Ищем транзакцию по signature_value (transaction_hash) и user_id
            stmt = (
                select(Payment)
                .where(
                    Payment.signature_value == transaction_hash,
                    Payment.user_id == user_id,
                    Payment.payment_method == "ton",
                )
                .order_by(Payment.created_at.desc())
            )

            result = await session.execute(stmt)
            payment = result.scalar_one_or_none()

            if payment:
                logger.info(f"Найдена TON транзакция: hash={transaction_hash}, user_id={user_id}")
                # Возвращаем данные в формате, совместимом с предыдущей версией
                return {
                    "id": payment.id,
                    "payment_id": payment.raw_data.get("payment_id")
                    if payment.raw_data
                    else payment.inv_id,
                    "user_id": payment.user_id,
                    "transaction_hash": payment.signature_value,
                    "wallet_address": payment.raw_data.get("wallet_address")
                    if payment.raw_data
                    else None,
                    "amount_ton": payment.raw_data.get("amount_ton") if payment.raw_data else 0.0,
                    "amount_usd": payment.raw_data.get("amount_usd") if payment.raw_data else 0.0,
                    "status": payment.status,
                    "boc_data": payment.raw_data.get("boc_data") if payment.raw_data else None,
                    "timestamp": payment.raw_data.get("timestamp") if payment.raw_data else None,
                    "created_at": payment.created_at,
                    "fee": payment.fee,
                }
            else:
                logger.warning(
                    f"TON транзакция не найдена: hash={transaction_hash}, user_id={user_id}"
                )
                return None

    except Exception as e:
        logger.error(f"Ошибка при получении TON транзакции: {e}")
        raise


async def update_ton_transaction_status(
    payment_id: str, status: str, block_id: str = None, fee: str = None
):
    """
    Обновляет статус TON транзакции в таблице payments.
    """
    try:
        async with AsyncSession(engine) as session:
            # Ищем транзакцию по inv_id (payment_id)
            stmt = select(Payment).where(
                Payment.inv_id == payment_id, Payment.payment_method == "ton"
            )

            result = await session.execute(stmt)
            payment = result.scalar_one_or_none()

            if payment:
                # Обновляем статус и дополнительные данные
                payment.status = status
                if fee:
                    payment.fee = fee

                # Обновляем raw_data с новыми данными
                raw_data: dict = payment.raw_data or {}
                if block_id:
                    raw_data["block_id"] = block_id
                if fee:
                    raw_data["fee"] = fee
                payment.raw_data = raw_data

                await session.commit()

                logger.info(
                    f"Обновлен статус TON транзакции: payment_id={payment_id}, status={status}"
                )
                return payment
            else:
                logger.warning(f"TON транзакция не найдена для обновления: payment_id={payment_id}")
                return None

    except Exception as e:
        logger.error(f"Ошибка при обновлении статуса TON транзакции: {e}")
        raise


async def get_ton_transactions_by_user(user_id: int, limit: int = 10):
    """
    Получает TON транзакции пользователя из таблицы payments.
    """
    try:
        async with AsyncSession(engine) as session:
            stmt = (
                select(Payment)
                .where(Payment.user_id == user_id, Payment.payment_method == "ton")
                .order_by(Payment.created_at.desc())
                .limit(limit)
            )

            result = await session.execute(stmt)
            payments = result.scalars().all()

            # Конвертируем в формат, совместимый с предыдущей версией
            ton_transactions = []
            for payment in payments:
                ton_transactions.append(
                    {
                        "id": payment.id,
                        "payment_id": payment.raw_data.get("payment_id")
                        if payment.raw_data
                        else payment.inv_id,
                        "user_id": payment.user_id,
                        "transaction_hash": payment.signature_value,
                        "wallet_address": payment.raw_data.get("wallet_address")
                        if payment.raw_data
                        else None,
                        "amount_ton": payment.raw_data.get("amount_ton")
                        if payment.raw_data
                        else 0.0,
                        "amount_usd": payment.raw_data.get("amount_usd")
                        if payment.raw_data
                        else 0.0,
                        "status": payment.status,
                        "boc_data": payment.raw_data.get("boc_data") if payment.raw_data else None,
                        "timestamp": payment.raw_data.get("timestamp")
                        if payment.raw_data
                        else None,
                        "created_at": payment.created_at,
                        "fee": payment.fee,
                    }
                )

            return ton_transactions

    except Exception as e:
        logger.error(f"Ошибка при получении TON транзакций пользователя {user_id}: {e}")
        return []


# ── Telegram Stars payment queries (TelegramStarsPayment table) ──


async def get_telegram_stars_payments_by_user(user_id: int, limit: int = 10) -> list:
    """
    Получает список платежей Telegram Stars для пользователя.
    Возвращает список словарей с данными платежей, отсортированный по дате создания (новые первыми).
    """
    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(TelegramStarsPayment)
                .where(TelegramStarsPayment.user_id == user_id)
                .order_by(TelegramStarsPayment.created_at.desc())
                .limit(limit)
            )
            payments = result.scalars().all()

            payment_list = []
            for payment in payments:
                payment_list.append(
                    {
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
                )

            logger.debug(
                f"Найдено {len(payment_list)} Telegram Stars платежей для пользователя {user_id}"
            )
            return payment_list

        except Exception as e:
            logger.error(
                f"Ошибка получения Telegram Stars платежей для пользователя {user_id}: {e}"
            )
            return []


async def get_telegram_stars_payment_statistics(days: int = 30) -> dict:
    """
    Получает статистику по платежам Telegram Stars за указанное количество дней.
    Возвращает словарь со статистикой.
    """
    async with AsyncSession(engine) as session:
        try:
            start_date = datetime.utcnow() - timedelta(days=days)

            # Общее количество платежей
            total_result = await session.execute(
                select(func.count(TelegramStarsPayment.id)).where(
                    TelegramStarsPayment.created_at >= start_date
                )
            )
            total_payments = total_result.scalar()

            # Успешные платежи
            success_result = await session.execute(
                select(func.count(TelegramStarsPayment.id)).where(
                    TelegramStarsPayment.created_at >= start_date,
                    TelegramStarsPayment.status == "success",
                )
            )
            successful_payments = success_result.scalar()

            # Общая сумма в Stars
            stars_result = await session.execute(
                select(func.sum(TelegramStarsPayment.stars_amount)).where(
                    TelegramStarsPayment.created_at >= start_date,
                    TelegramStarsPayment.status == "success",
                )
            )
            total_stars = stars_result.scalar() or 0

            # Общая сумма в оригинальной валюте
            amount_result = await session.execute(
                select(func.sum(TelegramStarsPayment.original_price)).where(
                    TelegramStarsPayment.created_at >= start_date,
                    TelegramStarsPayment.status == "success",
                )
            )
            total_amount = amount_result.scalar() or 0.0

            # Уникальные пользователи
            users_result = await session.execute(
                select(func.count(func.distinct(TelegramStarsPayment.user_id))).where(
                    TelegramStarsPayment.created_at >= start_date,
                    TelegramStarsPayment.status == "success",
                )
            )
            unique_users = users_result.scalar()

            return {
                "period_days": days,
                "total_payments": total_payments,
                "successful_payments": successful_payments,
                "failed_payments": total_payments - successful_payments,
                "success_rate": (successful_payments / total_payments * 100)
                if total_payments > 0
                else 0,
                "total_stars": total_stars,
                "total_amount": total_amount,
                "unique_users": unique_users,
                "average_amount_per_payment": (total_amount / successful_payments)
                if successful_payments > 0
                else 0,
            }

        except Exception as e:
            logger.error(f"Ошибка получения статистики Telegram Stars платежей: {e}")
            return {
                "period_days": days,
                "total_payments": 0,
                "successful_payments": 0,
                "failed_payments": 0,
                "success_rate": 0,
                "total_stars": 0,
                "total_amount": 0.0,
                "unique_users": 0,
                "average_amount_per_payment": 0.0,
            }


async def delete_telegram_stars_payment(payment_id: str) -> bool:
    """
    Удаляет платеж Telegram Stars по payment_id.
    Используйте с осторожностью! Обычно платежи не удаляются, а только меняется их статус.
    Возвращает True при успехе, False при ошибке.
    """
    logger.warning(f"Попытка удаления Telegram Stars платежа {payment_id}")

    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(TelegramStarsPayment).where(TelegramStarsPayment.payment_id == payment_id)
            )
            payment = result.scalars().first()

            if payment:
                await session.delete(payment)
                await session.commit()
                logger.warning(f"Telegram Stars платеж {payment_id} удален")
                return True
            else:
                logger.warning(f"Telegram Stars платеж с ID {payment_id} не найден для удаления")
                return False

        except Exception as e:
            logger.error(f"Ошибка удаления Telegram Stars платежа {payment_id}: {e}")
            await session.rollback()
            return False


# ── Generic Payment persistence + webhook idempotency (moved from db_com.py, Phase 1 split) ──


async def save_payment(
    user_id: int,
    out_sum: str,
    inv_id: str,
    fee: str,
    email: str,
    payment_method: str,
    inc_curr_label: str,
    signature_value: str,
    status: str,
    raw_data: dict,
):
    logger.info(f"Сохранение информации об оплате для InvId={inv_id}")
    async with AsyncSession(engine) as session:
        payment = Payment(
            user_id=user_id,
            out_sum=out_sum,
            inv_id=inv_id,
            fee=fee,
            email=email,
            payment_method=payment_method,
            inc_curr_label=inc_curr_label,
            signature_value=signature_value,
            status=status,
            raw_data=raw_data,
        )
        session.add(payment)
        await session.flush()  # Flush to get the ID before commit
        payment_id = payment.id  # Get the ID while still in session context
        await session.commit()
        return payment_id


async def is_payment_processed(inv_id: str) -> bool:
    """True, если по этому inv_id уже есть успешный платёж (идемпотентность вебхуков)."""
    if not inv_id:
        return False
    async with AsyncSession(engine) as session:
        try:
            result = await session.execute(
                select(Payment).where(Payment.inv_id == str(inv_id), Payment.status == "success")
            )
            return result.scalars().first() is not None
        except Exception as e:
            logger.error(f"Ошибка проверки идемпотентности платежа {inv_id}: {e}")
            return False


async def claim_payment(inv_id: str) -> bool:
    """Атомарно «застолбить» inv_id для обработки (идемпотентность вебхуков, anti-TOCTOU).

    Возвращает True, если ЭТОТ вызов выиграл claim (первым вставил строку), и False, если inv_id
    уже застолблён (конкурентный/повторный вебхук). PRIMARY KEY на processed_payments.inv_id +
    `INSERT ... ON CONFLICT DO NOTHING` делают это безгоночным — закрывают check-then-act окно
    is_payment_processed, из-за которого два одновременных одинаковых вебхука могли зачислить дважды.
    """
    if not inv_id:
        return False
    async with AsyncSession(engine) as session:
        stmt = (
            pg_insert(ProcessedPayment)
            .values(inv_id=str(inv_id))
            .on_conflict_do_nothing(index_elements=["inv_id"])
        )
        result = await session.execute(stmt)
        await session.commit()
        return result.rowcount == 1


async def release_payment_claim(inv_id: str) -> None:
    """Снять claim, чтобы повторная доставка могла попробовать снова.

    Вызывается, если активация упала ПОСЛЕ успешного claim — иначе платёж остался бы помеченным
    обработанным, но без выданной подписки.
    """
    if not inv_id:
        return
    async with AsyncSession(engine) as session:
        await session.execute(
            delete(ProcessedPayment).where(ProcessedPayment.inv_id == str(inv_id))
        )
        await session.commit()


async def get_pending_ton_transactions(limit: int = 100):
    """Получает все ожидающие подтверждения TON транзакции из таблицы payments."""
    try:
        async with AsyncSession(engine) as session:
            stmt = (
                select(Payment)
                .where(Payment.payment_method == "ton", Payment.status == "pending")
                .order_by(Payment.created_at.asc())
                .limit(limit)
            )

            result = await session.execute(stmt)
            payments = result.scalars().all()

            pending_transactions = []
            for payment in payments:
                pending_transactions.append(
                    {
                        "id": payment.id,
                        "payment_id": payment.raw_data.get("payment_id")
                        if payment.raw_data
                        else payment.inv_id,
                        "user_id": payment.user_id,
                        "transaction_hash": payment.signature_value,
                        "wallet_address": payment.raw_data.get("wallet_address")
                        if payment.raw_data
                        else None,
                        "amount_ton": payment.raw_data.get("amount_ton")
                        if payment.raw_data
                        else 0.0,
                        "amount_usd": payment.raw_data.get("amount_usd")
                        if payment.raw_data
                        else 0.0,
                        "status": payment.status,
                        "boc_data": payment.raw_data.get("boc_data") if payment.raw_data else None,
                        "timestamp": payment.raw_data.get("timestamp")
                        if payment.raw_data
                        else None,
                        "created_at": payment.created_at,
                        "fee": payment.fee,
                    }
                )

            return pending_transactions

    except Exception as e:
        logger.error(f"Ошибка при получении ожидающих TON транзакций: {e}")
        return []


async def get_pending_telegram_stars_payments(limit: int = 100):
    """Получает все ожидающие подтверждения Telegram Stars платежи из таблицы payments."""
    try:
        async with AsyncSession(engine) as session:
            stmt = (
                select(Payment)
                .where(Payment.payment_method == "telegram_stars", Payment.status == "pending")
                .order_by(Payment.created_at.asc())
                .limit(limit)
            )

            result = await session.execute(stmt)
            payments = result.scalars().all()

            pending_payments = []
            for payment in payments:
                pending_payments.append(
                    {
                        "id": payment.id,
                        "payment_id": payment.inv_id,
                        "user_id": payment.user_id,
                        "stars_amount": payment.raw_data.get("stars_amount")
                        if payment.raw_data
                        else 0,
                        "original_price": payment.raw_data.get("original_price")
                        if payment.raw_data
                        else 0.0,
                        "original_currency": payment.raw_data.get("original_currency")
                        if payment.raw_data
                        else "USD",
                        "status": payment.status,
                        "telegram_charge_id": payment.raw_data.get("telegram_charge_id")
                        if payment.raw_data
                        else None,
                        "invoice_payload": payment.raw_data.get("invoice_payload")
                        if payment.raw_data
                        else None,
                        "created_at": payment.created_at,
                    }
                )

            return pending_payments

    except Exception as e:
        logger.error(f"Ошибка при получении ожидающих Telegram Stars платежей: {e}")
        return []
