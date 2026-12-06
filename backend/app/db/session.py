from typing import AsyncGenerator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
    AsyncSession
)
from app.core.config import settings

# Асинхронный движок SQLAlchemy 2.0 (PostgreSQL + asyncpg)
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
    pool_pre_ping=True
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
    """Генератор асинхронных сессий к базе данных.

    При исключении в обработчике выполняется rollback, чтобы не оставлять
    транзакцию в оборванном состоянии (P1-6).
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
