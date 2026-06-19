"""User-facing request schemas (moved from handlers/models.py + inline main.py models)."""

from pydantic import BaseModel, field_validator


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


# Модель для запроса цены по языку (устаревшая). Moved from main.py; modernized to pydantic V2
# (@field_validator / model_config) — behaviour unchanged.
class LanguageRequest(BaseModel):
    language_code: str

    model_config = {"json_schema_extra": {"example": {"language_code": "ru"}}}

    @field_validator("language_code")
    @classmethod
    def validate_language_code(cls, v):
        if not v or not v.strip():
            raise ValueError("language_code cannot be empty")
        # Допустимые языки
        allowed_languages = ["ru", "en", "es", "de", "fr", "it", "pt-br", "tr", "uz", "ar", "uk"]
        if v.lower().strip() not in allowed_languages:
            # Не выбрасываем ошибку — будет использован английский по умолчанию
            pass
        return v.lower().strip()


# Модель для запроса цены по IP/пользователю
class UserPriceRequest(BaseModel):
    user_id: int

    model_config = {"json_schema_extra": {"example": {"user_id": 123456789}}}
