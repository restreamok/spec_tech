"""Вспомогательные функции для работы с транзакциями и блокировками БД."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession


def use_row_lock(db: AsyncSession, stmt):
    """Добавляет `FOR UPDATE` для PostgreSQL.

    На SQLite (тесты) блокировка строк не поддерживается — запрос
    выполняется без неё. На PostgreSQL строки блокируются до конца
    текущей транзакции.
    """
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt
