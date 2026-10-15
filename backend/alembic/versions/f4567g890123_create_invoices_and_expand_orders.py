"""create invoices and expand orders and order_items tables

Revision ID: f4567g890123
Revises: e3456f789012
Create Date: 2026-10-15 09:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'f4567g890123'
down_revision: Union[str, Sequence[str], None] = 'e3456f789012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Создание enum типа invoice_status для PostgreSQL
    try:
        op.execute(
            "DO $$ BEGIN "
            "CREATE TYPE invoice_status AS ENUM ('ISSUED', 'PAID', 'CANCELLED', 'issued', 'paid', 'cancelled'); "
            "EXCEPTION WHEN duplicate_object THEN null; "
            "END $$;"
        )
    except Exception:
        pass

    # 2. Создание таблицы invoices
    op.create_table(
        'invoices',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('invoice_number', sa.String(length=50), nullable=False, comment='Номер счёта'),
        sa.Column('order_id', sa.Integer(), nullable=False, comment='Идентификатор заказа'),
        sa.Column('amount', sa.Numeric(precision=12, scale=2), nullable=False, comment='Сумма счёта с НДС 20%, BYN'),
        sa.Column('vat_amount', sa.Numeric(precision=12, scale=2), nullable=False, comment='Сумма НДС (20%), BYN'),
        sa.Column('amount_without_vat', sa.Numeric(precision=12, scale=2), nullable=False, comment='Сумма без НДС, BYN'),
        sa.Column(
            'status',
            postgresql.ENUM('ISSUED', 'PAID', 'CANCELLED', name='invoice_status', create_type=False),
            server_default='ISSUED',
            nullable=False,
            comment='Статус счёта'
        ),
        sa.Column('payment_method', sa.String(length=100), nullable=True, comment='Способ оплаты'),
        sa.Column('payment_date', sa.DateTime(timezone=True), nullable=True, comment='Дата платежа'),
        sa.Column('pdf_url', sa.String(length=500), nullable=True, comment='Ссылка на PDF счёта'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_invoices_invoice_number'), 'invoices', ['invoice_number'], unique=True)
    op.create_index(op.f('ix_invoices_order_id'), 'invoices', ['order_id'], unique=False)
    op.create_index(op.f('ix_invoices_status'), 'invoices', ['status'], unique=False)

    # 3. Расширение таблицы orders (договорные, юридические и PDF поля)
    op.add_column('orders', sa.Column('contract_number', sa.String(length=60), nullable=True, comment='Номер договора'))
    op.add_column('orders', sa.Column('contract_date', sa.Date(), nullable=True, comment='Дата договора'))
    op.add_column('orders', sa.Column('client_legal_name', sa.String(length=255), nullable=True, comment='Наименование заказчика'))
    op.add_column('orders', sa.Column('client_legal_address', sa.String(length=300), nullable=True, comment='Юр. адрес заказчика'))
    op.add_column('orders', sa.Column('client_unp', sa.String(length=9), nullable=True, comment='УНП заказчика'))
    op.add_column('orders', sa.Column('client_signatory_name', sa.String(length=150), nullable=True, comment='ФИО руководителя'))
    op.add_column('orders', sa.Column('client_signatory_basis', sa.String(length=100), server_default='Устава', nullable=True, comment='Основание полномочий'))
    op.add_column('orders', sa.Column('client_bank_name', sa.String(length=150), nullable=True, comment='Банк заказчика'))
    op.add_column('orders', sa.Column('client_bank_bik', sa.String(length=12), nullable=True, comment='БИК банка заказчика'))
    op.add_column('orders', sa.Column('client_iban', sa.String(length=34), nullable=True, comment='IBAN заказчика'))
    op.add_column('orders', sa.Column('site_foreman_name', sa.String(length=150), nullable=True, comment='ФИО прораба'))
    op.add_column('orders', sa.Column('site_foreman_phone', sa.String(length=30), nullable=True, comment='Телефон прораба'))
    op.add_column('orders', sa.Column('site_foreman_basis', sa.String(length=150), nullable=True, comment='Основание полномочий прораба'))
    op.add_column('orders', sa.Column('contract_pdf_url', sa.String(length=500), nullable=True, comment='PDF договора'))
    op.add_column('orders', sa.Column('handover_act_pdf_url', sa.String(length=500), nullable=True, comment='PDF акта приёма-передачи'))
    op.add_column('orders', sa.Column('invoice_pdf_url', sa.String(length=500), nullable=True, comment='PDF счёта'))
    op.add_column('orders', sa.Column('return_act_pdf_url', sa.String(length=500), nullable=True, comment='PDF акта возврата'))
    op.add_column('orders', sa.Column('service_act_pdf_url', sa.String(length=500), nullable=True, comment='PDF акта услуг'))

    # 4. Расширение таблицы order_items (метрологические поля и индивидуальный акт)
    op.add_column('order_items', sa.Column('start_hour_meter', sa.Numeric(precision=10, scale=1), nullable=True, comment='Моточасы при передаче'))
    op.add_column('order_items', sa.Column('end_hour_meter', sa.Numeric(precision=10, scale=1), nullable=True, comment='Моточасы при возврате'))
    op.add_column('order_items', sa.Column('start_fuel_liters', sa.Numeric(precision=8, scale=1), nullable=True, comment='Топливо при передаче'))
    op.add_column('order_items', sa.Column('end_fuel_liters', sa.Numeric(precision=8, scale=1), nullable=True, comment='Топливо при возврате'))
    op.add_column('order_items', sa.Column('defects_notes', sa.Text(), nullable=True, comment='Замечания по состоянию'))
    op.add_column('order_items', sa.Column('handover_act_pdf_url', sa.String(length=500), nullable=True, comment='PDF индивидуального акта'))


def downgrade() -> None:
    # 4. Откат колонок order_items
    op.drop_column('order_items', 'handover_act_pdf_url')
    op.drop_column('order_items', 'defects_notes')
    op.drop_column('order_items', 'end_fuel_liters')
    op.drop_column('order_items', 'start_fuel_liters')
    op.drop_column('order_items', 'end_hour_meter')
    op.drop_column('order_items', 'start_hour_meter')

    # 3. Откат колонок orders
    op.drop_column('orders', 'service_act_pdf_url')
    op.drop_column('orders', 'return_act_pdf_url')
    op.drop_column('orders', 'invoice_pdf_url')
    op.drop_column('orders', 'handover_act_pdf_url')
    op.drop_column('orders', 'contract_pdf_url')
    op.drop_column('orders', 'site_foreman_basis')
    op.drop_column('orders', 'site_foreman_phone')
    op.drop_column('orders', 'site_foreman_name')
    op.drop_column('orders', 'client_iban')
    op.drop_column('orders', 'client_bank_bik')
    op.drop_column('orders', 'client_bank_name')
    op.drop_column('orders', 'client_signatory_basis')
    op.drop_column('orders', 'client_signatory_name')
    op.drop_column('orders', 'client_unp')
    op.drop_column('orders', 'client_legal_address')
    op.drop_column('orders', 'client_legal_name')
    op.drop_column('orders', 'contract_date')
    op.drop_column('orders', 'contract_number')

    # 2. Откат таблицы invoices
    op.drop_index(op.f('ix_invoices_status'), table_name='invoices')
    op.drop_index(op.f('ix_invoices_order_id'), table_name='invoices')
    op.drop_index(op.f('ix_invoices_invoice_number'), table_name='invoices')
    op.drop_table('invoices')

    # 1. Откат типа
    op.execute("DROP TYPE IF EXISTS invoice_status;")
