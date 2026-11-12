"""add email verification

Revision ID: f2a4c6e8b0d1
Revises: e1a2b3c4d5f6
Create Date: 2026-11-12 12:00:00.000000

Переводим подтверждение аккаунта с платных SMS на бесплатные письма:
- users.email_verified_at — отметка подтверждения email;
- email_verification_codes — одноразовые коды (хранится только хеш).

Существующие аккаунты считаем подтверждёнными, чтобы миграция не заблокировала
им оформление заказов. Телефонная подсистема остаётся в схеме как dormant.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'f2a4c6e8b0d1'
down_revision: Union[str, Sequence[str], None] = 'e1a2b3c4d5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Добавляет email-верификацию и подтверждает существующие аккаунты."""
    op.add_column(
        'users',
        sa.Column(
            'email_verified_at',
            sa.DateTime(timezone=True),
            nullable=True,
            comment='Дата и время подтверждения email кодом из письма',
        ),
    )

    op.create_table(
        'email_verification_codes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            'user_id',
            sa.Integer(),
            nullable=False,
            comment='ID пользователя, чей email подтверждается',
        ),
        sa.Column(
            'code_hash',
            sa.String(length=255),
            nullable=False,
            comment='Хеш одноразового кода подтверждения',
        ),
        sa.Column(
            'expires_at',
            sa.DateTime(timezone=True),
            nullable=False,
            comment='Срок действия кода',
        ),
        sa.Column(
            'attempts',
            sa.Integer(),
            nullable=False,
            server_default=sa.text('0'),
            comment='Количество неудачных попыток ввода кода',
        ),
        sa.Column(
            'max_attempts',
            sa.Integer(),
            nullable=False,
            server_default=sa.text('5'),
            comment='Допустимое количество попыток ввода',
        ),
        sa.Column(
            'ip_address',
            sa.String(length=45),
            nullable=True,
            comment='IP-адрес запроса кода (IPv4 или IPv6)',
        ),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
            comment='Дата и время отправки кода',
        ),
        sa.Column(
            'consumed_at',
            sa.DateTime(timezone=True),
            nullable=True,
            comment='Дата и время успешного использования кода',
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_email_verification_codes_user_id',
        'email_verification_codes',
        ['user_id'],
        unique=False,
    )
    op.create_index(
        'ix_email_verification_user_created',
        'email_verification_codes',
        ['user_id', 'created_at'],
        unique=False,
    )

    # Грандфазер: аккаунты, созданные до перехода на email-подтверждение,
    # не должны потерять возможность оформлять заказы.
    op.execute(
        "UPDATE users "
        "SET email_verified_at = created_at "
        "WHERE email_verified_at IS NULL"
    )


def downgrade() -> None:
    """Удаляет таблицу кодов и колонку подтверждения email."""
    op.drop_index('ix_email_verification_user_created', table_name='email_verification_codes')
    op.drop_index('ix_email_verification_codes_user_id', table_name='email_verification_codes')
    op.drop_table('email_verification_codes')
    op.drop_column('users', 'email_verified_at')
