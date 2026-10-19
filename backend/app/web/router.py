import os
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db
from app.models.category import Category
from app.models.equipment import Equipment, EquipmentStatus

templates_dir = os.path.join(os.path.dirname(__file__), "templates")
templates = Jinja2Templates(directory=templates_dir)

web_router = APIRouter(include_in_schema=False)


@web_router.get("/", response_class=HTMLResponse)
@web_router.get("/catalog", response_class=HTMLResponse)
async def catalog_page(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Витрина каталога спецтехники с фильтрами и онлайн-калькулятором аренды."""
    # Получаем категории
    cat_res = await db.execute(select(Category).order_by(Category.name))
    categories = cat_res.scalars().all()

    # Получаем доступную технику
    equip_res = await db.execute(
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.status != EquipmentStatus.ARCHIVED)
        .order_by(Equipment.category_id, Equipment.name)
    )
    equipment = equip_res.scalars().all()

    return templates.TemplateResponse(
        request=request,
        name="catalog.html",
        context={
            "active_page": "catalog",
            "categories": categories,
            "equipment": equipment
        }
    )


@web_router.get("/cabinet", response_class=HTMLResponse)
async def cabinet_page(request: Request):
    """Личный кабинет заказчика (профиль, история заявок, сгенерированные PDF)."""
    return templates.TemplateResponse(
        request=request,
        name="cabinet.html",
        context={
            "active_page": "cabinet"
        }
    )


@web_router.get("/admin", response_class=HTMLResponse)
@web_router.get("/admin/dispatcher", response_class=HTMLResponse)
@web_router.get("/dispatcher", response_class=HTMLResponse)
async def dispatcher_page(request: Request):
    """Рабочее место диспетчера (Yandex Fleet стиль: KPI, оперативная лента, парк, шахматка)."""
    return templates.TemplateResponse(
        request=request,
        name="dispatcher.html",
        context={
            "active_page": "admin"
        }
    )


@web_router.get("/login", response_class=HTMLResponse)
@web_router.get("/auth/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Страница входа с быстрым переключением демонстрационных ролей."""
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "active_page": "login"
        }
    )

