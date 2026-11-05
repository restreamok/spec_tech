"""Общая PostgreSQL-обвязка для сценарных сьютов `test_*_flow.py`.

Каждый сьют работает на своей отдельной базе PostgreSQL
(`spetsteh_db_test_<имя сьюта>`), поэтому сьюты можно запускать параллельно:
они не видят данные друг друга и не касаются рабочей базы `spetsteh_db`.

Использование в сьюте:

    from tests.pg_test_env import make_test_engine, prepare_database

    test_engine, TestSessionLocal = make_test_engine("orders_flow")

    async def init_test_db():
        await prepare_database(test_engine, seed_func)
"""
from __future__ import annotations

import asyncio
import re

import asyncpg
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.db.base import Base


def _asyncpg_dsn(url: str, database: str | None = None) -> str:
    """URL SQLAlchemy (postgresql+asyncpg://...) -> DSN для asyncpg."""
    parsed = make_url(str(url))
    if database:
        parsed = parsed.set(database=database)
    return parsed.set(drivername="postgresql").render_as_string(hide_password=False)


def _async_engine_url(url: str, database: str) -> str:
    """URL SQLAlchemy с драйвером asyncpg для движка SQLAlchemy."""
    parsed = make_url(str(url)).set(database=database)
    return parsed.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)


def _database_name(url: str) -> str:
    return make_url(str(url)).database or "spetsteh_db"


def test_database_name(suite_name: str) -> str:
    """Имя отдельной базы для сьюта: spetsteh_db -> spetsteh_db_test_orders_flow."""
    base = _database_name(settings.DATABASE_URL)
    slug = re.sub(r"[^a-z0-9_]+", "_", suite_name.lower()).strip("_")
    return f"{base}_test_{slug}"


async def ensure_database(suite_name: str) -> str:
    """Создаёт (если нужно) пустую базу PostgreSQL для сьюта и возвращает её имя."""
    db_name = test_database_name(suite_name)
    if db_name == _database_name(settings.DATABASE_URL):
        raise RuntimeError("Сьют не должен использовать рабочую базу приложения")

    admin_dsn = _asyncpg_dsn(settings.DATABASE_URL, database="postgres")
    conn = await asyncpg.connect(admin_dsn)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", db_name)
        if not exists:
            # CREATE DATABASE не поддерживает параметры, поэтому имя проверено выше.
            await conn.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await conn.close()
    return db_name


def make_test_engine(suite_name: str):
    """Готовит пустую базу для сьюта, возвращает (engine, session factory).

    База создаётся синхронно до старта event loop — это безопасно для TestClient.
    """
    db_name = asyncio.run(ensure_database(suite_name))
    engine = create_async_engine(
        _async_engine_url(settings.DATABASE_URL, db_name),
        echo=False,
        poolclass=NullPool,
    )
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    return engine, session_factory


async def prepare_database(engine, seed_func=None) -> None:
    """Пересоздаёт схему в тестовой базе и при необходимости наполняет её данными."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    if seed_func is not None:
        session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
        async with session_factory() as session:
            await seed_func(session)
