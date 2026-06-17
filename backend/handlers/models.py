from pydantic import BaseModel
from typing import Optional


class GetUser(BaseModel):

    user_id: int
    searched_username: str | None = None

class DetailUser(BaseModel):
    user_id: int
    highlight_id: str | None = None
    username: str | None = None

class InitData(BaseModel):

    user_id: int
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    language_code: Optional[str] = None

class NotifyData(BaseModel):

    user_id: int

