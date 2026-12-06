from typing import List, Union
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_staff
from app.models.category import Category
from app.models.equipment import Equipment, EquipmentStatus
from app.models.user import User
from app.schemas.category import CategoryCreate, CategoryResponse, CategoryUpdate

router = APIRouter()


@router.get("", response_model=List[CategoryResponse], summary="Получить список всех категорий техники")
async def get_categories(
    db: AsyncSession = Depends(get_db)
):
    """
    Возвращает список всех категорий спецтехники с подсчетом доступных единиц в каталоге.
    Доступен всем пользователям без авторизации.
    """
    # Запрос с подсчетом активной техники в каждой категории
    query = (
        select(
            Category,
            func.count(Equipment.id).filter(Equipment.status != EquipmentStatus.ARCHIVED).label("equipment_count")
        )
        .outerjoin(Equipment, Equipment.category_id == Category.id)
        .group_by(Category.id)
        .order_by(Category.name.asc())
    )
    result = await db.execute(query)
    rows = result.all()

    category_list = []
    for cat, count in rows:
        cat_resp = CategoryResponse(
            id=cat.id,
            name=cat.name,
            slug=cat.slug,
            description=cat.description,
            image_url=cat.image_url,
            created_at=cat.created_at,
            equipment_count=count or 0
        )
        category_list.append(cat_resp)

    return category_list


@router.get("/{id_or_slug}", response_model=CategoryResponse, summary="Получить детальную информацию о категории")
async def get_category(
    id_or_slug: str,
    db: AsyncSession = Depends(get_db)
):
    """
    Получить категорию по числовому идентификатору (id) или символьному slug (например, 'excavators').
    Доступен всем пользователям без авторизации.
    """
    if id_or_slug.isdigit():
        condition = (Category.id == int(id_or_slug))
    else:
        condition = (Category.slug == id_or_slug)

    query = (
        select(
            Category,
            func.count(Equipment.id).filter(Equipment.status != EquipmentStatus.ARCHIVED).label("equipment_count")
        )
        .outerjoin(Equipment, Equipment.category_id == Category.id)
        .where(condition)
        .group_by(Category.id)
    )
    result = await db.execute(query)
    row = result.first()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Категория '{id_or_slug}' не найдена в каталоге"
        )

    cat, count = row
    return CategoryResponse(
        id=cat.id,
        name=cat.name,
        slug=cat.slug,
        description=cat.description,
        image_url=cat.image_url,
        created_at=cat.created_at,
        equipment_count=count or 0
    )


@router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED, summary="Создать новую категорию")
async def create_category(
    category_in: CategoryCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Создание новой категории спецтехники.
    Требуются права сотрудника (ADMIN или MANAGER).
    """
    # Проверка уникальности slug и name
    check_query = select(Category).where(
        (Category.slug == category_in.slug) | (Category.name == category_in.name)
    )
    result = await db.execute(check_query.limit(1))
    existing = result.scalars().first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Категория с таким именем '{category_in.name}' или slug '{category_in.slug}' уже существует"
        )

    category = Category(
        name=category_in.name,
        slug=category_in.slug,
        description=category_in.description,
        image_url=category_in.image_url
    )
    db.add(category)
    await db.commit()
    await db.refresh(category)

    return CategoryResponse(
        id=category.id,
        name=category.name,
        slug=category.slug,
        description=category.description,
        image_url=category.image_url,
        created_at=category.created_at,
        equipment_count=0
    )


@router.put("/{category_id}", response_model=CategoryResponse, summary="Обновить категорию")
async def update_category(
    category_id: int,
    category_in: CategoryUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Обновление существующей категории техники.
    Требуются права сотрудника (ADMIN или MANAGER).
    """
    query = select(Category).where(Category.id == category_id)
    result = await db.execute(query)
    category = result.scalar_one_or_none()

    if not category:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Категория с id={category_id} не найдена"
        )

    # Если обновляется slug или name, проверить уникальность
    if category_in.slug or category_in.name:
        conflict_query = select(Category).where(
            Category.id != category_id,
            ((Category.slug == category_in.slug) | (Category.name == category_in.name))
        )
        conflict_result = await db.execute(conflict_query.limit(1))
        if conflict_result.scalars().first():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Категория с таким именем или slug уже существует"
            )

    update_data = category_in.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        setattr(category, field, val)

    await db.commit()
    await db.refresh(category)

    # Получаем актуальный счетчик техники
    count_query = select(func.count(Equipment.id)).where(
        Equipment.category_id == category.id,
        Equipment.status != EquipmentStatus.ARCHIVED
    )
    count_res = await db.execute(count_query)
    equipment_count = count_res.scalar_one() or 0

    return CategoryResponse(
        id=category.id,
        name=category.name,
        slug=category.slug,
        description=category.description,
        image_url=category.image_url,
        created_at=category.created_at,
        equipment_count=equipment_count
    )


@router.delete("/{category_id}", status_code=status.HTTP_200_OK, summary="Удалить категорию")
async def delete_category(
    category_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """
    Удаление категории техники.
    Если к категории привязана техника, удаление блокируется для защиты целостности данных.
    """
    query = select(Category).where(Category.id == category_id)
    result = await db.execute(query)
    category = result.scalar_one_or_none()

    if not category:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Категория с id={category_id} не найдена"
        )

    # Проверка наличия техники в категории
    check_equip = select(Equipment.id).where(Equipment.category_id == category_id).limit(1)
    equip_res = await db.execute(check_equip)
    if equip_res.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Невозможно удалить категорию: в ней числится спецтехника. Сначала переместите или удалите технику."
        )

    await db.delete(category)
    await db.commit()

    return {"detail": f"Категория '{category.name}' успешно удалена"}
