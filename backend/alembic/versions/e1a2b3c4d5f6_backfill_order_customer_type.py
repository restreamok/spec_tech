"""backfill order customer type snapshot

Revision ID: e1a2b3c4d5f6
Revises: d9f3a1b7c2e4
Create Date: 2026-11-04 13:10:00.000000

Заполняет customer_type_snapshot у существующих заказов по типу заказчика
из профиля. Нужно для корректного выбора документов: оферта и чек —
только для физических лиц.
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e1a2b3c4d5f6"
down_revision: Union[str, Sequence[str], None] = "d9f3a1b7c2e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE orders "
        "SET customer_type_snapshot = users.customer_type "
        "FROM users "
        "WHERE orders.user_id = users.id "
        "AND orders.customer_type_snapshot IS NULL "
        "AND users.customer_type IS NOT NULL"
    )


def downgrade() -> None:
    # Обратное заполнение не требуется: данные отражают профиль заказчика.
    pass
