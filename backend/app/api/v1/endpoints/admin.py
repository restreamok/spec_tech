from datetime import date, datetime, timedelta
from typing import List, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db, require_staff
from app.core.db import use_row_lock
from app.models.category import Category
from app.models.equipment import Equipment, EquipmentStatus
from app.models.invoice import Invoice, InvoiceStatus
from app.models.order import DocumentStatus, Order, OrderItem, OrderStatus
from app.models.user import User
from app.schemas.admin import (
    DashboardStatsResponse,
    EquipmentMaintenanceUpdate,
    EquipmentTimelineItem,
    TimelineBookingEntry,
)
from app.schemas.equipment import EquipmentResponse

router = APIRouter()


@router.get("/dashboard-stats", response_model=DashboardStatsResponse, summary="Сводная статистика диспетчера и KPI автопарка")
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Возвращает ключевые показатели эффективности (KPI) автопарка спецтехники:
    - Загрузка парка (всего, свободно, в работе, на ремонте/ТО, процент загрузки)
    - Очередь заказов (требуют рассмотрения, активные, выполненные)
    - Финансовая сводка (выручка в Альфа-Банке, дебиторская задолженность, объем контрактов)
    Доступно сотрудникам (ADMIN, MANAGER).
    """
    # 1. Парк техники (считаем единицы, а не только карточки моделей)
    total_eq_res = await db.execute(
        select(func.coalesce(func.sum(Equipment.units_count), 0)).where(
            Equipment.status != EquipmentStatus.ARCHIVED
        )
    )
    total_equipment = int(total_eq_res.scalar_one() or 0)

    avail_eq_res = await db.execute(
        select(func.coalesce(func.sum(Equipment.units_count), 0)).where(
            Equipment.status == EquipmentStatus.AVAILABLE
        )
    )
    available_equipment = int(avail_eq_res.scalar_one() or 0)

    maint_eq_res = await db.execute(
        select(func.coalesce(func.sum(Equipment.units_count), 0)).where(
            Equipment.status == EquipmentStatus.MAINTENANCE
        )
    )
    maintenance_equipment = int(maint_eq_res.scalar_one() or 0)

    # Техника в работе (занятые единицы в активных заказах)
    rented_eq_res = await db.execute(
        select(func.coalesce(func.sum(OrderItem.quantity), 0))
        .join(Order, OrderItem.order_id == Order.id)
        .where(Order.status.in_([OrderStatus.APPROVED, OrderStatus.IN_PROGRESS]))
    )
    rented_equipment = int(rented_eq_res.scalar_one() or 0)

    utilization_rate = round((rented_equipment / total_equipment * 100), 1) if total_equipment > 0 else 0.0

    # 2. Очередь заказов и документов на проверку
    pending_orders_res = await db.execute(
        select(func.count(Order.id)).where(Order.status.in_([OrderStatus.PENDING, OrderStatus.UNDER_REVIEW]))
    )
    pending_orders_count = pending_orders_res.scalar_one() or 0

    pending_docs_res = await db.execute(
        select(func.count(OrderItem.id))
        .join(Order, OrderItem.order_id == Order.id)
        .where(
            OrderItem.without_operator == True,
            OrderItem.operator_document_status == DocumentStatus.PENDING_REVIEW,
            Order.status.in_([OrderStatus.PENDING, OrderStatus.UNDER_REVIEW])
        )
    )
    pending_documents_count = pending_docs_res.scalar_one() or 0

    active_orders_res = await db.execute(
        select(func.count(Order.id)).where(Order.status.in_([OrderStatus.APPROVED, OrderStatus.IN_PROGRESS]))
    )
    active_orders_count = active_orders_res.scalar_one() or 0

    completed_orders_res = await db.execute(
        select(func.count(Order.id)).where(Order.status == OrderStatus.COMPLETED)
    )
    completed_orders_count = completed_orders_res.scalar_one() or 0

    # 3. Финансовые показатели
    paid_inv_res = await db.execute(
        select(func.coalesce(func.sum(Invoice.amount), 0.0)).where(Invoice.status == InvoiceStatus.PAID)
    )
    total_revenue = float(paid_inv_res.scalar_one() or 0.0)

    issued_inv_res = await db.execute(
        select(func.coalesce(func.sum(Invoice.amount), 0.0)).where(Invoice.status == InvoiceStatus.ISSUED)
    )
    pending_revenue = float(issued_inv_res.scalar_one() or 0.0)

    contracts_res = await db.execute(
        select(func.coalesce(func.sum(Order.total_cost), 0.0)).where(
            Order.status.not_in([OrderStatus.CANCELLED, OrderStatus.REJECTED])
        )
    )
    total_orders_volume = float(contracts_res.scalar_one() or 0.0)

    return DashboardStatsResponse(
        total_equipment=total_equipment,
        available_equipment=available_equipment,
        rented_equipment=rented_equipment,
        maintenance_equipment=maintenance_equipment,
        utilization_rate=utilization_rate,
        pending_orders_count=pending_orders_count,
        pending_documents_count=pending_documents_count,
        active_orders_count=active_orders_count,
        completed_orders_count=completed_orders_count,
        total_revenue=round(total_revenue, 2),
        pending_revenue=round(pending_revenue, 2),
        total_orders_volume=round(total_orders_volume, 2)
    )


@router.patch("/equipment/{equipment_id}/maintenance", response_model=EquipmentResponse, summary="Управление сервисом и ТО техники (отправка в ремонт / ввод в строй)")
async def update_equipment_maintenance(
    equipment_id: int = Path(..., ge=1, le=2_147_483_647, description="ID техники"),
    maint_in: EquipmentMaintenanceUpdate = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Перевод машины в статус ремонта/ТО (MAINTENANCE) с указанием причины,
    либо возврат в строй (AVAILABLE).
    При статусе MAINTENANCE система автоматически блокирует новое бронирование данной техники.
    Доступно сотрудникам (ADMIN, MANAGER).
    """
    # Блокируем строку техники: смена статуса не должна гоняться
    # с созданием/одобрением заказов и стартом аренды.
    query = use_row_lock(
        db,
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.id == equipment_id),
    )
    result = await db.execute(query)
    equipment = result.scalar_one_or_none()

    if not equipment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Единица техники с id={equipment_id} не найдена"
        )

    if equipment.status == EquipmentStatus.ARCHIVED and maint_in.status != EquipmentStatus.AVAILABLE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Невозможно перевести архивную технику на обслуживание без предварительного восстановления"
        )

    # Нельзя убрать машину с линии, если по ней уже есть подтверждённые
    # или активные заказы: клиент останется с бронью на несуществующую технику.
    if maint_in.status == EquipmentStatus.MAINTENANCE:
        active_orders = await db.scalar(
            select(func.count())
            .select_from(OrderItem)
            .join(Order, OrderItem.order_id == Order.id)
            .where(
                OrderItem.equipment_id == equipment_id,
                Order.status.in_([OrderStatus.APPROVED, OrderStatus.IN_PROGRESS]),
            )
        )
        if active_orders:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Нельзя отправить технику на ТО: по ней есть активные заказы "
                    f"({active_orders}). Сначала завершите или отмените их."
                ),
            )

    equipment.status = maint_in.status

    # Сохраняем сервисные пометки в спецификации машины
    specs = dict(equipment.specifications or {})
    if maint_in.notes:
        specs["maintenance_notes"] = maint_in.notes
        specs["maintenance_updated_at"] = datetime.now().strftime("%d.%m.%Y %H:%M")
    elif maint_in.status == EquipmentStatus.AVAILABLE:
        specs.pop("maintenance_notes", None)
    equipment.specifications = specs

    await db.commit()
    await db.refresh(equipment)

    res = await db.execute(query)
    return res.scalar_one()


@router.get("/schedule-timeline", response_model=List[EquipmentTimelineItem], summary="Календарная шахматка занятости парка спецтехники (Timeline)")
async def get_schedule_timeline(
    start_date: Optional[date] = Query(None, description="Начало периода (по умолчанию -5 дней от сегодня)"),
    end_date: Optional[date] = Query(None, description="Конец периода (по умолчанию +25 дней от сегодня)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Формирует данные для шахматки занятости автопарка (Gantt timeline):
    показывает каждую единицу техники и периоды её работы на объектах.
    Позволяет диспетчеру мгновенно видеть окна простоя и планировать подачу.
    """
    if not start_date:
        start_date = date.today() - timedelta(days=5)
    if not end_date:
        end_date = date.today() + timedelta(days=25)

    if end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Конечная дата диапазона не может быть меньше начальной"
        )

    # Выбираем всю технику парка кроме архивной
    equip_query = (
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.status != EquipmentStatus.ARCHIVED)
        .order_by(Equipment.category_id, Equipment.name)
    )
    equip_res = await db.execute(equip_query)
    equip_items = equip_res.scalars().all()

    # Выбираем бронирования в заданном диапазоне
    items_query = (
        select(OrderItem)
        .join(Order, OrderItem.order_id == Order.id)
        .options(selectinload(OrderItem.order).selectinload(Order.user))
        .where(
            Order.status.in_([OrderStatus.APPROVED, OrderStatus.IN_PROGRESS, OrderStatus.COMPLETED]),
            OrderItem.start_date <= end_date,
            OrderItem.end_date >= start_date
        )
    )
    items_res = await db.execute(items_query)
    booked_items = items_res.scalars().all()

    # Группируем бронирования по equipment_id
    bookings_by_equip: dict[int, list[TimelineBookingEntry]] = {}
    for bi in booked_items:
        client_title = (
            bi.order.client_legal_name or
            (bi.order.user.full_name_or_company if bi.order.user else bi.order.contact_name)
        )
        entry = TimelineBookingEntry(
            order_id=bi.order_id,
            order_number=bi.order.order_number,
            client_name=client_title,
            start_date=bi.start_date.isoformat(),
            end_date=bi.end_date.isoformat(),
            shifts_count=bi.shifts_count,
            order_status=bi.order.status.value,
            site_address=bi.order.site_address
        )
        bookings_by_equip.setdefault(bi.equipment_id, []).append(entry)

    timeline_result: List[EquipmentTimelineItem] = []
    for eq in equip_items:
        timeline_result.append(
            EquipmentTimelineItem(
                equipment_id=eq.id,
                equipment_name=eq.name,
                category_name=eq.category.name if eq.category else "Техника",
                current_status=eq.status.value,
                bookings=bookings_by_equip.get(eq.id, [])
            )
        )

    return timeline_result
