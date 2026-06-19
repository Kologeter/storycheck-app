"""Aiogram FSM states (moved verbatim from db_com.py)."""

from aiogram.filters.state import State, StatesGroup


class UserStates(StatesGroup):
    mail = State()
