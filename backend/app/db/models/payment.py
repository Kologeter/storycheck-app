"""Payment and Subscription ORM models (moved verbatim from db_com.py)."""

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, Column, DateTime, Integer, String

from app.db.base import Base


class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, nullable=False)
    out_sum = Column(String, nullable=False)
    inv_id = Column(String, nullable=False)
    fee = Column(String, nullable=True)
    email = Column(String, nullable=True)
    payment_method = Column(String, nullable=True)
    inc_curr_label = Column(String, nullable=True)
    signature_value = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    status = Column(String, nullable=True)  # success, failed, etc
    raw_data = Column(JSON, nullable=True)  # для хранения всех пришедших данных


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    country_code = Column(String, nullable=False, unique=True)
    language_code = Column(String, nullable=True)
    price = Column(String, nullable=False)
    currency = Column(String, nullable=False)
    description = Column(String, nullable=False)
    stars_amount = Column(Integer, nullable=True)  # Цена в Telegram Stars
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
