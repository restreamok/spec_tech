from datetime import datetime
import math
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_active_user, get_db, require_staff
from app.models.invoice import Invoice, InvoiceStatus
from app.models.order import Order
from app.models.user import User, UserRole
from app.schemas.invoice import (
    InvoiceListResponse,
    InvoicePaymentRecord,
    InvoiceResponse,
)

router = APIRouter()

PAGE_SIZE = 10


@router.get("", response_model=InvoiceListResponse, summary="Список счетов на оплату (Invoices)")
async def list_invoices(
    page: int = Query(1, ge=1, description="Номер страницы"),
    status: Optional[InvoiceStatus] = Query(None, description="Фильтр по статусу счёта (ISSUED, PAID, CANCELLED)"),
    order_id: Optional[int] = Query(None, description="Фильтр по номеру заказа"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Получение реестра счетов на оплату аренды.
    - Клиент видит исключительно счета по своим заказам.
    - Менеджеры и администраторы видят полную финансовую отчетность компании.
    """
    conditions = []

    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER):
        # Ограничиваем счетами только данного пользователя
        conditions.append(Order.user_id == current_user.id)

    if status is not None:
        conditions.append(Invoice.status == status)

    if order_id is not None:
        conditions.append(Invoice.order_id == order_id)

    # Подсчет общего количества
    count_query = (
        select(func.count(Invoice.id))
        .join(Order, Invoice.order_id == Order.id)
    )
    if conditions:
        count_query = count_query.where(*conditions)

    count_res = await db.execute(count_query)
    total = count_res.scalar_one() or 0

    # Выборка счетов
    query = (
        select(Invoice)
        .join(Order, Invoice.order_id == Order.id)
        .order_by(Invoice.created_at.desc())
    )
    if conditions:
        query = query.where(*conditions)

    offset = (page - 1) * PAGE_SIZE
    query = query.offset(offset).limit(PAGE_SIZE)

    result = await db.execute(query)
    items = result.scalars().all()
    pages = max(1, math.ceil(total / PAGE_SIZE))

    return InvoiceListResponse(
        items=items,
        total=total,
        page=page,
        page_size=PAGE_SIZE,
        pages=pages
    )


@router.get("/{invoice_id}", response_model=InvoiceResponse, summary="Получить детальную информацию о счёте")
async def get_invoice(
    invoice_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Детальная информация о счёте на оплату.
    Доступно владельцу связанного заказа либо сотрудникам компании.
    """
    query = (
        select(Invoice)
        .options(selectinload(Invoice.order))
        .where(Invoice.id == invoice_id)
    )
    result = await db.execute(query)
    invoice = result.scalar_one_or_none()

    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Счёт с id={invoice_id} не найден"
        )

    # Проверка прав доступа
    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER):
        if not invoice.order or invoice.order.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="У вас нет прав для просмотра данного счёта"
            )

    return invoice


@router.patch("/{invoice_id}/pay", response_model=InvoiceResponse, summary="Зафиксировать оплату счёта (бухгалтерия / менеджер)")
async def record_invoice_payment(
    invoice_id: int,
    payment_in: InvoicePaymentRecord,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Фиксация поступления денежных средств по счёту в ЗАО «Альфа-Банк» (безналичный расчет, ЕРИП или карта).
    Переводит счёт в статус PAID.
    Доступно сотрудникам (ADMIN, MANAGER).
    """
    query = (
        select(Invoice)
        .options(selectinload(Invoice.order))
        .where(Invoice.id == invoice_id)
    )
    result = await db.execute(query)
    invoice = result.scalar_one_or_none()

    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Счёт с id={invoice_id} не найден"
        )

    if invoice.status == InvoiceStatus.PAID:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Счёт #{invoice.invoice_number} уже был оплачен ранее ({invoice.payment_date.strftime('%d.%m.%Y %H:%M') if invoice.payment_date else ''})"
        )

    if invoice.status == InvoiceStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Невозможно оплатить аннулированный счёт #{invoice.invoice_number}"
        )

    invoice.status = InvoiceStatus.PAID
    invoice.payment_method = payment_in.payment_method
    invoice.payment_date = payment_in.payment_date or datetime.now()

    if payment_in.manager_notes and invoice.order:
        existing_notes = invoice.order.manager_notes or ""
        invoice.order.manager_notes = f"{existing_notes} [Оплата счёта {invoice.invoice_number}: {payment_in.manager_notes}]".strip()

    await db.commit()
    await db.refresh(invoice)

    return invoice


@router.patch("/{invoice_id}/cancel", response_model=InvoiceResponse, summary="Аннулировать счёт на оплату")
async def cancel_invoice(
    invoice_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Аннулирование выставленного счёта (например, при отказе клиента или изменении состава заказа).
    Доступно сотрудникам (ADMIN, MANAGER).
    """
    query = (
        select(Invoice)
        .where(Invoice.id == invoice_id)
    )
    result = await db.execute(query)
    invoice = result.scalar_one_or_none()

    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Счёт с id={invoice_id} не найден"
        )

    if invoice.status == InvoiceStatus.PAID:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Невозможно аннулировать уже оплаченный счёт #{invoice.invoice_number}"
        )

    invoice.status = InvoiceStatus.CANCELLED
    await db.commit()
    await db.refresh(invoice)

    return invoice
