from typing import Any, Optional
from pydantic import BaseModel, Field


class Token(BaseModel):
    """Схема ответа при успешной авторизации с парой JWT-токенов."""
    access_token: str = Field(..., description="JWT Access Token (срок действия 60 минут)")
    refresh_token: str = Field(..., description="JWT Refresh Token (срок действия 7 дней)")
    token_type: str = Field(default="bearer", description="Тип авторизационного токена")
    expires_in: int = Field(default=3600, description="Время жизни access токена в секундах")
    user: Optional[Any] = Field(default=None, description="Данные авторизованного пользователя")


class TokenPayload(BaseModel):
    """Схема полезной нагрузки (payload), закодированной внутри JWT."""
    sub: Optional[str] = None
    exp: Optional[int] = None
    type: Optional[str] = None


class RefreshTokenRequest(BaseModel):
    """Схема запроса обновления access-токена."""
    refresh_token: str = Field(..., description="Действующий Refresh Token")
