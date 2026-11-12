import os
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Глобальная конфигурация приложения, загружаемая из .env."""
    model_config = SettingsConfigDict(
        env_file=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Метаданные приложения
    PROJECT_NAME: str = "СпецТехАренда"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    
    # Безопасность и JWT.
    # SECRET_KEY обязателен: без него приложение не запустится (см. .env.example).
    SECRET_KEY: str = Field(..., min_length=32)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Rate limiting эндпоинтов аутентификации (P0-4)
    RATE_LIMIT_ENABLED: bool = True
    # Доверять ли заголовку X-Forwarded-For (включать только за доверенным reverse-proxy)
    RATE_LIMIT_TRUST_PROXY: bool = False

    # Подтверждение номера телефона по SMS
    SMS_PROVIDER: str = "console"          # console | smsby
    SMS_DEBUG_RETURN_CODE: bool = False    # вернуть код в ответе (только для разработки)
    SMS_CODE_TTL_SECONDS: int = 600        # срок жизни кода — 10 минут
    SMS_RESEND_COOLDOWN_SECONDS: int = 60  # пауза между отправками
    SMS_MAX_ATTEMPTS: int = 5              # попыток ввода одного кода
    SMS_MAX_PER_PHONE_PER_DAY: int = 3     # кодов на номер за 24 часа
    SMS_MAX_PER_IP_PER_HOUR: int = 10      # запросов кода с одного IP в час
    SMS_BY_API_URL: str = "https://api.sms.by/api/v1/message/send"
    SMS_BY_TOKEN: str = ""
    SMS_BY_SENDER: str = ""

    # Подтверждение email (основной канал; SMS оставлен как dormant)
    EMAIL_PROVIDER: str = "console"        # console | smtp
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_USE_TLS: bool = True              # STARTTLS для 587; для 465 используется SSL
    EMAIL_CODE_TTL_SECONDS: int = 600      # срок жизни кода — 10 минут
    EMAIL_RESEND_COOLDOWN_SECONDS: int = 60  # пауза между отправками
    EMAIL_MAX_ATTEMPTS: int = 5            # попыток ввода одного кода
    EMAIL_MAX_PER_USER_PER_DAY: int = 5    # кодов на пользователя за 24 часа
    EMAIL_MAX_PER_IP_PER_HOUR: int = 10    # запросов кода с одного IP в час

    # CORS (разрешенные источники для фронтенда)
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000"
    ]

    # Параметры подключения к PostgreSQL
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "postgres"
    DB_NAME: str = "spetsteh_db"

    # Асинхронный URL подключения к БД (SQLAlchemy asyncpg)
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/spetsteh_db"


# Синглтон настроек для использования во всем приложении
settings = Settings()
