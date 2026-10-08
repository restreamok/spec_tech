from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from app.core.config import settings
from app.db.session import get_db
from app.schemas.health import HealthCheckResponse

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Проверка работоспособности системы (Health Check)",
    description=(
        "Диагностический эндпоинт: проверяет доступность веб-сервера "
        "и выполняет реальный асинхронный ping (SELECT 1) к базе данных PostgreSQL в Docker."
    )
)
async def health_check(db: AsyncSession = Depends(get_db)):
    """Проверка доступности API и соединения с PostgreSQL."""
    db_status = "connected"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "disconnected"

    return HealthCheckResponse(
        status="ok" if db_status == "connected" else "degraded",
        database=db_status,
        version=settings.VERSION,
        project=settings.PROJECT_NAME
    )
