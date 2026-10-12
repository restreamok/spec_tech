"""add company details and manager role

Revision ID: c5123d456789
Revises: bdfe06166475
Create Date: 2026-10-12 15:25:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c5123d456789'
down_revision: Union[str, Sequence[str], None] = 'bdfe06166475'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema: добавление полей компании, времени обновления и роли менеджера."""
    op.add_column(
        'users',
        sa.Column('company_name', sa.String(length=255), nullable=True, comment='Наименование организации (для юридических лиц)')
    )
    op.add_column(
        'users',
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True, comment='Дата и время последнего обновления')
    )
    op.alter_column(
        'users',
        'phone',
        type_=sa.String(length=25),
        existing_type=sa.String(length=20),
        existing_nullable=True
    )
    
    # Добавление значений ролей в enum СУБД PostgreSQL
    for val in ['MANAGER', 'manager', 'CLIENT', 'client', 'customer', 'admin']:
        try:
            op.execute(f"ALTER TYPE user_role ADD VALUE IF NOT EXISTS '{val}'")
        except Exception:
            pass

    for val in ['individual', 'legal_entity']:
        try:
            op.execute(f"ALTER TYPE customer_type ADD VALUE IF NOT EXISTS '{val}'")
        except Exception:
            pass


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'updated_at')
    op.drop_column('users', 'company_name')
    op.alter_column(
        'users',
        'phone',
        type_=sa.String(length=20),
        existing_type=sa.String(length=25),
        existing_nullable=True
    )
