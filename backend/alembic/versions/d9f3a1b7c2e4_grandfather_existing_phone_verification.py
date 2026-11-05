"""grandfather existing phone verification

Revision ID: d9f3a1b7c2e4
Revises: b7d1e2f3a4c5
Create Date: 2026-11-04 12:30:00.000000

Данные, а не схема: аккаунты, созданные до появления подтверждения телефона,
считаем подтверждёнными, чтобы не блокировать им оформление заказов.
Новые регистрации проходят подтверждение через SMS.
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd9f3a1b7c2e4'
down_revision: Union[str, Sequence[str], None] = 'b7d1e2f3a4c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Помечает существующие аккаунты с телефоном как подтверждённые."""
    op.execute(
        "UPDATE users "
        "SET phone_verified_at = created_at "
        "WHERE phone IS NOT NULL AND phone_verified_at IS NULL"
    )


def downgrade() -> None:
    """Откат не выполняется: нельзя отличить старые аккаунты от новых."""
    pass
