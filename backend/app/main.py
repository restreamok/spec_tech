from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from app.core.config import settings
from app.api.v1.router import api_router
from app.api.v1.endpoints.health import router as health_router

app = FastAPI(
    title=f"{settings.PROJECT_NAME} — Backend API",
    description=(
        "Автоматизированная веб-система аренды строительной и специальной техники «СпецТехАренда». "
        "Серверная часть построена на асинхронном стеке FastAPI, SQLAlchemy 2.0 (asyncpg) и PostgreSQL."
    ),
    version=settings.VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)

# Настройка CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_headers=["*"],
    allow_methods=["*"]
)

# Подключение служебного эндпоинта проверки здоровья системы (/api/health)
app.include_router(health_router, prefix="/api", tags=["Диагностика и мониторинг"])

# Подключение API версии 1 (/api/v1/...) для будущих модулей
app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/", tags=["Системные"])
async def root():
    """Корневой эндпоинт со статусом системы и ссылками."""
    return {
        "project": settings.PROJECT_NAME,
        "status": "online",
        "version": settings.VERSION,
        "docs": "/docs",
        "health_check": "/api/health"
    }


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
