"""Общие фикстуры тестов «СпецТехАренда» (pytest).

Тесты выполняются на реальном PostgreSQL (как и приложение). По умолчанию
используется отдельная база `<имя рабочей БД>_test` на том же сервере, что и в
.env, например `spetsteh_db_test`. Свою базу можно задать переменной окружения:
    TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/spetsteh_db_test

ВАЖНО: основная база приложения (spetsteh_db) не затрагивается — схема тестовой
базы пересоздаётся перед каждым тестом.
"""
import asyncio
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Тесты должны запускаться и на чистом checkout без backend/.env.
# Ключ задаётся до импорта app.core.config (там SECRET_KEY обязателен).
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-characters-long")

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.deps import get_db  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.rate_limit import reset_all_limiters  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.main import app  # noqa: E402
from app.models.category import Category  # noqa: E402
from app.models.equipment import DeliveryType, Equipment, EquipmentStatus  # noqa: E402
from app.models.user import CustomerType, User, UserRole  # noqa: E402

PRODUCTION_DB_NAME = make_url(str(settings.DATABASE_URL)).database or "spetsteh_db"
TEST_DB_NAME = f"{PRODUCTION_DB_NAME}_test"


def _default_test_database_url() -> str:
    """URL тестовой базы: та же СУБД, что и в конфиге, но БД с суффиксом _test."""
    base = make_url(str(settings.DATABASE_URL))
    return base.set(database=TEST_DB_NAME).render_as_string(hide_password=False)


TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL") or _default_test_database_url()

# Страховка: тесты никогда не должны стирать рабочую базу приложения.
if make_url(str(TEST_DATABASE_URL)).database != TEST_DB_NAME:
    raise RuntimeError(
        f"Тестовая база должна называться «{TEST_DB_NAME}». "
        f"Получено: {make_url(str(TEST_DATABASE_URL)).database!r}."
    )

IS_POSTGRES = TEST_DATABASE_URL.startswith("postgresql")

# Для PostgreSQL используем NullPool: тесты и конкурентные сценарии могут
# выполняться в разных event loop, переиспользование asyncpg-соединений между
# ними приводит к ошибкам «attached to a different loop».
engine = create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)
TestSessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

PASSWORDS = {
    "admin": "Admin123!",
    "manager": "ManagerSecret2026!",
    "client1": "Client123!",
    "client2": "Client123!",
}

USERS = {
    "admin": ("admin@test.by", "Администратор Тестовый", UserRole.ADMIN),
    "manager": ("manager@test.by", "Менеджер Тестовый", UserRole.MANAGER),
    "client1": ("client1@test.by", "Иванов Иван Иванович", UserRole.CUSTOMER),
    "client2": ("client2@test.by", "Петров Пётр Петрович", UserRole.CUSTOMER),
}


def _fast_hash(password: str) -> str:
    """Быстрый bcrypt-хеш для тестов (низкая стоимость, но совместим с verify_password)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=4)).decode("utf-8")


async def _reset_database() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with TestSessionLocal() as session:
        for key, (email, full_name, role) in USERS.items():
            session.add(
                User(
                    email=email,
                    hashed_password=_fast_hash(PASSWORDS[key]),
                    full_name_or_company=full_name,
                    phone="+375291112233",
                    phone_verified_at=datetime.now(timezone.utc),
                    email_verified_at=datetime.now(timezone.utc),
                    role=role,
                    customer_type=CustomerType.INDIVIDUAL,
                    is_active=True,
                )
            )

        category = Category(name="Экскаваторы", slug="excavators", description="Тестовая категория")
        session.add(category)
        await session.flush()

        session.add_all(
            [
                Equipment(
                    category_id=category.id,
                    name="Экскаватор тестовый",
                    description="Гусеничный экскаватор для тестов",
                    price_per_shift=1000.0,
                    price_per_hour=150.0,
                    delivery_type=DeliveryType.LOWBOY_TRAILER,
                    delivery_price=100.0,
                    has_operator=True,
                    allow_without_operator=True,
                    operator_required_doc="Удостоверение машиниста 6 разряда",
                    specifications={"weight_kg": 20000},
                    status=EquipmentStatus.AVAILABLE,
                ),
                Equipment(
                    category_id=category.id,
                    name="Кран тестовый",
                    description="Автокран для тестов",
                    price_per_shift=800.0,
                    price_per_hour=120.0,
                    delivery_type=DeliveryType.SELF_PROPELLED,
                    delivery_price=50.0,
                    has_operator=True,
                    allow_without_operator=False,
                    status=EquipmentStatus.AVAILABLE,
                ),
                Equipment(
                    category_id=category.id,
                    name="Каток тестовый",
                    description="Каток для тестов",
                    price_per_shift=500.0,
                    price_per_hour=90.0,
                    delivery_type=DeliveryType.SELF_PROPELLED,
                    delivery_price=0.0,
                    has_operator=True,
                    allow_without_operator=False,
                    status=EquipmentStatus.AVAILABLE,
                ),
                Equipment(
                    category_id=category.id,
                    name="Архивный экскаватор",
                    description="Снят с аренды",
                    price_per_shift=700.0,
                    price_per_hour=100.0,
                    delivery_type=DeliveryType.LOWBOY_TRAILER,
                    delivery_price=100.0,
                    has_operator=True,
                    allow_without_operator=False,
                    status=EquipmentStatus.ARCHIVED,
                ),
                Equipment(
                    category_id=category.id,
                    name="Экскаватор на ТО",
                    description="На техническом обслуживании",
                    price_per_shift=900.0,
                    price_per_hour=130.0,
                    delivery_type=DeliveryType.LOWBOY_TRAILER,
                    delivery_price=100.0,
                    has_operator=True,
                    allow_without_operator=False,
                    status=EquipmentStatus.MAINTENANCE,
                ),
            ]
        )
        await session.commit()


async def _override_get_db():
    async with TestSessionLocal() as session:
        yield session


@pytest.fixture(scope="session", autouse=True)
def _prepare_database():
    asyncio.run(_reset_database())
    app.dependency_overrides[get_db] = _override_get_db
    yield
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch):
    """Перед каждым тестом: чистая БД, сброс лимитеров, rate limiting выключен."""
    asyncio.run(_reset_database())
    reset_all_limiters()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    yield


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, key: str) -> dict:
    """Возвращает заголовки Authorization для указанного демо-пользователя."""
    response = client.post(
        "/api/v1/auth/login",
        json={"email": USERS[key][0], "password": PASSWORDS[key]},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def auth(client):
    return {key: login(client, key) for key in USERS}


def order_payload(
    equipment_id: int = 1,
    start_offset_days: int = 2,
    duration_days: int = 2,
    without_operator: bool = False,
    delivery_hours: float | None = None,
    **overrides,
) -> dict:
    """Конструктор корректного payload заказа."""
    start = date.today() + timedelta(days=start_offset_days)
    end = start + timedelta(days=duration_days - 1)
    if delivery_hours is None:
        delivery = datetime.combine(start, datetime.min.time()) + timedelta(hours=8)
    else:
        delivery = datetime.now(timezone.utc) + timedelta(hours=delivery_hours)

    payload = {
        "site_address": "г. Минск, ул. Тестовая, 1",
        "contact_name": "Тестовый Прораб",
        "contact_phone": "+375291234567",
        "delivery_datetime": delivery.isoformat(),
        "customer_notes": "Тестовый заказ",
        "items": [
            {
                "equipment_id": equipment_id,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "without_operator": without_operator,
            }
        ],
    }
    payload.update(overrides)
    return payload


def create_order(client: TestClient, headers: dict, **kwargs) -> dict:
    response = client.post("/api/v1/orders", json=order_payload(**kwargs), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def set_status(client: TestClient, headers: dict, order_id: int, status: str, notes: str | None = None):
    body = {"status": status}
    if notes is not None:
        body["manager_notes"] = notes
    return client.patch(f"/api/v1/orders/{order_id}/status", json=body, headers=headers)
