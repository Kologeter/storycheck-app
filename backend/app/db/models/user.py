"""User ORM model (moved verbatim from db_com.py)."""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, String

from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, unique=True, nullable=False)
    notify = Column(Boolean, nullable=False, default=False)
    username = Column(String, nullable=True)
    searched_username = Column(String, nullable=True)
    first_name = Column(String, nullable=True)
    last_name = Column(String, nullable=True)
    language_code = Column(String, nullable=True)  # Новый столбец для языка пользователя
    ip_address = Column(String, nullable=True)  # IP адрес пользователя для определения страны
    country_code = Column(String, nullable=True)  # Код страны, определенный по IP
    stories_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    blocked = Column(Boolean, default=False)
    # Столбец для хранения информации о подписке (дата и время)
    subscription = Column(DateTime, nullable=True)
    # Количество пробных попыток уведомлений
    trial_notify_attempts = Column(Integer, nullable=True, default=3)
    last_activity = Column(DateTime, nullable=True)  # Последняя активность пользователя в API
