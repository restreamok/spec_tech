"""create categories and equipment tables

Revision ID: d2345e678901
Revises: c5123d456789
Create Date: 2026-10-14 21:55:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'd2345e678901'
down_revision: Union[str, Sequence[str], None] = 'c5123d456789'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Создание таблицы categories
    op.create_table(
        'categories',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False, comment='Название категории'),
        sa.Column('slug', sa.String(length=100), nullable=False, comment='URL-идентификатор категории'),
        sa.Column('description', sa.Text(), nullable=True, comment='Описание категории'),
        sa.Column('image_url', sa.String(length=500), nullable=True, comment='Изображение категории'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name')
    )
    op.create_index(op.f('ix_categories_slug'), 'categories', ['slug'], unique=True)

    # 2. Создание enum типов для PostgreSQL
    try:
        op.execute(
            "DO $$ BEGIN "
            "CREATE TYPE delivery_type AS ENUM ('SELF_PROPELLED', 'LOWBOY_TRAILER', 'self_propelled', 'lowboy_trailer'); "
            "EXCEPTION WHEN duplicate_object THEN null; "
            "END $$;"
        )
        op.execute(
            "DO $$ BEGIN "
            "CREATE TYPE equipment_status AS ENUM ('AVAILABLE', 'RENTED', 'MAINTENANCE', 'ARCHIVED', 'available', 'rented', 'maintenance', 'archived'); "
            "EXCEPTION WHEN duplicate_object THEN null; "
            "END $$;"
        )
    except Exception:
        pass

    # 3. Создание таблицы equipment
    op.create_table(
        'equipment',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('category_id', sa.Integer(), nullable=False, comment='Идентификатор категории'),
        sa.Column('name', sa.String(length=255), nullable=False, comment='Наименование модели'),
        sa.Column('description', sa.Text(), nullable=False, comment='Подробное техническое описание'),
        sa.Column('price_per_shift', sa.Numeric(precision=10, scale=2), nullable=False, comment='Цена за смену 8ч, BYN'),
        sa.Column('price_per_hour', sa.Numeric(precision=10, scale=2), nullable=False, comment='Цена за час переработки, BYN'),
        sa.Column(
            'delivery_type',
            postgresql.ENUM('SELF_PROPELLED', 'LOWBOY_TRAILER', name='delivery_type', create_type=False),
            server_default='SELF_PROPELLED',
            nullable=False,
            comment='Тип доставки'
        ),
        sa.Column('delivery_price', sa.Numeric(precision=10, scale=2), server_default='0.00', nullable=False, comment='Стоимость доставки, BYN'),
        sa.Column('has_operator', sa.Boolean(), server_default='true', nullable=False, comment='Возможна работа с оператором'),
        sa.Column('allow_without_operator', sa.Boolean(), server_default='false', nullable=False, comment='Разрешена аренда без оператора'),
        sa.Column('operator_required_doc', sa.String(length=255), nullable=True, comment='Требуемое удостоверение'),
        sa.Column('specifications', sa.JSON(), server_default='{}', nullable=False, comment='Технические характеристики'),
        sa.Column(
            'status',
            postgresql.ENUM('AVAILABLE', 'RENTED', 'MAINTENANCE', 'ARCHIVED', name='equipment_status', create_type=False),
            server_default='AVAILABLE',
            nullable=False,
            comment='Статус техники'
        ),
        sa.Column('main_image_url', sa.String(length=500), nullable=True, comment='Основное фото'),
        sa.Column('images', sa.JSON(), server_default='[]', nullable=False, comment='Дополнительные фото'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['category_id'], ['categories.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_equipment_category_id'), 'equipment', ['category_id'], unique=False)
    op.create_index(op.f('ix_equipment_name'), 'equipment', ['name'], unique=False)
    op.create_index(op.f('ix_equipment_status'), 'equipment', ['status'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_equipment_status'), table_name='equipment')
    op.drop_index(op.f('ix_equipment_name'), table_name='equipment')
    op.drop_index(op.f('ix_equipment_category_id'), table_name='equipment')
    op.drop_table('equipment')
    op.drop_index(op.f('ix_categories_slug'), table_name='categories')
    op.drop_table('categories')
