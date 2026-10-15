"""create orders and order_items tables

Revision ID: e3456f789012
Revises: d2345e678901
Create Date: 2026-10-15 08:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'e3456f789012'
down_revision: Union[str, Sequence[str], None] = 'd2345e678901'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Создание enum типов для PostgreSQL
    try:
        op.execute(
            "DO $$ BEGIN "
            "CREATE TYPE order_status AS ENUM ('PENDING', 'UNDER_REVIEW', 'APPROVED', 'IN_PROGRESS', 'COMPLETED', 'REJECTED', 'CANCELLED', 'pending', 'under_review', 'approved', 'in_progress', 'completed', 'rejected', 'cancelled'); "
            "EXCEPTION WHEN duplicate_object THEN null; "
            "END $$;"
        )
        op.execute(
            "DO $$ BEGIN "
            "CREATE TYPE document_status AS ENUM ('NOT_REQUIRED', 'PENDING_REVIEW', 'VERIFIED', 'REJECTED', 'not_required', 'pending_review', 'verified', 'rejected'); "
            "EXCEPTION WHEN duplicate_object THEN null; "
            "END $$;"
        )
    except Exception:
        pass

    # 2. Создание таблицы orders
    op.create_table(
        'orders',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('order_number', sa.String(length=50), nullable=False, comment='Уникальный номер заказа'),
        sa.Column('user_id', sa.Integer(), nullable=False, comment='Идентификатор заказчика'),
        sa.Column(
            'status',
            postgresql.ENUM(
                'PENDING', 'UNDER_REVIEW', 'APPROVED', 'IN_PROGRESS', 'COMPLETED', 'REJECTED', 'CANCELLED',
                name='order_status',
                create_type=False
            ),
            server_default='PENDING',
            nullable=False,
            comment='Статус заявки'
        ),
        sa.Column('site_address', sa.String(length=255), nullable=False, comment='Адрес строительного объекта'),
        sa.Column('contact_name', sa.String(length=150), nullable=False, comment='ФИО контактного лица'),
        sa.Column('contact_phone', sa.String(length=25), nullable=False, comment='Телефон на объекте'),
        sa.Column('delivery_datetime', sa.DateTime(timezone=True), nullable=False, comment='Дата и время подачи техники'),
        sa.Column('customer_notes', sa.Text(), nullable=True, comment='Пожелания клиента'),
        sa.Column('manager_notes', sa.Text(), nullable=True, comment='Комментарии менеджера'),
        sa.Column('total_shifts_cost', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False, comment='Стоимость смен, BYN'),
        sa.Column('total_delivery_cost', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False, comment='Стоимость доставки, BYN'),
        sa.Column('total_cost', sa.Numeric(precision=12, scale=2), server_default='0.00', nullable=False, comment='Итоговая сумма заказа, BYN'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_orders_order_number'), 'orders', ['order_number'], unique=True)
    op.create_index(op.f('ix_orders_user_id'), 'orders', ['user_id'], unique=False)
    op.create_index(op.f('ix_orders_status'), 'orders', ['status'], unique=False)

    # 3. Создание таблицы order_items
    op.create_table(
        'order_items',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('order_id', sa.Integer(), nullable=False, comment='Идентификатор заказа'),
        sa.Column('equipment_id', sa.Integer(), nullable=False, comment='Идентификатор спецтехники'),
        sa.Column('start_date', sa.Date(), nullable=False, comment='Дата начала аренды'),
        sa.Column('end_date', sa.Date(), nullable=False, comment='Дата окончания аренды'),
        sa.Column('shifts_count', sa.Integer(), server_default='1', nullable=False, comment='Количество смен'),
        sa.Column('without_operator', sa.Boolean(), server_default='false', nullable=False, comment='Аренда без оператора'),
        sa.Column('operator_document_url', sa.String(length=500), nullable=True, comment='Файл допуска'),
        sa.Column(
            'operator_document_status',
            postgresql.ENUM(
                'NOT_REQUIRED', 'PENDING_REVIEW', 'VERIFIED', 'REJECTED',
                name='document_status',
                create_type=False
            ),
            server_default='NOT_REQUIRED',
            nullable=False,
            comment='Статус проверки допуска'
        ),
        sa.Column('price_per_shift_snapshot', sa.Numeric(precision=10, scale=2), nullable=False, comment='Фиксированная цена смены'),
        sa.Column('delivery_price_snapshot', sa.Numeric(precision=10, scale=2), server_default='0.00', nullable=False, comment='Фиксированная доставка'),
        sa.Column(
            'delivery_type_snapshot',
            postgresql.ENUM(
                'SELF_PROPELLED', 'LOWBOY_TRAILER',
                name='delivery_type',
                create_type=False
            ),
            nullable=False,
            comment='Тип доставки'
        ),
        sa.Column('total_item_price', sa.Numeric(precision=10, scale=2), nullable=False, comment='Итоговая стоимость позиции'),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['equipment_id'], ['equipment.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_order_items_order_id'), 'order_items', ['order_id'], unique=False)
    op.create_index(op.f('ix_order_items_equipment_id'), 'order_items', ['equipment_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_order_items_equipment_id'), table_name='order_items')
    op.drop_index(op.f('ix_order_items_order_id'), table_name='order_items')
    op.drop_table('order_items')
    op.drop_index(op.f('ix_orders_status'), table_name='orders')
    op.drop_index(op.f('ix_orders_user_id'), table_name='orders')
    op.drop_index(op.f('ix_orders_order_number'), table_name='orders')
    op.drop_table('orders')
    op.execute("DROP TYPE IF EXISTS document_status;")
    op.execute("DROP TYPE IF EXISTS order_status;")
