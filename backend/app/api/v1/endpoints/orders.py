from datetime import date, datetime, time, timezone
import math
import mimetypes
import os
from pathlib import Path
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_current_active_user, get_db, require_staff
from app.core.db import use_row_lock
from app.core.files import safe_upload_filename
from app.models.equipment import Equipment, EquipmentStatus
from app.models.invoice import Invoice, InvoiceStatus
from app.models.order import DocumentStatus, Order, OrderItem, OrderStatus, RentalMode
from app.models.user import CustomerType, User, UserRole
from app.services.booking import (
    BookingSlot,
    find_overlapping_equipment_id,
    slot_from_item,
    slots_conflict,
)
from app.services.email import send_order_status_notification
from app.services.pricing import (
    RentalTermsError,
    calculate_item_pricing,
    hourly_end_time,
    validate_hourly_terms,
)
from app.schemas.order import (
    CostCalculationRequest,
    CostCalculationResponse,
    CostItemCalculation,
    ItemDocumentVerify,
    OrderCreate,
    OrderDocumentDataUpdate,
    OrderItemInspectionUpdate,
    OrderItemResponse,
    OrderListResponse,
    OrderResponse,
    OrderStatusUpdate,
)
from app.services.document_generator import (
    generate_contract_pdf,
    generate_handover_act_pdf,
    generate_invoice_pdf,
    generate_offer_pdf,
    generate_receipt_pdf,
)

router = APIRouter()

PAGE_SIZE = 10
ALLOWED_DOC_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
MAX_DOC_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


def has_valid_document_signature(contents: bytes, ext: str) -> bool:
    """Проверяет реальную сигнатуру (magic bytes) загружаемого документа."""
    if not contents:
        return False
    if ext == ".pdf":
        return contents.startswith(b"%PDF-")
    if ext == ".png":
        return contents.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {".jpg", ".jpeg"}:
        return contents.startswith(b"\xff\xd8\xff")
    if ext == ".webp":
        return len(contents) >= 12 and contents[:4] == b"RIFF" and contents[8:12] == b"WEBP"
    return False

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.."))
DOCUMENTS_DIR = os.path.join(BACKEND_DIR, "static", "uploads", "documents")

# P0-7: конечный автомат статусов заказа.
# Источник истины для допустимых переходов на сервере.
ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING: {
        OrderStatus.UNDER_REVIEW,
        OrderStatus.APPROVED,
        OrderStatus.REJECTED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.UNDER_REVIEW: {
        OrderStatus.APPROVED,
        OrderStatus.REJECTED,
        OrderStatus.CANCELLED,
    },
    OrderStatus.APPROVED: {
        OrderStatus.IN_PROGRESS,
        OrderStatus.CANCELLED,
    },
    OrderStatus.IN_PROGRESS: {
        OrderStatus.COMPLETED,
    },
    OrderStatus.COMPLETED: set(),
    OrderStatus.REJECTED: set(),
    OrderStatus.CANCELLED: set(),
}

# Статусы заказа, которые блокируют технику на выбранные даты
BLOCKING_STATUSES = (OrderStatus.APPROVED, OrderStatus.IN_PROGRESS)


def booking_conflict(
    message: str,
    *,
    equipment_id: int | None = None,
    conflict_order_id: int | None = None,
) -> HTTPException:
    """P0-6: единый формат ошибки конфликта бронирования (HTTP 409 Conflict)."""
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": "BOOKING_CONFLICT",
            "message": message,
            "equipment_id": equipment_id,
            "conflict_order_id": conflict_order_id,
        },
    )


def is_booking_integrity_error(exc: IntegrityError) -> bool:
    """Определяет, вызвана ли IntegrityError нарушением бронирования.

    PostgreSQL: 23P01 — exclusion violation. Unique violation (23505)
    считается конфликтом только для явно названного ограничения броней,
    иначе ошибка не маскируется под 409 (например, коллизия order_number).
    """
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "pgcode", None) or getattr(orig, "sqlstate", None)
    if sqlstate == "23P01":
        return True
    if sqlstate == "23505":
        constraint = getattr(getattr(orig, "diag", None), "constraint_name", None) or ""
        constraint = constraint or getattr(orig, "constraint_name", "") or ""
        normalized = constraint.lower()
        return "booking" in normalized or "exclude" in normalized
    return False


async def lock_equipment_rows(
    db: AsyncSession,
    equipment_ids: list[int],
) -> None:
    """P0-5: блокирует строки техники на время критической секции.

    На PostgreSQL используется `SELECT ... FOR UPDATE` (строки блокируются
    до конца транзакции). На SQLite (тесты) блокировка не поддерживается —
    запрос выполняется без неё.
    """
    if not equipment_ids:
        return
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else ""
    stmt = (
        select(Equipment.id)
        .where(Equipment.id.in_(sorted(set(equipment_ids))))
        .order_by(Equipment.id)
    )
    if dialect_name == "postgresql":
        stmt = stmt.with_for_update()
    await db.execute(stmt)


def get_delivery_datetime_utc(order: Order) -> datetime | None:
    """Возвращает дату/время подачи в UTC.

    Значение нормализуется в UTC при создании заказа (см. OrderCreate),
    поэтому naive datetime из SQLite также считается UTC.
    """
    value = order.delivery_datetime
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)



def generate_order_number() -> str:
    """Генерация читаемого уникального номера заказа: ORD-YYYYMMDD-XXXX."""
    today_str = datetime.now().strftime("%Y%m%d")
    unique_suffix = uuid.uuid4().hex[:6].upper()
    return f"ORD-{today_str}-{unique_suffix}"


async def find_booking_conflict(
    db: AsyncSession,
    equipment_id: int,
    slot: BookingSlot,
    exclude_order_id: Optional[int] = None,
) -> Optional[int]:
    """Ищет активное бронирование, пересекающееся со слотом.

    Совместимость: считает, что у модели одна единица. Для моделей с
    несколькими единицами используйте `booked_units_for_slot`.
    """
    booked, conflict_id = await booked_units_for_slot(
        db, equipment_id, slot, exclude_order_id
    )
    if booked >= 1:
        return conflict_id if conflict_id is not None else -1
    return None


async def booked_units_for_slot(
    db: AsyncSession,
    equipment_id: int,
    slot: BookingSlot,
    exclude_order_id: Optional[int] = None,
) -> tuple[int, Optional[int]]:
    """Возвращает количество занятых единиц и id первого конфликтного заказа.

    Сначала выбираются позиции с пересечением дат, затем точное правило
    (смена/час) применяется в Python через `slots_conflict`. Количество
    единиц в позиции учитывается через `OrderItem.quantity`.
    """
    query = (
        select(OrderItem)
        .join(Order, OrderItem.order_id == Order.id)
        .where(
            OrderItem.equipment_id == equipment_id,
            Order.status.in_(BLOCKING_STATUSES),
            OrderItem.start_date <= slot.end_date,
            OrderItem.end_date >= slot.start_date,
        )
    )
    if exclude_order_id:
        query = query.where(Order.id != exclude_order_id)

    res = await db.execute(query)
    booked_units = 0
    first_conflict_order_id: Optional[int] = None
    for existing in res.scalars().all():
        if slots_conflict(slot, slot_from_item(existing)):
            booked_units += max(1, int(existing.quantity or 1))
            if first_conflict_order_id is None:
                first_conflict_order_id = existing.order_id
    return booked_units, first_conflict_order_id


async def check_dates_overlap(
    db: AsyncSession,
    equipment_id: int,
    start_date: date,
    end_date: date,
    exclude_order_id: Optional[int] = None,
) -> Optional[int]:
    """Совместимость: проверка сменного бронирования по диапазону дат."""
    slot = BookingSlot(
        rental_mode=RentalMode.SHIFT,
        start_date=start_date,
        end_date=end_date,
    )
    return await find_booking_conflict(db, equipment_id, slot, exclude_order_id)


@router.post("/calculate-cost", response_model=CostCalculationResponse, summary="Предварительный расчёт стоимости аренды (калькулятор)")
async def calculate_cost(
    calc_in: CostCalculationRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Онлайн-калькулятор стоимости аренды корзины техники.
    Рассчитывает количество смен, стоимость работы, доставку и проверяет правила аренды без оператора.
    Доступен всем пользователям без ограничений.
    """
    items_calc: List[CostItemCalculation] = []
    total_shifts_cost = 0.0
    total_hourly_cost = 0.0
    total_delivery_cost = 0.0
    has_docs_needed = False

    for item in calc_in.items:
        query = select(Equipment).where(Equipment.id == item.equipment_id)
        res = await db.execute(query)
        equipment = res.scalar_one_or_none()

        if not equipment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Спецтехника с id={item.equipment_id} не найдена в каталоге"
            )

        if equipment.status == EquipmentStatus.ARCHIVED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Спецтехника '{equipment.name}' снята с аренды (в архиве)"
            )

        if equipment.status == EquipmentStatus.MAINTENANCE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Спецтехника '{equipment.name}' находится на техническом обслуживании (ТО)"
            )

        if item.without_operator and not equipment.allow_without_operator:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Модель '{equipment.name}' сдается строго с оператором компании"
            )

        try:
            pricing = calculate_item_pricing(
                rental_mode=item.rental_mode,
                price_per_shift=float(equipment.price_per_shift),
                price_per_hour=float(equipment.price_per_hour),
                delivery_price=float(equipment.delivery_price),
                start_date=item.start_date,
                end_date=item.end_date or item.start_date,
                start_time=item.start_time,
                hours_count=item.hours_count,
            )
        except RentalTermsError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"'{equipment.name}': {exc}",
            ) from exc

        requires_doc = bool(item.without_operator and equipment.allow_without_operator)
        if requires_doc:
            has_docs_needed = True

        items_calc.append(
            CostItemCalculation(
                equipment_id=equipment.id,
                equipment_name=equipment.name,
                quantity=item.quantity,
                rental_mode=pricing.rental_mode,
                start_date=pricing.start_date,
                end_date=pricing.end_date,
                start_time=pricing.start_time,
                hours_count=pricing.hours_count,
                shifts_count=pricing.shifts_count,
                price_per_shift=pricing.price_per_shift,
                shifts_cost=round(pricing.shifts_cost * item.quantity, 2),
                price_per_hour=pricing.price_per_hour,
                hours_cost=round(pricing.hours_cost * item.quantity, 2),
                work_cost=round(pricing.work_cost * item.quantity, 2),
                delivery_type=equipment.delivery_type,
                delivery_price=round(pricing.delivery_price * item.quantity, 2),
                item_total=round(pricing.item_total * item.quantity, 2),
                shift_cost_for_day=pricing.shift_cost_for_day,
                savings_vs_shift=round(pricing.savings_vs_shift * item.quantity, 2),
                allow_without_operator=equipment.allow_without_operator,
                without_operator=item.without_operator,
                operator_required_doc=equipment.operator_required_doc,
                requires_document=requires_doc
            )
        )

        total_shifts_cost += pricing.shifts_cost * item.quantity
        total_hourly_cost += pricing.hours_cost * item.quantity
        total_delivery_cost += pricing.delivery_price * item.quantity

    total_cost = round(total_shifts_cost + total_hourly_cost + total_delivery_cost, 2)

    return CostCalculationResponse(
        items=items_calc,
        total_shifts_cost=round(total_shifts_cost, 2),
        total_hourly_cost=round(total_hourly_cost, 2),
        total_delivery_cost=round(total_delivery_cost, 2),
        total_cost=total_cost,
        requires_documents=has_docs_needed
    )


@router.get("/check-availability", summary="Проверить доступность спецтехники на выбранные даты")
async def check_availability(
    equipment_id: int = Query(..., ge=1, description="ID единицы техники"),
    start_date: date = Query(..., description="Дата начала аренды (ГГГГ-ММ-ДД)"),
    end_date: Optional[date] = Query(None, description="Дата окончания аренды (ГГГГ-ММ-ДД)"),
    rental_mode: RentalMode = Query(RentalMode.SHIFT, description="Режим аренды: SHIFT или HOURLY"),
    start_time: Optional[time] = Query(None, description="Время начала работ (для HOURLY)"),
    hours_count: Optional[int] = Query(None, ge=2, le=12, description="Количество часов (для HOURLY)"),
    quantity: int = Query(1, ge=1, le=99, description="Сколько единиц этой модели требуется"),
    db: AsyncSession = Depends(get_db)
):
    """
    Проверяет, свободна ли спецтехника на указанный интервал.
    Для смены проверяется пересечение дат, для почасовой аренды — пересечение времени.
    """
    if end_date is None:
        end_date = start_date

    if rental_mode == RentalMode.HOURLY:
        try:
            validate_hourly_terms(start_date, start_date, start_time, hours_count)
        except RentalTermsError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        end_time = hourly_end_time(start_time, hours_count)  # type: ignore[arg-type]
        slot = BookingSlot(
            rental_mode=RentalMode.HOURLY,
            start_date=start_date,
            end_date=start_date,
            start_time=start_time,
            hours_count=hours_count,
        )
        end_date = start_date
    else:
        if end_date < start_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Дата окончания аренды не может предшествовать дате начала"
            )
        end_time = None
        slot = BookingSlot(
            rental_mode=RentalMode.SHIFT,
            start_date=start_date,
            end_date=end_date,
        )

    eq_res = await db.execute(select(Equipment).where(Equipment.id == equipment_id))
    eq = eq_res.scalar_one_or_none()
    if not eq or eq.status == EquipmentStatus.ARCHIVED:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Единица техники с id={equipment_id} не найдена в каталоге"
        )

    base_response = {
        "equipment_id": equipment_id,
        "rental_mode": slot.rental_mode,
        "start_date": start_date,
        "end_date": end_date,
        "start_time": slot.start_time,
        "end_time": end_time,
        "hours_count": slot.hours_count,
        "requested_quantity": quantity,
        "units_count": max(1, int(eq.units_count or 1)),
        "booked_units": 0,
        "available_units": 0,
    }

    if eq.status == EquipmentStatus.MAINTENANCE:
        base_response.update(
            {
                "available": False,
                "conflict_order_id": None,
                "reason": "Техника находится на техническом обслуживании (ТО)",
            }
        )
        return base_response

    booked_units, conflict = await booked_units_for_slot(db, equipment_id, slot)
    units_count = max(1, int(eq.units_count or 1))
    available_units = max(0, units_count - booked_units)
    available = available_units >= quantity
    base_response.update(
        {
            "available": available,
            "booked_units": booked_units,
            "available_units": available_units,
            "conflict_order_id": conflict,
            "reason": (
                f"На выбранное время свободно {available_units} из {units_count} ед.; "
                f"запрошено {quantity}"
                if not available
                else None
            ),
        }
    )
    return base_response


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED, summary="Оформить новую заявку на аренду (создать заказ)")
async def create_order(
    order_in: OrderCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Оформление заявки на аренду спецтехники клиентом.
    Проверяет доступность каждой машины, условия работы оператора, фиксирует тарифы
    и сохраняет заказ с уникальным номером.
    """
    if current_user.email_verified_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "EMAIL_NOT_VERIFIED",
                "message": "Подтвердите email, чтобы оформить заказ",
            },
        )

    order_items: List[OrderItem] = []
    total_shifts_cost = 0.0
    total_hourly_cost = 0.0
    total_delivery_cost = 0.0
    requires_docs_review = False

    # M-1: одна и та же машина не может занимать пересекающиеся слоты
    # в нескольких позициях одного заказа.
    self_overlap_id = find_overlapping_equipment_id(order_in.items)
    if self_overlap_id is not None:
        raise booking_conflict(
            "В одном заказе одна и та же техника указана на пересекающиеся даты",
            equipment_id=self_overlap_id,
        )

    # P0-5: сначала блокируем строки техники, затем читаем актуальные данные.
    # Это исключает использование устаревшего snapshot (статус/цены).
    equipment_ids = sorted({item_in.equipment_id for item_in in order_in.items})
    await lock_equipment_rows(db, equipment_ids)
    eq_res = await db.execute(
        select(Equipment)
        .where(Equipment.id.in_(equipment_ids))
        .execution_options(populate_existing=True)
    )
    equipment_map = {eq.id: eq for eq in eq_res.scalars().all()}

    for item_in in order_in.items:
        equipment = equipment_map.get(item_in.equipment_id)

        if not equipment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Единица техники с id={item_in.equipment_id} не найдена"
            )

        if equipment.status == EquipmentStatus.ARCHIVED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Единица техники '{equipment.name}' снята с аренды"
            )

        if equipment.status == EquipmentStatus.MAINTENANCE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Единица техники '{equipment.name}' временно недоступна: находится на техническом обслуживании (ТО)"
            )

        # Проверка аренды без машиниста
        if item_in.without_operator and not equipment.allow_without_operator:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Техника '{equipment.name}' сдается строго с нашим штатным машинистом"
            )

        # Проверка пересечения бронирований — после блокировки строк.
        # Учитываем количество единиц: модель может быть занята частично.
        slot = slot_from_item(item_in)
        requested_quantity = max(1, int(item_in.quantity))
        units_count = max(1, int(equipment.units_count or 1))
        booked_units, conflict_id = await booked_units_for_slot(db, equipment.id, slot)
        available_units = max(0, units_count - booked_units)
        if requested_quantity > available_units:
            if item_in.rental_mode == RentalMode.HOURLY:
                window = (
                    f"{item_in.start_date} с {item_in.start_time.strftime('%H:%M')} "
                    f"на {item_in.hours_count} ч"
                )
            else:
                window = f"с {item_in.start_date} по {item_in.end_date}"
            raise booking_conflict(
                f"Техника '{equipment.name}' уже забронирована на выбранное время ({window}). "
                f"Свободно {available_units} из {units_count} ед., запрошено {requested_quantity}.",
                equipment_id=equipment.id,
                conflict_order_id=conflict_id,
            )

        try:
            pricing = calculate_item_pricing(
                rental_mode=item_in.rental_mode,
                price_per_shift=float(equipment.price_per_shift),
                price_per_hour=float(equipment.price_per_hour),
                delivery_price=float(equipment.delivery_price),
                start_date=item_in.start_date,
                end_date=item_in.end_date or item_in.start_date,
                start_time=item_in.start_time,
                hours_count=item_in.hours_count,
            )
        except RentalTermsError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"'{equipment.name}': {exc}",
            ) from exc

        doc_status = (
            DocumentStatus.PENDING_REVIEW if item_in.without_operator else DocumentStatus.NOT_REQUIRED
        )
        if item_in.without_operator:
            requires_docs_review = True

        order_item = OrderItem(
            equipment_id=equipment.id,
            quantity=requested_quantity,
            start_date=pricing.start_date,
            end_date=pricing.end_date,
            shifts_count=pricing.shifts_count,
            rental_mode=pricing.rental_mode,
            start_time=pricing.start_time,
            hours_count=pricing.hours_count,
            without_operator=item_in.without_operator,
            operator_document_url=None,
            operator_document_status=doc_status,
            price_per_shift_snapshot=pricing.price_per_shift,
            price_per_hour_snapshot=(
                pricing.price_per_hour
                if pricing.rental_mode == RentalMode.HOURLY
                else None
            ),
            hours_cost=round(pricing.hours_cost * requested_quantity, 2),
            delivery_price_snapshot=pricing.delivery_price,
            delivery_type_snapshot=equipment.delivery_type,
            total_item_price=round(pricing.item_total * requested_quantity, 2)
        )
        order_items.append(order_item)

        total_shifts_cost += pricing.shifts_cost * requested_quantity
        total_hourly_cost += pricing.hours_cost * requested_quantity
        total_delivery_cost += pricing.delivery_price * requested_quantity

    total_cost = round(total_shifts_cost + total_hourly_cost + total_delivery_cost, 2)

    # Если требуется проверка документов, устанавливаем начальный статус UNDER_REVIEW, иначе PENDING
    initial_status = OrderStatus.UNDER_REVIEW if requires_docs_review else OrderStatus.PENDING

    order = Order(
        order_number=generate_order_number(),
        user_id=current_user.id,
        status=initial_status,
        site_address=order_in.site_address,
        contact_name=order_in.contact_name,
        contact_phone=order_in.contact_phone,
        delivery_datetime=order_in.delivery_datetime,
        customer_notes=order_in.customer_notes,
        total_shifts_cost=round(total_shifts_cost, 2),
        total_hourly_cost=round(total_hourly_cost, 2),
        total_delivery_cost=round(total_delivery_cost, 2),
        total_cost=total_cost,
        customer_type_snapshot=current_user.customer_type,
        items=order_items
    )

    db.add(order)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if is_booking_integrity_error(exc):
            raise booking_conflict(
                "Не удалось оформить заказ: обнаружен конфликт бронирования. "
                "Обновите доступность техники и повторите попытку."
            ) from exc
        raise
    await db.refresh(order)

    # Загружаем заказ с позициями и техникой
    load_query = (
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment),
            selectinload(Order.user)
        )
        .where(Order.id == order.id)
    )
    result = await db.execute(load_query)
    return result.scalar_one()


@router.get("", response_model=OrderListResponse, summary="Получить список заявок (своих для клиента, всех для персонала)")
async def list_orders(
    status: Optional[OrderStatus] = Query(None, description="Фильтр по статусу заявки"),
    search: Optional[str] = Query(None, description="Поиск по номеру заказа, адресу или контактному лицу"),
    page: int = Query(1, ge=1, description="Номер страницы"),
    page_size: int = Query(50, ge=1, le=100, description="Количество элементов на странице (по умолчанию 50, максимум 100)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Список заявок на аренду.
    Клиент видит исключительно свои заказы. Менеджеры и администраторы видят все заказы парка.
    """
    conditions = []

    # Разграничение доступа: клиенты видят только свои заказы
    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER):
        conditions.append(Order.user_id == current_user.id)

    if status is not None:
        conditions.append(Order.status == status)

    if search:
        search_pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                Order.order_number.ilike(search_pattern),
                Order.site_address.ilike(search_pattern),
                Order.contact_name.ilike(search_pattern),
                Order.contact_phone.ilike(search_pattern)
            )
        )

    # Подсчет количества
    count_query = select(func.count(Order.id)).where(*conditions) if conditions else select(func.count(Order.id))
    total_res = await db.execute(count_query)
    total = total_res.scalar_one() or 0

    # Выборка заказов
    query = (
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment),
            selectinload(Order.user)
        )
        .order_by(Order.created_at.desc())
    )
    if conditions:
        query = query.where(*conditions)

    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    result = await db.execute(query)
    items = result.scalars().all()
    pages = max(1, math.ceil(total / page_size))

    return OrderListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.get("/{order_id}", response_model=OrderResponse, summary="Получить детальную информацию о заказе")
async def get_order(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Получить полную карточку заказа с составом позиций, тарифами и статусами документов.
    """
    query = (
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment),
            selectinload(Order.user)
        )
        .where(Order.id == order_id)
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    # Проверка доступа клиента
    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER) and order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="У вас нет доступа к просмотру данного заказа"
        )

    return order


@router.post("/{order_id}/items/{item_id}/document", response_model=OrderResponse, summary="Загрузить квалификационный документ к позиции заказа")
async def upload_item_document(
    order_id: int,
    item_id: int,
    file: UploadFile = File(..., description="Файл удостоверения машиниста/тракториста (.pdf, .jpg, .png, .webp)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Загрузка квалификационного удостоверения для конкретной единицы техники в заказе (аренда без машиниста).
    Доступно владельцу заказа либо сотрудникам компании.
    """
    query = use_row_lock(
        db,
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment),
            selectinload(Order.user)
        )
        .where(Order.id == order_id),
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER) and order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Недостаточно прав для изменения данного заказа"
        )

    # Поиск позиции
    item = next((it for it in order.items if it.id == item_id), None)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Позиция заказа с id={item_id} не найдена в заказе #{order.order_number}"
        )

    if not item.without_operator:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Для данной позиции оператор предоставляется компанией, загрузка удостоверения не требуется"
        )

    # Защита жизненного цикла: замена прав запрещена после подтверждения заказа
    if order.status not in (OrderStatus.PENDING, OrderStatus.UNDER_REVIEW):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Загрузка удостоверения невозможна для заказа в статусе {order.status.value}. Изменение документов разрешено только до подтверждения заявки."
        )

    # Проверка расширения
    filename = file.filename or "license.pdf"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_DOC_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Недопустимый формат файла '{ext}'. Разрешены: {', '.join(sorted(ALLOWED_DOC_EXTENSIONS))}"
        )

    # Читаем потоком и обрываем загрузку сразу после превышения лимита,
    # не держа в памяти файл произвольного размера.
    contents = bytearray()
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        contents.extend(chunk)
        if len(contents) > MAX_DOC_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Размер файла превышает {MAX_DOC_SIZE_BYTES // (1024*1024)} МБ"
            )
    contents = bytes(contents)

    if not has_valid_document_signature(contents, ext):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Содержимое файла не соответствует заявленному формату документа (неверная сигнатура/MIME-тип)"
        )

    # Сохранение документа (имя файла очищается от пути — защита от traversal)
    upload_dir = DOCUMENTS_DIR
    os.makedirs(upload_dir, exist_ok=True)

    safe_name = safe_upload_filename(filename)
    unique_filename = f"{uuid.uuid4().hex}_{safe_name}"
    file_path = os.path.join(upload_dir, unique_filename)
    with open(file_path, "wb") as f:
        f.write(contents)

    rel_url = f"/static/uploads/documents/{unique_filename}"
    item.operator_document_url = rel_url
    item.operator_document_status = DocumentStatus.PENDING_REVIEW

    # Переводим заявку на статус UNDER_REVIEW для рассмотрения менеджером
    previous_status = order.status
    if order.status == OrderStatus.PENDING:
        order.status = OrderStatus.UNDER_REVIEW

    await db.commit()
    await db.refresh(order)
    if order.status != previous_status:
        await send_order_status_notification(order, previous_status)

    # Повторная загрузка с relations
    res = await db.execute(query)
    return res.scalar_one()


@router.patch("/{order_id}/items/{item_id}/verify-document", response_model=OrderResponse, summary="Проверить и подтвердить/отклонить документ позиции (сотрудник)")
async def verify_item_document(
    order_id: int,
    item_id: int,
    verify_in: ItemDocumentVerify,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Верификация квалификационного удостоверения сотрудником (ADMIN или MANAGER).
    Устанавливает статус документа VERIFIED или REJECTED.
    """
    query = use_row_lock(
        db,
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment),
            selectinload(Order.user)
        )
        .where(Order.id == order_id),
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    # Защита жизненного цикла: после согласования документ заморожен.
    if order.status not in (OrderStatus.PENDING, OrderStatus.UNDER_REVIEW):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Проверка удостоверения недоступна для заказа в статусе {order.status.value}. "
                "Изменение документов разрешено только до подтверждения заявки."
            )
        )

    item = next((it for it in order.items if it.id == item_id), None)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Позиция заказа с id={item_id} не найдена"
        )

    if not item.without_operator:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Для позиции с штатным оператором проверка удостоверения не требуется"
        )

    if not item.operator_document_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Сначала загрузите скан удостоверения, затем подтверждайте или отклоняйте его"
        )

    item.operator_document_status = verify_in.operator_document_status
    review_notes = (verify_in.manager_notes or "").strip()
    if review_notes:
        existing_notes = order.manager_notes or ""
        order.manager_notes = f"{existing_notes}\n[Проверка документов позиции #{item.id}]: {review_notes}".strip()

    await db.commit()
    await db.refresh(order)

    res = await db.execute(query)
    return res.scalar_one()


@router.patch("/{order_id}/status", response_model=OrderResponse, summary="Изменить статус заявки (сотрудник)")
async def update_order_status(
    order_id: int,
    status_in: OrderStatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Перевод статуса заказа (PENDING -> APPROVED -> IN_PROGRESS -> COMPLETED или REJECTED).
    При попытке одобрения (APPROVED) проверяется подтверждение всех необходимых документов
    и повторно валидируется отсутствие конфликтов по датам.
    """
    # H-4: блокируем строку заказа, чтобы cancel/approve не перезаписывали
    # статус друг друга (last-write-wins).
    query = use_row_lock(
        db,
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment),
            selectinload(Order.user)
        )
        .where(Order.id == order_id),
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    # P0-7: проверка допустимости перехода статусов (конечный автомат)
    allowed = ALLOWED_TRANSITIONS.get(order.status, set())
    if status_in.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Недопустимый переход статуса: '{order.status.value}' → '{status_in.status.value}'. "
                f"Допустимые переходы из '{order.status.value}': "
                f"{', '.join(sorted(s.value for s in allowed)) if allowed else 'нет (финальный статус)'}"
            )
        )

    # При отклонении требуем указание причины (не только пробелы)
    if status_in.status == OrderStatus.REJECTED and not (status_in.manager_notes or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="При отклонении заявки необходимо указать причину отказа в manager_notes"
        )

    # Нельзя начать аренду, если техника уже на ТО или снята с аренды.
    if status_in.status == OrderStatus.IN_PROGRESS:
        equipment_ids = sorted({item.equipment_id for item in order.items})
        await lock_equipment_rows(db, equipment_ids)
        eq_res = await db.execute(
            select(Equipment)
            .where(Equipment.id.in_(equipment_ids))
            .execution_options(populate_existing=True)
        )
        equipment_map = {eq.id: eq for eq in eq_res.scalars().all()}
        unavailable = [
            eq.name
            for eq in equipment_map.values()
            if eq.status in (EquipmentStatus.MAINTENANCE, EquipmentStatus.ARCHIVED)
        ]
        if unavailable:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Невозможно начать аренду: техника "
                    + ", ".join(f"'{name}'" for name in unavailable)
                    + " находится на ТО или снята с аренды"
                ),
            )

    # Проверки при одобрении заказа
    if status_in.status == OrderStatus.APPROVED:
        # 0. M-1: позиции одного заказа не должны занимать пересекающиеся слоты
        self_overlap_id = find_overlapping_equipment_id(order.items)
        if self_overlap_id is not None:
            raise booking_conflict(
                "Невозможно одобрить заказ: одна и та же техника указана "
                "в нескольких позициях на пересекающиеся даты или время",
                equipment_id=self_overlap_id,
                conflict_order_id=order.id,
            )

        # 1. Проверяем документы по всем позициям без оператора
        for item in order.items:
            if item.without_operator:
                if item.operator_document_status != DocumentStatus.VERIFIED:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Невозможно одобрить заказ: удостоверение для позиции '{item.equipment.name}' "
                            f"не подтверждено (текущий статус документа: {item.operator_document_status.value})"
                        )
                    )

        # 2. P0-5: блокируем строки техники и повторно проверяем пересечения дат
        #    с учётом количества свободных единиц.
        equipment_ids = sorted({item.equipment_id for item in order.items})
        await lock_equipment_rows(db, equipment_ids)
        eq_res = await db.execute(
            select(Equipment)
            .where(Equipment.id.in_(equipment_ids))
            .execution_options(populate_existing=True)
        )
        equipment_map = {eq.id: eq for eq in eq_res.scalars().all()}
        for item in order.items:
            equipment = equipment_map.get(item.equipment_id)
            units_count = max(1, int(equipment.units_count or 1)) if equipment else 1
            booked_units, conflict = await booked_units_for_slot(
                db,
                item.equipment_id,
                slot_from_item(item),
                exclude_order_id=order.id,
            )
            available_units = max(0, units_count - booked_units)
            requested_quantity = max(1, int(item.quantity or 1))
            if requested_quantity > available_units:
                equipment_name = (
                    equipment.name if equipment is not None else item.equipment.name
                )
                raise booking_conflict(
                    f"Конфликт бронирования: машина '{equipment_name}' уже занята. "
                    f"Свободно {available_units} из {units_count} ед., "
                    f"в заявке требуется {requested_quantity}."
                    + (f" Конфликт с заказом #{conflict}." if conflict else ""),
                    equipment_id=item.equipment_id,
                    conflict_order_id=conflict,
                )

    previous_status = order.status
    order.status = status_in.status
    if status_in.manager_notes:
        order.manager_notes = status_in.manager_notes.strip()

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if is_booking_integrity_error(exc):
            raise booking_conflict(
                "Не удалось изменить статус: обнаружен конфликт бронирования. "
                "Обновите доступность техники и повторите попытку."
            ) from exc
        raise
    await db.refresh(order)
    await send_order_status_notification(order, previous_status)

    res = await db.execute(query)
    return res.scalar_one()


@router.post("/{order_id}/cancel", response_model=OrderResponse, summary="Отменить заявку клиентом")
async def cancel_order(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Отмена заявки заказчиком.
    - PENDING / UNDER_REVIEW: отмена всегда.
    - APPROVED: клиент может отменить только не позднее чем за 24 часа до подачи техники;
      сотрудники (ADMIN/MANAGER) могут отменить в любое время.
    - IN_PROGRESS / COMPLETED / REJECTED / CANCELLED: отмена запрещена.
    """
    # H-4: блокируем строку заказа на время проверки статуса и правила 24 ч.
    query = use_row_lock(
        db,
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment),
            selectinload(Order.user)
        )
        .where(Order.id == order_id),
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    is_staff = current_user.role in (UserRole.ADMIN, UserRole.MANAGER)
    if not is_staff and order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="У вас нет прав для отмены этого заказа"
        )

    if order.status in (OrderStatus.PENDING, OrderStatus.UNDER_REVIEW):
        pass
    elif order.status == OrderStatus.APPROVED:
        # P0-8: правило «не менее 24 часов до подачи» — на сервере
        if not is_staff:
            delivery_at = get_delivery_datetime_utc(order)
            if delivery_at is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Невозможно определить дату подачи техники. Для отмены свяжитесь с диспетчером."
                )
            remaining = delivery_at - datetime.now(timezone.utc)
            if remaining.total_seconds() < 24 * 60 * 60:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Отмена заказа менее чем за 24 часа до подачи техники невозможна. "
                        "Свяжитесь с диспетчером."
                    )
                )
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Невозможно отменить заказ в статусе '{order.status.value}'. "
                "Для отмены свяжитесь с диспетчером."
            )
        )

    previous_status = order.status
    order.status = OrderStatus.CANCELLED
    await db.commit()
    await db.refresh(order)
    await send_order_status_notification(order, previous_status)

    res = await db.execute(query)
    return res.scalar_one()


def get_generated_docs_dir() -> str:
    """Возвращает абсолютный путь к директории хранения сгенерированных PDF-документов."""
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.."))
    docs_dir = os.path.join(backend_dir, "static", "uploads", "generated_docs")
    os.makedirs(docs_dir, exist_ok=True)
    return docs_dir


@router.get("/{order_id}/document-data", response_model=OrderResponse, summary="Получить данные заказа для подготовки и редактирования документов (окно менеджера)")
async def get_order_document_data(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Получение всех юридических реквизитов, данных договора и счетов заказа для окна менеджера.
    Доступно сотрудникам (ADMIN, MANAGER).
    """
    query = (
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment).joinedload(Equipment.category),
            selectinload(Order.invoices),
            selectinload(Order.user)
        )
        .where(Order.id == order_id)
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )
    return order


@router.patch("/{order_id}/document-data", response_model=OrderResponse, summary="Редактировать юридические реквизиты и параметры заказа (окно менеджера)")
async def update_order_document_data(
    order_id: int,
    doc_in: OrderDocumentDataUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Внесение правок в реквизиты сторон, контактные лица на объекте и параметры договора перед генерацией PDF.
    Доступно сотрудникам (ADMIN, MANAGER).
    """
    # H-4: сериализуем изменение реквизитов с другими операциями по заказу.
    query = use_row_lock(
        db,
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment).joinedload(Equipment.category),
            selectinload(Order.invoices),
            selectinload(Order.user)
        )
        .where(Order.id == order_id),
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    # Защита жизненного цикла: запрет генерации документов для отмененных/отклоненных заявок
    if order.status in (OrderStatus.CANCELLED, OrderStatus.REJECTED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Невозможно сгенерировать документы для заказа в статусе {order.status.value}"
        )

    update_data = doc_in.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        setattr(order, field, val)

    await db.commit()
    await db.refresh(order)

    res = await db.execute(query)
    return res.scalar_one()


@router.post("/{order_id}/generate-documents", response_model=OrderResponse, summary="Сгенерировать официальный пакет документов (Договор, Акты, Счёт-фактура в PDF)")
async def generate_order_documents(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Генерация полного пакета юридических и первичных бухгалтерских документов (PDF):
    1. Договор аренды строительной спецтехники (по ГК РБ и СТБ 6.38-2016).
    2. Акты приёма-передачи спецтехники на объекте для каждой единицы техники.
    3. Счёт-фактура на оплату аренды с реквизитами ЗАО «Альфа-Банк» и созданием Invoice в статусе ISSUED.
    Доступно менеджерам и администраторам.
    """
    # H-4: блокируем заказ, чтобы не создать дубли документов/счетов.
    query = use_row_lock(
        db,
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment).joinedload(Equipment.category),
            selectinload(Order.invoices),
            selectinload(Order.user)
        )
        .where(Order.id == order_id),
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    # Защита жизненного цикла: запрет генерации документов для отмененных/отклоненных заявок
    if order.status in (OrderStatus.CANCELLED, OrderStatus.REJECTED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Невозможно сгенерировать документы для заказа в статусе {order.status.value}"
        )

    docs_dir = get_generated_docs_dir()

    # 1. Заполняем номер и дату договора, если не заданы
    if not order.contract_number:
        order.contract_number = f"АР-{order.order_number}"
    if not order.contract_date:
        order.contract_date = date.today()

    # 2. Генерация Договора аренды
    contract_filename = f"contract_{order.order_number}.pdf"
    contract_path = os.path.join(docs_dir, contract_filename)
    await run_in_threadpool(generate_contract_pdf, order, contract_path)
    order.contract_pdf_url = f"/static/uploads/generated_docs/{contract_filename}"

    # 3. Генерация Актов приёма-передачи по каждой единице техники
    first_act_url = None
    for item in order.items:
        act_filename = f"act_{order.order_number}_{item.id}.pdf"
        act_path = os.path.join(docs_dir, act_filename)
        await run_in_threadpool(generate_handover_act_pdf, order, item, act_path)
        act_url = f"/static/uploads/generated_docs/{act_filename}"
        item.handover_act_pdf_url = act_url
        if not first_act_url:
            first_act_url = act_url

    order.handover_act_pdf_url = first_act_url

    # 4. Создание или обновление Invoice
    invoice_query = (
        select(Invoice)
        .where(Invoice.order_id == order.id, Invoice.status != InvoiceStatus.CANCELLED)
        .order_by(Invoice.created_at.desc())
    )
    inv_res = await db.execute(invoice_query)
    invoice = inv_res.scalar_one_or_none()

    total_amount = float(order.total_cost)
    vat_amt = round(total_amount * 20 / 120, 2)
    no_vat_amt = round(total_amount - vat_amt, 2)

    if not invoice:
        # Избегаем коллизии уникального invoice_number при перевыпуске счёта после отмены (Defect 2)
        all_inv_res = await db.execute(select(Invoice.invoice_number).where(Invoice.order_id == order.id))
        existing_numbers = set(all_inv_res.scalars().all())

        base_num = f"INV-{order.order_number}"
        inv_num = base_num
        counter = 2
        while inv_num in existing_numbers:
            inv_num = f"{base_num}-{counter}"
            counter += 1

        invoice = Invoice(
            order_id=order.id,
            invoice_number=inv_num,
            amount=total_amount,
            vat_amount=vat_amt,
            amount_without_vat=no_vat_amt,
            status=InvoiceStatus.ISSUED
        )
        db.add(invoice)
        await db.flush()
    else:
        if invoice.status != InvoiceStatus.PAID:
            invoice.amount = total_amount
            invoice.vat_amount = vat_amt
            invoice.amount_without_vat = no_vat_amt

    # 5. Генерация PDF счёта
    invoice_filename = f"invoice_{invoice.invoice_number}.pdf"
    invoice_path = os.path.join(docs_dir, invoice_filename)
    await run_in_threadpool(generate_invoice_pdf, order, invoice, invoice_path)
    invoice.pdf_url = f"/static/uploads/generated_docs/{invoice_filename}"
    order.invoice_pdf_url = invoice.pdf_url

    await db.commit()
    await db.refresh(order)

    res = await db.execute(query)
    return res.scalar_one()


@router.patch("/{order_id}/items/{item_id}/inspection", response_model=OrderResponse, summary="Зафиксировать показания инструментального контроля на объекте (моточасы, топливо, дефекты)")
async def update_item_inspection(
    order_id: int,
    item_id: int,
    inspection_in: OrderItemInspectionUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Фиксация показаний счетчика моточасов, уровня дизтоплива и дефектов
    при передаче техники на строительном объекте либо возврате.
    Автоматически перегенерирует Акт приёма-передачи с актуальными замерами.
    """
    # H-4: сериализуем изменения осмотра с другими операциями по заказу.
    query = use_row_lock(
        db,
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment).joinedload(Equipment.category),
            selectinload(Order.invoices),
            selectinload(Order.user)
        )
        .where(Order.id == order_id),
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    # Защита жизненного цикла: после завершения/отмены акт не переписываем.
    if order.status in (OrderStatus.CANCELLED, OrderStatus.REJECTED, OrderStatus.COMPLETED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Невозможно изменить показания акта для заказа в статусе {order.status.value}"
        )

    item = next((it for it in order.items if it.id == item_id), None)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Позиция заказа с id={item_id} не найдена в заказе #{order.order_number}"
        )

    update_data = inspection_in.model_dump(exclude_unset=True)
    update_data = {key: value for key, value in update_data.items() if value is not None}

    start_fields = {"start_hour_meter", "start_fuel_liters"}
    end_fields = {"end_hour_meter", "end_fuel_liters"}
    has_start = bool(start_fields & update_data.keys())
    has_end = bool(end_fields & update_data.keys())

    # Стартовые замеры фиксируются только до начала аренды (после проверки
    # документов и до выезда на объект). На PENDING/IN_PROGRESS и в финальных
    # статусах они уже не имеют смысла.
    if has_start and order.status not in (OrderStatus.UNDER_REVIEW, OrderStatus.APPROVED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Стартовые показания можно зафиксировать только в статусах "
                "UNDER_REVIEW или APPROVED"
            ),
        )

    # Замеры возврата принимаются только когда техника уже на объекте.
    if has_end and order.status != OrderStatus.IN_PROGRESS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Показания при возврате можно зафиксировать только для заказа в статусе IN_PROGRESS",
        )

    for field, val in update_data.items():
        setattr(item, field, val)

    # Акт приёма-передачи содержит стартовые замеры: перегенерируем его только
    # при изменении стартовых полей. Замеры возврата хранятся в БД и в акт не идут.
    if has_start:
        docs_dir = get_generated_docs_dir()
        act_filename = f"act_{order.order_number}_{item.id}.pdf"
        act_path = os.path.join(docs_dir, act_filename)
        await run_in_threadpool(generate_handover_act_pdf, order, item, act_path)
        item.handover_act_pdf_url = f"/static/uploads/generated_docs/{act_filename}"

    await db.commit()
    await db.refresh(order)

    res = await db.execute(query)
    return res.scalar_one()


@router.get("/{order_id}/download/{doc_type}", summary="Скачать сгенерированный официальный документ в PDF")
async def download_order_document(
    order_id: int,
    doc_type: str,
    item_id: Optional[int] = Query(None, description="ID единицы техники (для акта приёма-передачи act_handover)"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Скачивание сгенерированного документа:
    - doc_type: contract (Договор), act_handover (Акт приёма-передачи), invoice (Счёт-фактура),
      offer (Оферта для физлица), receipt (Чек о предоплате для физлица).
    Доступно только авторизованному владельцу заказа (клиенту) либо сотрудникам (ADMIN, MANAGER).
    JWT передаётся исключительно в заголовке Authorization: Bearer (query-параметр token удалён, P0-2).
    """
    valid_doc_types = {"contract", "act_handover", "invoice", "offer", "receipt"}
    if doc_type not in valid_doc_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Недопустимый тип документа '{doc_type}'. Допустимые: {', '.join(sorted(valid_doc_types))}"
        )

    query = (
        select(Order)
        .options(
            selectinload(Order.items).joinedload(OrderItem.equipment),
            selectinload(Order.invoices),
            selectinload(Order.user)
        )
        .where(Order.id == order_id)
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER) and order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="У вас нет прав для скачивания документов по данному заказу"
        )

    # Оферта и чек — только для заказов физических лиц (без УНП и закрывающих документов).
    if doc_type in ("offer", "receipt"):
        if order.customer_type_snapshot != CustomerType.INDIVIDUAL:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Оферта и чек доступны только для заказов физического лица"
            )

        docs_dir = get_generated_docs_dir()
        filename = f"{doc_type}_{order.order_number}.pdf"
        file_path = os.path.join(docs_dir, filename)
        generator = generate_offer_pdf if doc_type == "offer" else generate_receipt_pdf
        await run_in_threadpool(generator, order, file_path)
        return FileResponse(
            path=file_path,
            media_type="application/pdf",
            filename=filename
        )

    rel_url = None
    if doc_type == "contract":
        rel_url = order.contract_pdf_url
    elif doc_type == "invoice":
        rel_url = order.invoice_pdf_url
    elif doc_type == "act_handover":
        if item_id:
            it = next((i for i in order.items if i.id == item_id), None)
            if not it:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Позиция заказа с id={item_id} не найдена"
                )
            rel_url = it.handover_act_pdf_url
        else:
            rel_url = order.handover_act_pdf_url
    else:
        rel_url = getattr(order, f"{doc_type}_pdf_url", None)

    if not rel_url:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Документ '{doc_type}' ещё не был сгенерирован для данного заказа"
        )

    # P1-7: защита от path traversal — отдаём только файлы из каталога generated_docs.
    # Path.resolve() раскрывает symlink-и и нормализует путь.
    norm_rel = rel_url.lstrip("/").replace("/", os.sep)
    file_path = (Path(BACKEND_DIR) / norm_rel).resolve()
    docs_dir = Path(get_generated_docs_dir()).resolve()
    if not file_path.is_relative_to(docs_dir):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Недопустимый путь к файлу документа"
        )

    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Файл документа не найден на диске сервера: {file_path.name}"
        )

    return FileResponse(
        path=str(file_path),
        media_type="application/pdf",
        filename=file_path.name
    )


@router.get("/{order_id}/items/{item_id}/document", summary="Скачать удостоверение машиниста (защищённо)")
async def download_item_document(
    order_id: int,
    item_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Защищённая выдача загруженного удостоверения машиниста.
    Доступна владельцу заказа и сотрудникам (ADMIN/MANAGER). Прямая раздача
    каталога /static/uploads/documents закрыта (H-5).
    """
    query = (
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id)
    )
    result = await db.execute(query)
    order = result.scalar_one_or_none()

    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Заказ с id={order_id} не найден"
        )

    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER) and order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="У вас нет прав для скачивания документов по данному заказу"
        )

    item = next((it for it in order.items if it.id == item_id), None)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Позиция заказа с id={item_id} не найдена"
        )

    if not item.operator_document_url:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Удостоверение машиниста для данной позиции ещё не загружено"
        )

    filename = Path(item.operator_document_url.replace("\\", "/")).name
    docs_dir = Path(DOCUMENTS_DIR).resolve()
    file_path = (docs_dir / filename).resolve()
    if not file_path.is_relative_to(docs_dir):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Недопустимый путь к файлу документа"
        )
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Файл удостоверения не найден на диске сервера"
        )

    media_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
    return FileResponse(path=str(file_path), media_type=media_type, filename=filename)

