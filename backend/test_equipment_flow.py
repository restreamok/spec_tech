import sys
sys.stdout.reconfigure(encoding="utf-8")

import asyncio
import io
import os
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.user import User, UserRole, CustomerType
from app.core.security import get_password_hash
from app.api.deps import get_db
from app.main import app

# Создаем изолированную базу данных SQLite в памяти с StaticPool (один общий пул соединений)
TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
test_engine = create_async_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    echo=False
)
TestSessionLocal = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)


async def init_test_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Создаем тестовых пользователей: Администратора и Клиента
    async with TestSessionLocal() as session:
        admin_user = User(
            email="admin@spetsteh.by",
            hashed_password=get_password_hash("AdminSecret2026!"),
            full_name_or_company="Главный Администратор Арендного Парка",
            phone="+375291112233",
            role=UserRole.ADMIN,
            customer_type=CustomerType.LEGAL_ENTITY,
            is_active=True
        )
        customer_user = User(
            email="renter@example.com",
            hashed_password=get_password_hash("RenterPass123!"),
            full_name_or_company="ООО 'СтройМонолитСервис'",
            phone="+375297778899",
            role=UserRole.CUSTOMER,
            customer_type=CustomerType.LEGAL_ENTITY,
            is_active=True
        )
        session.add_all([admin_user, customer_user])
        await session.commit()


async def override_get_db():
    async with TestSessionLocal() as session:
        yield session


app.dependency_overrides[get_db] = override_get_db


def run_tests():
    asyncio.run(init_test_db())
    client = TestClient(app)

    print("=" * 80)
    print("КОМПЛЕКСНОЕ ТЕСТИРОВАНИЕ КАТАЛОГА СПЕЦТЕХНИКИ, ФИЛЬТРОВ И ФОТО (ДЕНЬ 6)")
    print("=" * 80)

    # 1. Получение токенов для Admin и Customer
    print("\n[ШАГ 1] Получение JWT-токенов для Admin и Customer...")
    resp_adm_login = client.post("/api/v1/auth/login", json={
        "email": "admin@spetsteh.by",
        "password": "AdminSecret2026!"
    })
    assert resp_adm_login.status_code == 200, f"Login failed: {resp_adm_login.text}"
    admin_token = resp_adm_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    resp_cust_login = client.post("/api/v1/auth/login", json={
        "email": "renter@example.com",
        "password": "RenterPass123!"
    })
    assert resp_cust_login.status_code == 200
    customer_token = resp_cust_login.json()["access_token"]
    customer_headers = {"Authorization": f"Bearer {customer_token}"}
    print("  ✓ Токены получены: Admin и Customer авторизованы")

    # 2. Проверка RBAC при создании категории
    print("\n[ШАГ 2] Проверка RBAC: Попытка создания категории обычным клиентом (403)...")
    cat_payload = {
        "name": "Экскаваторы",
        "slug": "excavators",
        "description": "Гусеничные и колесные экскаваторы для котлованов и траншей"
    }
    resp = client.post("/api/v1/categories", json=cat_payload, headers=customer_headers)
    assert resp.status_code == 403, f"Expected 403, got {resp.status_code}"
    print(f"  ✓ Доступ заблокирован для CUSTOMER: {resp.json()['detail']}")

    # 3. Создание категорий администратором
    print("\n[ШАГ 3] Создание категорий техники администратором (POST /api/v1/categories)...")
    categories_data = [
        {"name": "Экскаваторы", "slug": "excavators", "description": "Землеройная техника"},
        {"name": "Автокраны", "slug": "truck-cranes", "description": "Стреловые краны на автошасси"},
        {"name": "Автовышки", "slug": "aerial-platforms", "description": "Высотные гидроподъемники"}
    ]
    created_cats = {}
    for c in categories_data:
        r = client.post("/api/v1/categories", json=c, headers=admin_headers)
        assert r.status_code == 201, f"Failed to create category: {r.text}"
        data = r.json()
        created_cats[c["slug"]] = data["id"]
        print(f"  ✓ Создана категория: {data['name']} (id={data['id']}, slug={data['slug']})")

    # 4. Проверка уникальности slug категории (400)
    print("\n[ШАГ 4] Проверка валидации уникальности slug категории (400)...")
    r_dup = client.post("/api/v1/categories", json=categories_data[0], headers=admin_headers)
    assert r_dup.status_code == 400
    print(f"  ✓ Корректный отказ при дублировании: {r_dup.json()['detail']}")

    # 5. Публичный доступ к категориям
    print("\n[ШАГ 5] Публичный просмотр списка категорий (GET /api/v1/categories)...")
    r_cats = client.get("/api/v1/categories")
    assert r_cats.status_code == 200
    cat_list = r_cats.json()
    assert len(cat_list) == 3
    print(f"  ✓ Получено {len(cat_list)} категорий без авторизации")

    # 6. Получение категории по slug
    print("\n[ШАГ 6] Получение категории по символьному slug (GET /api/v1/categories/excavators)...")
    r_slug = client.get("/api/v1/categories/excavators")
    assert r_slug.status_code == 200
    assert r_slug.json()["slug"] == "excavators"
    print(f"  ✓ Категория найдена: {r_slug.json()['name']} (id={r_slug.json()['id']})")

    # 7. Добавление спецтехники администратором
    print("\n[ШАГ 7] Создание позиций техники администратором (POST /api/v1/equipment)...")
    equipment_to_create = [
        {
            "category_id": created_cats["excavators"],
            "name": "Гусеничный экскаватор CAT 320 GC",
            "description": "Тяжелый 20-тонный экскаватор с объемом ковша 1.0 м3 для сложных грунтов",
            "price_per_shift": 750.0,
            "price_per_hour": 100.0,
            "delivery_type": "LOWBOY_TRAILER",
            "delivery_price": 280.0,
            "has_operator": True,
            "allow_without_operator": True,
            "operator_required_doc": "Удостоверение машиниста экскаватора 6 разряда",
            "specifications": {"weight_kg": 20500, "bucket_m3": 1.0}
        },
        {
            "category_id": created_cats["excavators"],
            "name": "Колесный экскаватор Liebherr A 914",
            "description": "Мобильный экскаватор для городского строительства и траншей",
            "price_per_shift": 650.0,
            "price_per_hour": 85.0,
            "delivery_type": "SELF_PROPELLED",
            "delivery_price": 120.0,
            "has_operator": True,
            "allow_without_operator": True,
            "operator_required_doc": "Удостоверение тракториста категории E",
            "specifications": {"weight_kg": 15500, "bucket_m3": 0.65}
        },
        {
            "category_id": created_cats["truck-cranes"],
            "name": "Автокран Liebherr LTM 1050-3.1",
            "description": "Вседорожный мобильный автокран г/п 50 тонн со стрелой 38 метров",
            "price_per_shift": 1100.0,
            "price_per_hour": 150.0,
            "delivery_type": "SELF_PROPELLED",
            "delivery_price": 150.0,
            "has_operator": True,
            "allow_without_operator": False,
            "operator_required_doc": None,
            "specifications": {"capacity_tons": 50, "boom_length_m": 38}
        },
        {
            "category_id": created_cats["aerial-platforms"],
            "name": "Автовышка ВС-22",
            "description": "Коленчатый автогидроподъемник высотой 22 метра",
            "price_per_shift": 480.0,
            "price_per_hour": 65.0,
            "delivery_type": "SELF_PROPELLED",
            "delivery_price": 70.0,
            "has_operator": True,
            "allow_without_operator": False,
            "operator_required_doc": None,
            "specifications": {"height_m": 22, "basket_kg": 250}
        }
    ]

    created_equipment_ids = []
    for item in equipment_to_create:
        r = client.post("/api/v1/equipment", json=item, headers=admin_headers)
        assert r.status_code == 201, f"Failed to create equipment: {r.text}"
        data = r.json()
        created_equipment_ids.append(data["id"])
        print(f"  ✓ Добавлена машина: '{data['name']}' (id={data['id']}, доставка={data['delivery_type']}, без оператора={data['allow_without_operator']})")

    # 8. Публичный детальный просмотр единицы техники (GET /api/v1/equipment/{id})
    print("\n[ШАГ 8] Получение детальной карточки техники (GET /api/v1/equipment/{id})...")
    cat320_id = created_equipment_ids[0]
    r_item = client.get(f"/api/v1/equipment/{cat320_id}")
    assert r_item.status_code == 200
    item_data = r_item.json()
    assert item_data["name"] == "Гусеничный экскаватор CAT 320 GC"
    assert item_data["category"]["slug"] == "excavators"
    assert item_data["allow_without_operator"] is True
    assert "Удостоверение машиниста" in item_data["operator_required_doc"]
    print(f"  ✓ Карточка техники содержит категорию: '{item_data['category']['name']}' и спецификацию: {item_data['specifications']}")

    # 9. Фильтрация каталога по категории
    print("\n[ШАГ 9] Тестирование фильтра по slug категории (category_slug=excavators)...")
    r_filt_cat = client.get("/api/v1/equipment?category_slug=excavators")
    assert r_filt_cat.status_code == 200
    res_cat = r_filt_cat.json()
    assert res_cat["total"] == 2
    print(f"  ✓ Найдено {res_cat['total']} экскаватора (ожидалось 2)")

    # 10. Фильтрация по типу доставки
    print("\n[ШАГ 10] Фильтрация по типу доставки техники...")
    # Трал
    r_lowboy = client.get("/api/v1/equipment?delivery_type=LOWBOY_TRAILER")
    assert r_lowboy.status_code == 200
    assert r_lowboy.json()["total"] == 1
    assert r_lowboy.json()["items"][0]["name"] == "Гусеничный экскаватор CAT 320 GC"
    print(f"  ✓ Фильтр LOWBOY_TRAILER (трал): 1 машина (CAT 320 GC)")

    # Своим ходом
    r_self = client.get("/api/v1/equipment?delivery_type=SELF_PROPELLED")
    assert r_self.status_code == 200
    assert r_self.json()["total"] == 3
    print(f"  ✓ Фильтр SELF_PROPELLED (своим ходом): {r_self.json()['total']} машины")

    # 11. Фильтрация по возможности аренды без машиниста
    print("\n[ШАГ 11] Фильтрация по допуску без оператора (allow_without_operator=true)...")
    r_no_op = client.get("/api/v1/equipment?allow_without_operator=true")
    assert r_no_op.status_code == 200
    assert r_no_op.json()["total"] == 2
    for it in r_no_op.json()["items"]:
        assert it["allow_without_operator"] is True
    print(f"  ✓ Найдено {r_no_op.json()['total']} машины, доступные без оператора")

    # 12. Фильтрация по диапазону цен
    print("\n[ШАГ 12] Фильтрация по стоимости смены (min_price=600&max_price=800)...")
    r_price = client.get("/api/v1/equipment?min_price=600&max_price=800")
    assert r_price.status_code == 200
    assert r_price.json()["total"] == 2
    print(f"  ✓ В ценовом диапазоне 600-800 BYN найдено {r_price.json()['total']} единицы техники")

    # 13. Полнотекстовый поиск по подстроке
    print("\n[ШАГ 13] Поиск по ключевому слову (search=Liebherr)...")
    r_search = client.get("/api/v1/equipment?search=Liebherr")
    assert r_search.status_code == 200
    assert r_search.json()["total"] == 2
    print(f"  ✓ Поиск 'Liebherr' успешно нашел 2 модели марки")

    # 14. Сортировка по стоимости аренды
    print("\n[ШАГ 14] Сортировка техники по возрастанию цены (sort_by=price_asc)...")
    r_sort = client.get("/api/v1/equipment?sort_by=price_asc")
    assert r_sort.status_code == 200
    items = r_sort.json()["items"]
    prices = [it["price_per_shift"] for it in items]
    assert prices == sorted(prices), f"Prices not sorted: {prices}"
    print(f"  ✓ Сортировка подтверждена: цены {prices}")

    # 15. Проверка фиксированной пагинации (10 на страницу)
    print("\n[ШАГ 15] Проверка структуры пагинации...")
    r_pag = client.get("/api/v1/equipment?page=1")
    assert r_pag.status_code == 200
    pag_data = r_pag.json()
    assert pag_data["page"] == 1
    assert pag_data["page_size"] == 10
    assert pag_data["total"] == 4
    assert pag_data["pages"] == 1
    print(f"  ✓ Пагинация: total={pag_data['total']}, page={pag_data['page']}, size={pag_data['page_size']}")

    # 16. Загрузка фотографии техники
    print("\n[ШАГ 16] Загрузка фотографии техники (POST /api/v1/equipment/{id}/images)...")
    fake_image_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
    files = {"file": ("cat320_front.png", io.BytesIO(fake_image_bytes), "image/png")}
    data = {"is_main": "true"}
    r_upload = client.post(
        f"/api/v1/equipment/{cat320_id}/images",
        files=files,
        data=data,
        headers=admin_headers
    )
    assert r_upload.status_code == 200, f"Upload failed: {r_upload.text}"
    uploaded_info = r_upload.json()
    assert uploaded_info["main_image_url"] is not None
    assert "/static/uploads/equipment/" in uploaded_info["main_image_url"]
    assert len(uploaded_info["images"]) >= 1
    print(f"  ✓ Фото успешно загружено и назначено основным: {uploaded_info['main_image_url']}")

    # Проверка отказа загрузки опасного файла
    files_bad = {"file": ("virus.exe", io.BytesIO(b"executable"), "application/octet-stream")}
    r_bad_file = client.post(
        f"/api/v1/equipment/{cat320_id}/images",
        files=files_bad,
        headers=admin_headers
    )
    assert r_bad_file.status_code == 400
    print(f"  ✓ Попытка загрузить .exe отклонена: {r_bad_file.json()['detail']}")

    # 17. Мягкое удаление (Soft Delete: ARCHIVED)
    print("\n[ШАГ 17] Мягкое удаление техники (DELETE /api/v1/equipment/{id})...")
    r_del = client.delete(f"/api/v1/equipment/{cat320_id}", headers=admin_headers)
    assert r_del.status_code == 200
    assert r_del.json()["status"] == "ARCHIVED"
    print("  ✓ Статус техники изменен на ARCHIVED")

    # Проверяем, что архивная техника скрыта из каталога по умолчанию
    r_after_del = client.get("/api/v1/equipment")
    assert r_after_del.json()["total"] == 3
    remaining_names = [it["name"] for it in r_after_del.json()["items"]]
    assert "Гусеничный экскаватор CAT 320 GC" not in remaining_names
    print(f"  ✓ Архивированная единица корректно скрыта из каталога для клиентов")

    # 18. Защита целостности категорий
    print("\n[ШАГ 18] Защита от удаления категории при наличии привязанной техники...")
    r_del_cat = client.delete(f"/api/v1/categories/{created_cats['excavators']}", headers=admin_headers)
    assert r_del_cat.status_code == 400
    print(f"  ✓ Удаление заблокировано (400 Bad Request): {r_del_cat.json()['detail']}")

    print("\n" + "=" * 80)
    print("ВСЕ 18 ТЕСТОВ УСПЕШНО ПРОЙДЕНЫ! КАТАЛОГ, ФИЛЬТРЫ, RBAC И ФОТО ПОЛНОСТЬЮ ГОТОВЫ.")
    print("=" * 80)


if __name__ == "__main__":
    run_tests()
