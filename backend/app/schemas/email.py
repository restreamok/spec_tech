"""Схемы подтверждения электронной почты."""
from typing import Optional

from pydantic import BaseModel, Field


class EmailVerifyRequest(BaseModel):
    """Проверка кода подтверждения email."""
    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class EmailSendCodeResponse(BaseModel):
    """Ответ после отправки кода."""
    message: str
    retry_after: int = Field(..., description="Через сколько секунд можно запросить новый код")
    debug_code: Optional[str] = Field(
        None,
        description="Код только для локальной разработки (console-провайдер)"
    )


class EmailVerifyResponse(BaseModel):
    """Результат подтверждения email."""
    verified: bool
    email: str


class EmailStatusResponse(BaseModel):
    """Текущий статус подтверждения email."""
    email: str
    verified: bool = False
