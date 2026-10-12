from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
    AsyncSession
)
from app.core.config import settings

# Асинхронный движок SQLAlchemy 2.0
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True
)

# Фабрика сессий
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False
)


# Dependency для получения сессии в эндпоинтах FastAPI
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Генератор асинхронных сессий к базе данных."""
    async with AsyncSessionLocal() as session:
        yield session
