"""add hourly rental and phone verification

Revision ID: b7d1e2f3a4c5
Revises: c578a693ba7a
Create Date: 2026-11-04 12:00:00.000000

Разделяет два разных тарифа техники:
- price_per_hour становится тарифом почасовой аренды;
- прежнее значение (час переработки) переносится в overtime_hour_rate.

Добавляет режим аренды позиции заказа, почасовые поля и подтверждение
номера телефона (таблица phone_verification_codes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'b7d1e2f3a4c5'
down_revision: Union[str, Sequence[str], None] = 'c578a693ba7a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # --- Тарифы техники -------------------------------------------------
    op.add_column(
        'equipment',
        sa.Column(
            'overtime_hour_rate',
            sa.Numeric(precision=10, scale=2),
            nullable=True,
            comment='Стоимость часа переработки сверх смены (8 часов), BYN',
        ),
    )
    op.execute(
        "UPDATE equipment SET overtime_hour_rate = price_per_hour"
    )
    op.execute(
        "UPDATE equipment "
        "SET price_per_hour = ROUND((price_per_shift / 8.0 * 1.25)::numeric, 2)"
    )
    op.alter_column(
        'equipment',
        'price_per_hour',
        existing_type=sa.NUMERIC(precision=10, scale=2),
        comment='Стоимость почасовой аренды за 1 час работы, BYN',
        existing_nullable=False,
    )

    # --- Режим аренды и почасовые поля позиции --------------------------
    rental_mode_enum = postgresql.ENUM(
        'SHIFT',
        'HOURLY',
        name='rental_mode',
        create_type=False,
    )
    rental_mode_enum.create(op.get_bind(), checkfirst=True)

    op.add_column(
        'order_items',
        sa.Column(
            'rental_mode',
            rental_mode_enum,
            nullable=False,
            server_default=sa.text("'SHIFT'"),
            comment='Режим аренды позиции: смена или почасовая',
        ),
    )
    op.add_column(
        'order_items',
        sa.Column(
            'start_time',
            sa.Time(),
            nullable=True,
            comment='Время начала работы на объекте (для почасовой аренды)',
        ),
    )
    op.add_column(
        'order_items',
        sa.Column(
            'hours_count',
            sa.Integer(),
            nullable=True,
            comment='Количество оплачиваемых часов работы (для почасовой аренды)',
        ),
    )
    op.add_column(
        'order_items',
        sa.Column(
            'price_per_hour_snapshot',
            sa.Numeric(precision=10, scale=2),
            nullable=True,
            comment='Зафиксированная цена часа работы (для почасовой аренды), BYN',
        ),
    )
    op.add_column(
        'order_items',
        sa.Column(
            'hours_cost',
            sa.Numeric(precision=10, scale=2),
            nullable=False,
            server_default=sa.text('0.00'),
            comment='Стоимость почасовой работы по позиции, BYN',
        ),
    )
    op.alter_column(
        'order_items',
        'shifts_count',
        existing_type=sa.INTEGER(),
        comment='Количество оплачиваемых смен (0 для почасовой аренды)',
        existing_nullable=False,
    )

    # --- Итоги заказа и тип заказчика ------------------------------------
    op.add_column(
        'orders',
        sa.Column(
            'total_hourly_cost',
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            server_default=sa.text('0.00'),
            comment='Суммарная стоимость почасовой аренды, BYN',
        ),
    )
    customer_type_enum = postgresql.ENUM(
        'INDIVIDUAL',
        'LEGAL_ENTITY',
        name='customer_type',
        create_type=False,
    )
    op.add_column(
        'orders',
        sa.Column(
            'customer_type_snapshot',
            customer_type_enum,
            nullable=True,
            comment='Тип заказчика на момент оформления (физлицо или юрлицо)',
        ),
    )

    # --- Подтверждение телефона ------------------------------------------
    op.add_column(
        'users',
        sa.Column(
            'phone_verified_at',
            sa.DateTime(timezone=True),
            nullable=True,
            comment='Дата и время подтверждения номера телефона кодом из SMS',
        ),
    )
    op.create_table(
        'phone_verification_codes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            'phone',
            sa.String(length=25),
            nullable=False,
            comment='Нормализованный номер телефона в формате +375XXXXXXXXX',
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
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_phone_verification_codes_phone',
        'phone_verification_codes',
        ['phone'],
        unique=False,
    )
    op.create_index(
        'ix_phone_verification_phone_created',
        'phone_verification_codes',
        ['phone', 'created_at'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_phone_verification_phone_created', table_name='phone_verification_codes')
    op.drop_index('ix_phone_verification_codes_phone', table_name='phone_verification_codes')
    op.drop_table('phone_verification_codes')

    op.drop_column('users', 'phone_verified_at')

    op.drop_column('orders', 'customer_type_snapshot')
    op.drop_column('orders', 'total_hourly_cost')

    op.alter_column(
        'order_items',
        'shifts_count',
        existing_type=sa.INTEGER(),
        comment='Количество оплачиваемых смен (дней)',
        existing_nullable=False,
    )
    op.drop_column('order_items', 'hours_cost')
    op.drop_column('order_items', 'price_per_hour_snapshot')
    op.drop_column('order_items', 'hours_count')
    op.drop_column('order_items', 'start_time')
    op.drop_column('order_items', 'rental_mode')

    postgresql.ENUM(name='rental_mode').drop(op.get_bind(), checkfirst=True)

    # Возвращаем прежнюю семантику: price_per_hour = час переработки.
    op.execute(
        "UPDATE equipment SET price_per_hour = overtime_hour_rate "
        "WHERE overtime_hour_rate IS NOT NULL"
    )
    op.alter_column(
        'equipment',
        'price_per_hour',
        existing_type=sa.NUMERIC(precision=10, scale=2),
        comment='Стоимость дополнительного часа переработки, BYN',
        existing_nullable=False,
    )
    op.drop_column('equipment', 'overtime_hour_rate')
