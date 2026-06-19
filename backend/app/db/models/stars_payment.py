"""Telegram Stars payment ORM model (moved verbatim from db_com.py)."""

from datetime import datetime

from sqlalchemy import BigInteger, Column, DateTime, Float, Integer, String

from app.db.base import Base


class TelegramStarsPayment(Base):
    __tablename__ = "telegram_stars_payments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    payment_id = Column(String, nullable=False, unique=True)  # Уникальный ID платежа
    user_id = Column(BigInteger, nullable=False)  # Telegram ID пользователя
    stars_amount = Column(Integer, nullable=False)  # Количество Stars
    original_price = Column(Float, nullable=False)  # Оригинальная цена в другой валюте
    original_currency = Column(String, nullable=False)  # Оригинальная валюта (USD, RUB и т.д.)
    status = Column(String, nullable=False, default="pending")  # pending, success, failed
    invoice_payload = Column(String, nullable=True)  # Payload инвойса
    telegram_charge_id = Column(String, nullable=True)  # ID транзакции от Telegram
    provider_charge_id = Column(String, nullable=True)  # ID от провайдера платежей
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
