"""User-facing request schemas (moved verbatim from handlers/models.py)."""

from pydantic import BaseModel


class GetUser(BaseModel):
    user_id: int
    searched_username: str | None = None


class DetailUser(BaseModel):
    user_id: int
    highlight_id: str | None = None
    username: str | None = None


class InitData(BaseModel):
    user_id: int
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    language_code: str | None = None


class NotifyData(BaseModel):
    user_id: int
