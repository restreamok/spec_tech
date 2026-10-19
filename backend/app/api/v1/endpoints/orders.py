from datetime import date, datetime
import math
import os
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_active_user, get_current_user_flexible, get_db, require_staff
from app.models.equipment import Equipment, EquipmentStatus
from app.models.invoice import Invoice, InvoiceStatus
from app.models.order import DocumentStatus, Order, OrderItem, OrderStatus
from app.models.user import User, UserRole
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
)

router = APIRouter()

PAGE_SIZE = 10
ALLOWED_DOC_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
MAX_DOC_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


def generate_order_number() -> str:
    """Генерация читаемого уникального номера заказа: ORD-YYYYMMDD-XXXX."""
    today_str = datetime.now().strftime("%Y%m%d")
    unique_suffix = uuid.uuid4().hex[:6].upper()
    return f"ORD-{today_str}-{unique_suffix}"


async def check_dates_overlap(
    db: AsyncSession,
    equipment_id: int,
    start_date: date,
    end_date: date,
    exclude_order_id: Optional[int] = None
) -> Optional[int]:
    """
    Проверяет, не занята ли данная техника в одобренных или активных заказах
    на пересекающиеся даты. Возвращает order_id конфликтующего заказа или None.
    """
    query = (
        select(OrderItem.order_id)
        .join(Order, OrderItem.order_id == Order.id)
        .where(
            OrderItem.equipment_id == equipment_id,
            Order.status.in_([OrderStatus.APPROVED, OrderStatus.IN_PROGRESS]),
            OrderItem.start_date <= end_date,
            OrderItem.end_date >= start_date
        )
    )
    if exclude_order_id:
        query = query.where(Order.id != exclude_order_id)

    res = await db.execute(query.limit(1))
    return res.scalar_one_or_none()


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

        shifts_count = (item.end_date - item.start_date).days + 1
        shifts_cost = round(float(equipment.price_per_shift) * shifts_count, 2)
        delivery_cost = round(float(equipment.delivery_price), 2)
        item_total = round(shifts_cost + delivery_cost, 2)

        requires_doc = bool(item.without_operator and equipment.allow_without_operator)
        if requires_doc:
            has_docs_needed = True

        items_calc.append(
            CostItemCalculation(
                equipment_id=equipment.id,
                equipment_name=equipment.name,
                start_date=item.start_date,
                end_date=item.end_date,
                shifts_count=shifts_count,
                price_per_shift=float(equipment.price_per_shift),
                shifts_cost=shifts_cost,
                delivery_type=equipment.delivery_type,
                delivery_price=delivery_cost,
                item_total=item_total,
                allow_without_operator=equipment.allow_without_operator,
                without_operator=item.without_operator,
                operator_required_doc=equipment.operator_required_doc,
                requires_document=requires_doc
            )
        )

        total_shifts_cost += shifts_cost
        total_delivery_cost += delivery_cost

    total_cost = round(total_shifts_cost + total_delivery_cost, 2)

    return CostCalculationResponse(
        items=items_calc,
        total_shifts_cost=round(total_shifts_cost, 2),
        total_delivery_cost=round(total_delivery_cost, 2),
        total_cost=total_cost,
        requires_documents=has_docs_needed
    )


@router.get("/check-availability", summary="Проверить доступность спецтехники на выбранные даты")
async def check_availability(
    equipment_id: int = Query(..., ge=1, description="ID единицы техники"),
    start_date: date = Query(..., description="Дата начала аренды (ГГГГ-ММ-ДД)"),
    end_date: date = Query(..., description="Дата окончания аренды (ГГГГ-ММ-ДД)"),
    db: AsyncSession = Depends(get_db)
):
    """
    Проверяет, свободна ли спецтехника на указанный интервал дат.
    Возвращает статус доступности и ID конфликтующего заказа (при наличии).
    """
    if end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Дата окончания аренды не может предшествовать дате начала"
        )

    eq_res = await db.execute(select(Equipment).where(Equipment.id == equipment_id))
    eq = eq_res.scalar_one_or_none()
    if not eq or eq.status == EquipmentStatus.ARCHIVED:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Единица техники с id={equipment_id} не найдена в каталоге"
        )

    if eq.status == EquipmentStatus.MAINTENANCE:
        return {
            "available": False,
            "equipment_id": equipment_id,
            "start_date": start_date,
            "end_date": end_date,
            "conflict_order_id": None,
            "reason": "Техника находится на техническом обслуживании (ТО)"
        }

    conflict = await check_dates_overlap(db, equipment_id, start_date, end_date)
    return {
        "available": conflict is None,
        "equipment_id": equipment_id,
        "start_date": start_date,
        "end_date": end_date,
        "conflict_order_id": conflict,
        "reason": f"Конфликт бронирования с заказом #{conflict}" if conflict else None
    }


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
    order_items: List[OrderItem] = []
    total_shifts_cost = 0.0
    total_delivery_cost = 0.0
    requires_docs_review = False

    # Проверяем каждую позицию в корзине
    for item_in in order_in.items:
        # Извлекаем технику
        query = select(Equipment).where(Equipment.id == item_in.equipment_id)
        res = await db.execute(query)
        equipment = res.scalar_one_or_none()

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

        # Проверка пересечения дат (коллизии бронирования)
        conflict_id = await check_dates_overlap(db, equipment.id, item_in.start_date, item_in.end_date)
        if conflict_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Техника '{equipment.name}' уже забронирована на выбранные даты (с {item_in.start_date} по {item_in.end_date})"
            )

        shifts_count = (item_in.end_date - item_in.start_date).days + 1
        price_per_shift = float(equipment.price_per_shift)
        delivery_price = float(equipment.delivery_price)
        shifts_cost = round(price_per_shift * shifts_count, 2)
        total_item_price = round(shifts_cost + delivery_price, 2)

        doc_status = (
            DocumentStatus.PENDING_REVIEW if item_in.without_operator else DocumentStatus.NOT_REQUIRED
        )
        if item_in.without_operator:
            requires_docs_review = True

        order_item = OrderItem(
            equipment_id=equipment.id,
            start_date=item_in.start_date,
            end_date=item_in.end_date,
            shifts_count=shifts_count,
            without_operator=item_in.without_operator,
            operator_document_url=None,
            operator_document_status=doc_status,
            price_per_shift_snapshot=price_per_shift,
            delivery_price_snapshot=delivery_price,
            delivery_type_snapshot=equipment.delivery_type,
            total_item_price=total_item_price
        )
        order_items.append(order_item)

        total_shifts_cost += shifts_cost
        total_delivery_cost += delivery_price

    total_cost = round(total_shifts_cost + total_delivery_cost, 2)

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
        total_delivery_cost=round(total_delivery_cost, 2),
        total_cost=total_cost,
        items=order_items
    )

    db.add(order)
    await db.commit()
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
    page: int = Query(1, ge=1, description="Номер страницы (по 10 на страницу)"),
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

    offset = (page - 1) * PAGE_SIZE
    query = query.offset(offset).limit(PAGE_SIZE)

    result = await db.execute(query)
    items = result.scalars().all()
    pages = max(1, math.ceil(total / PAGE_SIZE))

    return OrderListResponse(
        items=items,
        total=total,
        page=page,
        page_size=PAGE_SIZE,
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

    # Проверка расширения
    filename = file.filename or "license.pdf"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_DOC_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Недопустимый формат файла '{ext}'. Разрешены: {', '.join(sorted(ALLOWED_DOC_EXTENSIONS))}"
        )

    contents = await file.read()
    if len(contents) > MAX_DOC_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Размер файла превышает {MAX_DOC_SIZE_BYTES // (1024*1024)} МБ"
        )

    # Сохранение документа
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.."))
    upload_dir = os.path.join(backend_dir, "static", "uploads", "documents")
    os.makedirs(upload_dir, exist_ok=True)

    unique_filename = f"{uuid.uuid4().hex}_{filename}"
    file_path = os.path.join(upload_dir, unique_filename)
    with open(file_path, "wb") as f:
        f.write(contents)

    rel_url = f"/static/uploads/documents/{unique_filename}"
    item.operator_document_url = rel_url
    item.operator_document_status = DocumentStatus.PENDING_REVIEW

    # Переводим заявку на статус UNDER_REVIEW для рассмотрения менеджером
    if order.status == OrderStatus.PENDING:
        order.status = OrderStatus.UNDER_REVIEW

    await db.commit()
    await db.refresh(order)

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

    item = next((it for it in order.items if it.id == item_id), None)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Позиция заказа с id={item_id} не найдена"
        )

    item.operator_document_status = verify_in.operator_document_status
    if verify_in.manager_notes:
        existing_notes = order.manager_notes or ""
        order.manager_notes = f"{existing_notes}\n[Проверка документов позиции #{item.id}]: {verify_in.manager_notes}".strip()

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

    # Проверки при одобрении заказа
    if status_in.status == OrderStatus.APPROVED:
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

        # 2. Проверяем повторно отсутствие пересечений дат с другими заказами
        for item in order.items:
            conflict = await check_dates_overlap(db, item.equipment_id, item.start_date, item.end_date, exclude_order_id=order.id)
            if conflict:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Конфликт бронирования: машина '{item.equipment.name}' уже занята заказом #{conflict}"
                )

    # При отклонении требуем указание причины
    if status_in.status == OrderStatus.REJECTED and not status_in.manager_notes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="При отклонении заявки необходимо указать причину отказа в manager_notes"
        )

    order.status = status_in.status
    if status_in.manager_notes:
        order.manager_notes = status_in.manager_notes

    await db.commit()
    await db.refresh(order)

    res = await db.execute(query)
    return res.scalar_one()


@router.post("/{order_id}/cancel", response_model=OrderResponse, summary="Отменить заявку клиентом")
async def cancel_order(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    """
    Отмена заявки заказчиком до её подтверждения менеджером.
    Доступна только в статусах PENDING и UNDER_REVIEW.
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

    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER) and order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="У вас нет прав для отмены этого заказа"
        )

    if order.status not in (OrderStatus.PENDING, OrderStatus.UNDER_REVIEW):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Невозможно отменить заказ в статусе '{order.status.value}'. Для отмены свяжитесь с диспетчером."
        )

    order.status = OrderStatus.CANCELLED
    await db.commit()
    await db.refresh(order)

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

    docs_dir = get_generated_docs_dir()

    # 1. Заполняем номер и дату договора, если не заданы
    if not order.contract_number:
        order.contract_number = f"АР-{order.order_number}"
    if not order.contract_date:
        order.contract_date = date.today()

    # 2. Генерация Договора аренды
    contract_filename = f"contract_{order.order_number}.pdf"
    contract_path = os.path.join(docs_dir, contract_filename)
    generate_contract_pdf(order, contract_path)
    order.contract_pdf_url = f"/static/uploads/generated_docs/{contract_filename}"

    # 3. Генерация Актов приёма-передачи по каждой единице техники
    first_act_url = None
    for item in order.items:
        act_filename = f"act_{order.order_number}_{item.id}.pdf"
        act_path = os.path.join(docs_dir, act_filename)
        generate_handover_act_pdf(order, item, act_path)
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
        inv_num = f"INV-{order.order_number}"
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
        invoice.amount = total_amount
        invoice.vat_amount = vat_amt
        invoice.amount_without_vat = no_vat_amt

    # 5. Генерация PDF счёта
    invoice_filename = f"invoice_{order.order_number}.pdf"
    invoice_path = os.path.join(docs_dir, invoice_filename)
    generate_invoice_pdf(order, invoice, invoice_path)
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

    item = next((it for it in order.items if it.id == item_id), None)
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Позиция заказа с id={item_id} не найдена в заказе #{order.order_number}"
        )

    update_data = inspection_in.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        setattr(item, field, val)

    # Если уже был сгенерирован акт приёма-передачи, перегенерируем его с новыми замерами
    docs_dir = get_generated_docs_dir()
    act_filename = f"act_{order.order_number}_{item.id}.pdf"
    act_path = os.path.join(docs_dir, act_filename)
    generate_handover_act_pdf(order, item, act_path)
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
    token: Optional[str] = Query(None, description="Токен доступа для прямой ссылки в браузере"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_flexible)
):
    """
    Скачивание сгенерированного документа:
    - doc_type: contract (Договор), act_handover (Акт приёма-передачи), invoice (Счёт-фактура), return_act, service_act.
    Доступно владельцу заказа (клиенту) либо сотрудникам (ADMIN, MANAGER).
    """
    valid_doc_types = {"contract", "act_handover", "invoice", "return_act", "service_act"}
    if doc_type not in valid_doc_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Недопустимый тип документа '{doc_type}'. Допустимые: {', '.join(sorted(valid_doc_types))}"
        )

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

    if current_user.role not in (UserRole.ADMIN, UserRole.MANAGER) and order.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="У вас нет прав для скачивания документов по данному заказу"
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

    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.."))
    norm_rel = rel_url.lstrip("/").replace("/", os.sep)
    file_path = os.path.join(backend_dir, norm_rel)

    if not os.path.exists(file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Файл документа не найден на диске сервера: {os.path.basename(file_path)}"
        )

    return FileResponse(
        path=file_path,
        media_type="application/pdf",
        filename=os.path.basename(file_path)
    )

