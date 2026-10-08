from pydantic import BaseModel, Field


class HealthCheckResponse(BaseModel):
    """Схема ответа эндпоинта диагностики (health-check)."""
    status: str = Field(default="ok", description="Общий статус работоспособности системы", examples=["ok"])
    database: str = Field(default="connected", description="Статус подключения к PostgreSQL", examples=["connected"])
    version: str = Field(..., description="Текущая версия сервиса", examples=["1.0.0"])
    project: str = Field(..., description="Название проекта", examples=["СпецТехАренда"])
