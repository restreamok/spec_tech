"""add equipment units and order item quantity

Revision ID: a7c9d1e2f3b4
Revises: f2a4c6e8b0d1
Create Date: 2026-11-21 10:00:00.000000

У одной карточки техники может быть несколько одинаковых единиц в парке.
Заказ хранит, сколько единиц этой модели требуется, а проверка доступности
сравнивает сумму занятых единиц с units_count.

Существующие записи получают значение 1 — поведение не меняется.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "a7c9d1e2f3b4"
down_revision: Union[str, Sequence[str], None] = "f2a4c6e8b0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "equipment",
        sa.Column(
            "units_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
            comment="Количество единиц техники этой модели в парке",
        ),
    )
    op.add_column(
        "order_items",
        sa.Column(
            "quantity",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
            comment="Сколько единиц этой модели требуется в заказе",
        ),
    )


def downgrade() -> None:
    op.drop_column("order_items", "quantity")
    op.drop_column("equipment", "units_count")
