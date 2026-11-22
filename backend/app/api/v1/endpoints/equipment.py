import math
import os
import shutil
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db, require_staff
from app.core.files import safe_upload_filename
from app.models.category import Category
from app.models.equipment import DeliveryType, Equipment, EquipmentStatus
from app.models.order import Order, OrderItem, OrderStatus
from app.models.user import User
from app.schemas.equipment import (
    EquipmentCreate,
    EquipmentListResponse,
    EquipmentResponse,
    EquipmentUpdate,
)

router = APIRouter()

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


def has_valid_image_signature(contents: bytes, ext: str) -> bool:
    """Проверяет сигнатуру файла, а не только расширение (P1-7)."""
    if ext == ".png":
        return contents.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in {".jpg", ".jpeg"}:
        return contents.startswith(b"\xff\xd8\xff")
    if ext == ".webp":
        return len(contents) >= 12 and contents[:4] == b"RIFF" and contents[8:12] == b"WEBP"
    return False


@router.get("", response_model=EquipmentListResponse, summary="Получить каталог спецтехники с фильтрацией и пагинацией")
async def list_equipment(
    category_id: Optional[int] = Query(None, description="Фильтр по ID категории"),
    category_slug: Optional[str] = Query(None, description="Фильтр по символьному slug категории"),
    delivery_type: Optional[DeliveryType] = Query(None, description="Тип доставки (SELF_PROPELLED / LOWBOY_TRAILER)"),
    status: Optional[EquipmentStatus] = Query(None, description="Статус доступности техники"),
    min_price: Optional[float] = Query(None, ge=0, description="Минимальная цена за смену, BYN"),
    max_price: Optional[float] = Query(None, ge=0, description="Максимальная цена за смену, BYN"),
    allow_without_operator: Optional[bool] = Query(None, description="Разрешена ли аренда без машиниста"),
    has_operator: Optional[bool] = Query(None, description="Предоставляется ли оператор"),
    search: Optional[str] = Query(None, description="Поиск по названию или описанию техники"),
    sort_by: str = Query(
        "created_at_desc",
        pattern="^(price_asc|price_desc|name_asc|name_desc|created_at_asc|created_at_desc)$",
        description="Сортировка: price_asc, price_desc, name_asc, name_desc, created_at_asc, created_at_desc"
    ),
    page: int = Query(1, ge=1, description="Номер страницы"),
    page_size: int = Query(10, ge=1, le=100, description="Размер страницы (1..100, по умолчанию 10)"),
    db: AsyncSession = Depends(get_db)
):
    """
    Каталог строительной и специальной техники.
    Поддерживает полнотекстовую фильтрацию, выборку по категории, типу доставки,
    цене за смену, условиям работы оператора и настраиваемую пагинацию.
    """
    conditions = []

    # По умолчанию скрываем архивную технику, если статус не запрошен явно
    if status is not None:
        conditions.append(Equipment.status == status)
    else:
        conditions.append(Equipment.status != EquipmentStatus.ARCHIVED)

    if category_id is not None:
        conditions.append(Equipment.category_id == category_id)

    if category_slug is not None:
        conditions.append(Category.slug == category_slug)

    if delivery_type is not None:
        conditions.append(Equipment.delivery_type == delivery_type)

    if min_price is not None:
        conditions.append(Equipment.price_per_shift >= min_price)

    if max_price is not None:
        conditions.append(Equipment.price_per_shift <= max_price)

    if allow_without_operator is not None:
        conditions.append(Equipment.allow_without_operator == allow_without_operator)

    if has_operator is not None:
        conditions.append(Equipment.has_operator == has_operator)

    if search:
        search_pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                Equipment.name.ilike(search_pattern),
                Equipment.description.ilike(search_pattern)
            )
        )

    # Запрос для подсчета общего количества
    count_query = select(func.count(Equipment.id)).select_from(Equipment)
    if category_slug is not None:
        count_query = count_query.join(Category, Equipment.category_id == Category.id)
    if conditions:
        count_query = count_query.where(*conditions)

    count_result = await db.execute(count_query)
    total = count_result.scalar_one() or 0

    # Основной запрос с сортировкой и пагинацией
    query = (
        select(Equipment)
        .options(selectinload(Equipment.category))
    )
    if category_slug is not None:
        query = query.join(Category, Equipment.category_id == Category.id)
    if conditions:
        query = query.where(*conditions)

    # Сортировка
    if sort_by == "price_asc":
        query = query.order_by(Equipment.price_per_shift.asc())
    elif sort_by == "price_desc":
        query = query.order_by(Equipment.price_per_shift.desc())
    elif sort_by == "name_asc":
        query = query.order_by(Equipment.name.asc())
    elif sort_by == "name_desc":
        query = query.order_by(Equipment.name.desc())
    elif sort_by == "created_at_asc":
        query = query.order_by(Equipment.created_at.asc())
    else:  # created_at_desc
        query = query.order_by(Equipment.created_at.desc())

    # Пагинация
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    result = await db.execute(query)
    items = result.scalars().all()

    pages = max(1, math.ceil(total / page_size))

    return EquipmentListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=pages
    )


@router.get("/{equipment_id}", response_model=EquipmentResponse, summary="Получить детальную информацию о технике")
async def get_equipment(
    equipment_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    Получить полную карточку спецтехники со спецификацией, категорией и галереей фотографий.
    Доступен всем пользователям без авторизации.
    """
    if equipment_id > 2_147_483_647 or equipment_id < 1:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Единица техники с id={equipment_id} не найдена в каталоге"
        )
    query = (
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.id == equipment_id)
    )
    result = await db.execute(query)
    equipment = result.scalar_one_or_none()

    if not equipment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Единица техники с id={equipment_id} не найдена в каталоге"
        )

    return equipment


@router.post("", response_model=EquipmentResponse, status_code=status.HTTP_201_CREATED, summary="Добавить новую спецтехнику в каталог")
async def create_equipment(
    equipment_in: EquipmentCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Добавить новую единицу техники в арендный каталог.
    Требуются права сотрудника (ADMIN или MANAGER).
    """
    # Проверка существования категории
    cat_query = select(Category).where(Category.id == equipment_in.category_id)
    cat_res = await db.execute(cat_query)
    if not cat_res.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Категория с id={equipment_in.category_id} не существует"
        )

    equipment = Equipment(
        category_id=equipment_in.category_id,
        name=equipment_in.name,
        description=equipment_in.description,
        price_per_shift=equipment_in.price_per_shift,
        price_per_hour=equipment_in.price_per_hour,
        overtime_hour_rate=equipment_in.overtime_hour_rate,
        delivery_type=equipment_in.delivery_type,
        delivery_price=equipment_in.delivery_price,
        has_operator=equipment_in.has_operator,
        allow_without_operator=equipment_in.allow_without_operator,
        operator_required_doc=equipment_in.operator_required_doc,
        specifications=equipment_in.specifications,
        status=equipment_in.status,
        units_count=equipment_in.units_count,
        main_image_url=equipment_in.main_image_url,
        images=equipment_in.images
    )
    db.add(equipment)
    await db.commit()
    await db.refresh(equipment)

    # Подгружаем категорию для формирования валидного ответа
    query = (
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.id == equipment.id)
    )
    res = await db.execute(query)
    return res.scalar_one()


@router.put("/{equipment_id}", response_model=EquipmentResponse, summary="Обновить параметры единицы техники")
async def update_equipment(
    equipment_id: int = Path(..., ge=1, le=2_147_483_647, description="ID единицы техники"),
    equipment_in: EquipmentUpdate = ...,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Обновление карточки техники (тарифы, спецификация, условия оператора, статус).
    Требуются права сотрудника (ADMIN или MANAGER).
    """
    query = (
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.id == equipment_id)
    )
    result = await db.execute(query)
    equipment = result.scalar_one_or_none()

    if not equipment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Единица техники с id={equipment_id} не найдена"
        )

    # Если обновляется категория, проверить её существование
    if equipment_in.category_id is not None:
        cat_query = select(Category).where(Category.id == equipment_in.category_id)
        cat_res = await db.execute(cat_query)
        if not cat_res.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Категория с id={equipment_in.category_id} не существует"
            )

    # Перевод в MAINTENANCE через общий CRUD не должен обходить защиту от
    # активных заказов (та же логика, что и в admin maintenance endpoint).
    if (
        equipment_in.status == EquipmentStatus.MAINTENANCE
        and equipment.status != EquipmentStatus.MAINTENANCE
    ):
        active_orders = await db.scalar(
            select(func.count())
            .select_from(OrderItem)
            .join(Order, OrderItem.order_id == Order.id)
            .where(
                OrderItem.equipment_id == equipment.id,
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

    update_data = equipment_in.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        setattr(equipment, field, val)

    await db.commit()
    await db.refresh(equipment)

    # Повторно извлекаем со связанной категорией
    result = await db.execute(query)
    return result.scalar_one()


@router.delete("/{equipment_id}", response_model=EquipmentResponse, summary="Архивировать спецтехнику (Soft Delete)")
async def delete_equipment(
    equipment_id: int = Path(..., ge=1, le=2_147_483_647, description="ID единицы техники"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Мягкое удаление (Soft Delete): переводит технику в статус ARCHIVED.
    Сохраняет целостность истории арендных договоров и заказов.
    Требуются права сотрудника (ADMIN или MANAGER).
    """
    query = (
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.id == equipment_id)
    )
    result = await db.execute(query)
    equipment = result.scalar_one_or_none()

    if not equipment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Единица техники с id={equipment_id} не найдена"
        )

    equipment.status = EquipmentStatus.ARCHIVED
    await db.commit()
    await db.refresh(equipment)

    return equipment


@router.post("/{equipment_id}/images", response_model=EquipmentResponse, summary="Загрузить фотографию спецтехники")
async def upload_equipment_image(
    equipment_id: int = Path(..., ge=1, le=2_147_483_647, description="ID единицы техники"),
    file: UploadFile = File(..., description="Файл изображения (.jpg, .png, .webp)"),
    is_main: bool = Form(False, description="Сделать загружаемое фото главным"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Загрузка фото спецтехники на сервер.
    Файлы сохраняются в static/uploads/equipment/ с уникальными UUID именами.
    Требуются права сотрудника (ADMIN или MANAGER).
    """
    query = (
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.id == equipment_id)
    )
    result = await db.execute(query)
    equipment = result.scalar_one_or_none()

    if not equipment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Единица техники с id={equipment_id} не найдена"
        )

    # Проверка расширения файла
    filename = file.filename or "image.jpg"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Недопустимый формат файла '{ext}'. Разрешенные форматы: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}"
        )

    # Директория для сохранения: backend/static/uploads/equipment
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../.."))
    upload_dir = os.path.join(backend_dir, "static", "uploads", "equipment")
    os.makedirs(upload_dir, exist_ok=True)

    safe_name = safe_upload_filename(filename)
    unique_filename = f"{uuid.uuid4().hex}_{safe_name}"
    file_path = os.path.join(upload_dir, unique_filename)

    # Сохранение файла на диск
    contents = await file.read()
    if len(contents) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Размер файла превышает лимит {MAX_IMAGE_SIZE_BYTES // (1024*1024)} МБ"
        )

    if not has_valid_image_signature(contents, ext):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Содержимое файла не соответствует заявленному формату изображения"
        )

    with open(file_path, "wb") as f:
        f.write(contents)

    rel_url = f"/static/uploads/equipment/{unique_filename}"

    # Обновление путей в объекте
    updated_images = list(equipment.images) if equipment.images else []
    if rel_url not in updated_images:
        updated_images.append(rel_url)
    equipment.images = updated_images

    if is_main or not equipment.main_image_url:
        equipment.main_image_url = rel_url

    await db.commit()
    await db.refresh(equipment)

    result = await db.execute(query)
    return result.scalar_one()
