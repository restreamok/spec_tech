import os
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_db
from app.core.security import decode_token
from app.models.category import Category
from app.models.equipment import Equipment, EquipmentStatus

templates_dir = os.path.join(os.path.dirname(__file__), "templates")
templates = Jinja2Templates(directory=templates_dir)

web_router = APIRouter(include_in_schema=False)

CATEGORY_ORDER = [
    "excavators",
    "truck-cranes",
    "wheel-loaders",
    "aerial-platforms",
    "manipulators",
]

POPULAR_CATEGORY_ORDER = [
    "excavators",
    "truck-cranes",
    "wheel-loaders",
    "manipulators",
    "aerial-platforms",
]

STATUS_LABELS = {
    EquipmentStatus.AVAILABLE: "Доступна",
    EquipmentStatus.RENTED: "В работе",
    EquipmentStatus.MAINTENANCE: "На ТО",
    EquipmentStatus.ARCHIVED: "В архиве",
}

SPEC_LABELS: Dict[str, Tuple[str, str, float]] = {
    "operating_weight_kg": ("Эксплуатационная масса", "т", 1000),
    "bucket_capacity_m3": ("Объём ковша", "м³", 1),
    "max_digging_depth_m": ("Глубина копания", "м", 1),
    "engine_power_kw": ("Мощность двигателя", "кВт", 1),
    "lifting_capacity_tons": ("Грузоподъёмность", "т", 1),
    "boom_length_m": ("Длина стрелы", "м", 1),
    "max_height_m": ("Максимальная высота", "м", 1),
    "axle_formula": ("Колёсная формула", "", 1),
    "chassis": ("Шасси", "", 1),
    "payload_tons": ("Грузоподъёмность", "т", 1),
    "dump_height_m": ("Высота выгрузки", "м", 1),
    "max_working_height_m": ("Рабочая высота", "м", 1),
    "basket_capacity_kg": ("Грузоподъёмность люльки", "кг", 1),
    "lateral_reach_m": ("Боковой вылет", "м", 1),
    "insulation_volts": ("Электроизоляция", "В", 1),
    "truck_capacity_tons": ("Грузоподъёмность борта", "т", 1),
    "crane_capacity_tons": ("Грузоподъёмность стрелы", "т", 1),
    "crane_max_reach_m": ("Максимальный вылет стрелы", "м", 1),
    "cargo_bed_length_m": ("Длина грузовой платформы", "м", 1),
}


def format_number(value: Any, digits: int = 1) -> str:
    """Форматирует число в русской десятичной записи без лишних нулей."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer():
        return str(int(number))
    text = f"{number:.{digits}f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def format_price(value: Any) -> str:
    """Форматирует цену: пробелы между разрядами, запятая в дробной части."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number.is_integer():
        return f"{int(number):,}".replace(",", " ")
    return f"{number:,.2f}".replace(",", " ").replace(".", ",")


def equipment_status_label(status: EquipmentStatus) -> str:
    return STATUS_LABELS.get(status, str(status))


PLACEHOLDER_IMAGE_MAP = {
    "cat320.jpg": "img/hero-excavator.jpg",
    "jcb_js220.jpg": "img/excavator-quarry.jpg",
    "liebherr_a914.jpg": "img/excavator-sunset.jpg",
    "liebherr_ltm1050.jpg": "img/mobile-crane.jpg",
    "galichanin_25t.jpg": "img/mobile-crane-2.jpg",
    "ivanovec_25t.jpg": "img/crane.jpg",
    "sdlg_l956f.jpg": "img/loader-cat.jpg",
    "amkodor_332.jpg": "img/loader.jpg",
    "vs22.jpg": "img/aerial-platform.jpg",
    "pss18.jpg": "img/aerial-platform.jpg",
    "kamaz_kanglim.jpg": "img/manipulator.jpg",
    "isuzu_unic.jpg": "img/bucket-truck.jpg",
}

CATEGORY_IMAGE_MAP = {
    "excavators": "img/excavator-quarry.jpg",
    "truck-cranes": "img/mobile-crane.jpg",
    "wheel-loaders": "img/loader-cat.jpg",
    "aerial-platforms": "img/aerial-platform.jpg",
    "manipulators": "img/manipulator.jpg",
}


def spec_rows(equipment: Equipment) -> List[Dict[str, str]]:
    """Список характеристик для карточки техники."""
    specifications = equipment.specifications or {}
    rows: List[Dict[str, str]] = []
    for key, (label, unit, divisor) in SPEC_LABELS.items():
        value = specifications.get(key)
        if value in (None, ""):
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            display = format_number(value / divisor if divisor != 1 else value)
            rows.append({"label": label, "value": f"{display} {unit}".strip()})
        else:
            rows.append({"label": label, "value": str(value)})
    return rows


def _short_specs(equipment: Equipment) -> List[str]:
    specifications = equipment.specifications or {}
    slug = equipment.category.slug if equipment.category else ""

    def value(key: str) -> Optional[float]:
        raw = specifications.get(key)
        if raw in (None, ""):
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    parts: List[str] = []

    def add(text: Optional[str]) -> None:
        if text:
            parts.append(text)

    if slug == "excavators":
        weight = value("operating_weight_kg")
        bucket = value("bucket_capacity_m3")
        depth = value("max_digging_depth_m")
        add(f"{format_number(weight / 1000)} т" if weight is not None else None)
        add(f"ковш {format_number(bucket)} м³" if bucket is not None else None)
        add(f"глубина {format_number(depth)} м" if depth is not None else None)
    elif slug == "truck-cranes":
        capacity = value("lifting_capacity_tons")
        boom = value("boom_length_m")
        height = value("max_height_m")
        add(f"{format_number(capacity)} т" if capacity is not None else None)
        add(f"стрела {format_number(boom)} м" if boom is not None else None)
        add(f"высота {format_number(height)} м" if height is not None else None)
    elif slug == "wheel-loaders":
        payload = value("payload_tons")
        bucket = value("bucket_capacity_m3")
        dump = value("dump_height_m")
        add(f"{format_number(payload)} т" if payload is not None else None)
        add(f"ковш {format_number(bucket)} м³" if bucket is not None else None)
        add(f"выгрузка {format_number(dump)} м" if dump is not None else None)
    elif slug == "aerial-platforms":
        height = value("max_working_height_m")
        basket = value("basket_capacity_kg")
        reach = value("lateral_reach_m")
        add(f"{format_number(height)} м" if height is not None else None)
        add(f"люлька {format_number(basket)} кг" if basket is not None else None)
        add(f"вылет {format_number(reach)} м" if reach is not None else None)
    elif slug == "manipulators":
        truck = value("truck_capacity_tons")
        crane = value("crane_capacity_tons")
        reach = value("crane_max_reach_m")
        add(f"борт {format_number(truck)} т" if truck is not None else None)
        add(f"стрела {format_number(crane)} т" if crane is not None else None)
        add(f"вылет {format_number(reach)} м" if reach is not None else None)

    if not parts:
        for row in spec_rows(equipment)[:3]:
            parts.append(f"{row['label'].lower()} {row['value']}")

    return parts


def equipment_spec_summary(equipment: Equipment) -> str:
    """Короткая строка характеристик для карточек каталога."""
    return " · ".join(_short_specs(equipment))


def equipment_image(equipment: Equipment) -> str:
    """Основное фото техники с безопасным запасным вариантом."""
    url = equipment.main_image_url or ""
    filename = os.path.basename(url)
    mapped = PLACEHOLDER_IMAGE_MAP.get(filename)
    if mapped:
        return "/static/v2/" + mapped
    if url:
        return url
    slug = equipment.category.slug if equipment.category else ""
    fallback = CATEGORY_IMAGE_MAP.get(slug, "img/excavator-quarry.jpg")
    return "/static/v2/" + fallback


def equipment_gallery(equipment: Equipment) -> List[str]:
    """Галерея фото: подменяет демонстрационные заглушки реальными кадрами парка."""
    images: List[str] = []
    for url in equipment.images or []:
        filename = os.path.basename(url or "")
        mapped = PLACEHOLDER_IMAGE_MAP.get(filename)
        resolved = "/static/v2/" + mapped if mapped else url
        if resolved and resolved not in images:
            images.append(resolved)
    primary = equipment_image(equipment)
    if primary not in images:
        images.insert(0, primary)
    return images


templates.env.filters["price"] = format_price
templates.env.filters["spec_summary"] = equipment_spec_summary
templates.env.filters["spec_rows"] = spec_rows
templates.env.filters["status_label"] = equipment_status_label
templates.env.filters["equipment_image"] = equipment_image
templates.env.filters["equipment_gallery"] = equipment_gallery


def sort_categories(categories: Iterable[Category]) -> List[Category]:
    order = {slug: index for index, slug in enumerate(CATEGORY_ORDER)}
    return sorted(categories, key=lambda category: (order.get(category.slug, 99), category.name))


async def load_catalog(db: AsyncSession) -> Tuple[List[Category], List[Equipment]]:
    cat_res = await db.execute(select(Category))
    categories = sort_categories(cat_res.scalars().all())

    equip_res = await db.execute(
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.status != EquipmentStatus.ARCHIVED)
        .order_by(Equipment.category_id, Equipment.name)
    )
    equipment = equip_res.scalars().all()
    return categories, list(equipment)


def category_counts(equipment: Iterable[Equipment]) -> Dict[int, int]:
    counts: Dict[int, int] = {}
    for item in equipment:
        counts[item.category_id] = counts.get(item.category_id, 0) + 1
    return counts


def pick_popular(categories: Iterable[Category], equipment: List[Equipment]) -> List[Equipment]:
    """По одной машине из категорий в порядке витрины."""
    order = {slug: index for index, slug in enumerate(POPULAR_CATEGORY_ORDER)}
    by_category: Dict[int, List[Equipment]] = {}
    for item in equipment:
        by_category.setdefault(item.category_id, []).append(item)

    result: List[Equipment] = []
    for category in sorted(categories, key=lambda item: order.get(item.slug, 99)):
        candidates = sorted(
            by_category.get(category.id, []),
            key=lambda item: (item.status != EquipmentStatus.AVAILABLE, item.id),
        )
        if candidates:
            result.append(candidates[0])
        if len(result) == 4:
            break

    if len(result) < 4:
        for item in sorted(equipment, key=lambda item: (item.status != EquipmentStatus.AVAILABLE, item.id)):
            if item not in result:
                result.append(item)
            if len(result) == 4:
                break
    return result


@web_router.get("/", response_class=HTMLResponse)
async def landing_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Главная страница: витрина, популярная техника и категории парка."""
    categories, equipment = await load_catalog(db)
    popular = pick_popular(categories, equipment)
    featured = next(
        (item for item in equipment if item.status == EquipmentStatus.AVAILABLE),
        equipment[0] if equipment else None,
    )

    return templates.TemplateResponse(
        request=request,
        name="landing.html",
        context={
            "active_page": "home",
            "categories": categories,
            "category_counts": category_counts(equipment),
            "equipment_count": len(equipment),
            "popular": popular,
            "featured": featured,
        },
    )


@web_router.get("/catalog", response_class=HTMLResponse)
async def catalog_page(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Каталог техники с фильтрацией на стороне клиента."""
    categories, equipment = await load_catalog(db)
    return templates.TemplateResponse(
        request=request,
        name="catalog_v2.html",
        context={
            "active_page": "catalog",
            "categories": categories,
            "category_counts": category_counts(equipment),
            "equipment": equipment,
            "today": date.today().isoformat(),
        },
    )


@web_router.get("/equipment/{equipment_id}", response_class=HTMLResponse)
async def equipment_page(
    equipment_id: int = Path(..., ge=1, le=2_147_483_647, description="ID единицы техники"),
    request: Request = ...,
    db: AsyncSession = Depends(get_db),
):
    """Карточка единицы техники с характеристиками и условиями аренды."""
    result = await db.execute(
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(Equipment.id == equipment_id)
    )
    equipment = result.scalar_one_or_none()
    if equipment is None or equipment.status == EquipmentStatus.ARCHIVED:
        return templates.TemplateResponse(
            request=request,
            name="error_404.html",
            status_code=404,
            context={
                "active_page": "catalog",
                "error_title": "Техника не найдена",
                "error_message": (
                    f"Спецтехника с ID {equipment_id} не найдена или перемещена в архив. "
                    "Посмотрите доступные машины в каталоге."
                ),
                "back_url": "/catalog",
                "back_label": "В каталог",
            },
        )

    related_res = await db.execute(
        select(Equipment)
        .options(selectinload(Equipment.category))
        .where(
            Equipment.category_id == equipment.category_id,
            Equipment.id != equipment.id,
            Equipment.status != EquipmentStatus.ARCHIVED,
        )
        .order_by(Equipment.name)
        .limit(3)
    )
    related = related_res.scalars().all()

    return templates.TemplateResponse(
        request=request,
        name="equipment.html",
        context={
            "active_page": "equipment",
            "equipment": equipment,
            "related": related,
            "today": date.today().isoformat(),
        },
    )


@web_router.get("/cart", response_class=HTMLResponse)
async def cart_page(request: Request):
    """Корзина: клиентская корзина на localStorage."""
    return templates.TemplateResponse(
        request=request,
        name="cart.html",
        context={"active_page": "cart"},
    )


@web_router.get("/checkout", response_class=HTMLResponse)
async def checkout_page(request: Request):
    """Оформление заявки по позициям корзины."""
    return templates.TemplateResponse(
        request=request,
        name="checkout.html",
        context={"active_page": "checkout", "today": date.today().isoformat()},
    )


@web_router.get("/cabinet", response_class=HTMLResponse)
async def cabinet_page(request: Request):
    """Личный кабинет заказчика (аренды, документы, статусы)."""
    token = request.cookies.get("access_token")
    if not token:
        auth_h = request.headers.get("Authorization", "")
        if auth_h.startswith("Bearer "):
            token = auth_h[7:]
    if not token:
        return RedirectResponse("/login?next=/cabinet", status_code=303)
    try:
        payload = decode_token(token)
        if not payload or not payload.get("sub") or payload.get("type") != "access":
            return RedirectResponse("/login?next=/cabinet", status_code=303)
    except Exception:
        return RedirectResponse("/login?next=/cabinet", status_code=303)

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
    """Панель диспетчера: KPI, очередь заявок и управление парком."""
    token = request.cookies.get("access_token")
    if not token:
        auth_h = request.headers.get("Authorization", "")
        if auth_h.startswith("Bearer "):
            token = auth_h[7:]
    if not token:
        return RedirectResponse("/login?next=/admin", status_code=303)
    try:
        payload = decode_token(token)
        role = payload.get("role")
        if payload.get("type") != "access" or role not in ("ADMIN", "MANAGER"):
            return RedirectResponse("/login?next=/admin", status_code=303)
    except Exception:
        return RedirectResponse("/login?next=/admin", status_code=303)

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
    """Страница входа в личный кабинет и демонстрационные роли."""
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "active_page": "login"
        }
    )


@web_router.get("/register", response_class=HTMLResponse)
@web_router.get("/auth/register", response_class=HTMLResponse)
async def register_page(request: Request):
    """Регистрация физлица или компании с подтверждением телефона."""
    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context={
            "active_page": "register"
        }
    )


@web_router.get("/legal", response_class=HTMLResponse)
async def legal_page(request: Request):
    """Базовые условия договора аренды и политика обработки данных."""
    return templates.TemplateResponse(
        request=request,
        name="legal.html",
        context={
            "active_page": "legal"
        }
    )


@web_router.get("/verify-email", response_class=HTMLResponse)
async def verify_email_page(request: Request):
    """Подтверждение email для уже зарегистрированного пользователя."""
    return templates.TemplateResponse(
        request=request,
        name="verify_email.html",
        context={
            "active_page": "verify-email"
        }
    )


@web_router.get("/verify-phone", response_class=HTMLResponse)
async def verify_phone_page():
    """Старый маршрут подтверждения телефона: ведёт на подтверждение email."""
    return RedirectResponse("/verify-email", status_code=303)
