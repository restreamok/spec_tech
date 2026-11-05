"""Схемы подтверждения номера телефона."""
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.services.phone import InvalidPhoneError, normalize_phone


class _PhoneMixin(BaseModel):
    phone: str = Field(..., max_length=25, description="Номер телефона (+375XXXXXXXXX)")

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        try:
            return normalize_phone(value)
        except InvalidPhoneError as exc:
            raise ValueError(str(exc)) from exc


class PhoneSendCodeRequest(_PhoneMixin):
    """Запрос кода подтверждения."""


class PhoneVerifyRequest(_PhoneMixin):
    """Проверка кода подтверждения."""
    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class PhoneSendCodeResponse(BaseModel):
    """Ответ после отправки кода."""
    message: str
    retry_after: int = Field(..., description="Через сколько секунд можно запросить новый код")
    debug_code: Optional[str] = Field(
        None,
        description="Код только для локальной разработки (console-провайдер)"
    )


class PhoneVerifyResponse(BaseModel):
    """Результат подтверждения номера."""
    verified: bool
    phone: str


class PhoneStatusResponse(BaseModel):
    """Текущий статус подтверждения телефона."""
    phone: Optional[str] = None
    verified: bool = False
