import sys
sys.stdout.reconfigure(encoding="utf-8")

import asyncio
from datetime import date, datetime, timedelta, timezone
import io
import os
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.user import User, UserRole, CustomerType
from app.models.category import Category
from app.models.equipment import Equipment, DeliveryType, EquipmentStatus
from app.models.order import Order, OrderItem, OrderStatus, DocumentStatus
from app.core.security import get_password_hash
from app.api.deps import get_db
from app.main import app

# Создаем изолированную базу данных SQLite в памяти с StaticPool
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

    async with TestSessionLocal() as session:
        # 1. Пользователи
        admin_user = User(
            email="manager@spetsteh.by",
            hashed_password=get_password_hash("ManagerSecret2026!"),
            full_name_or_company="Иванов Петр (Диспетчер)",
            phone="+375291110022",
            role=UserRole.MANAGER,
            customer_type=CustomerType.LEGAL_ENTITY,
            is_active=True
        )
        customer1 = User(
            email="client1@stroika.by",
            hashed_password=get_password_hash("ClientPass123!"),
            full_name_or_company="ООО 'МинскСтройКомплект'",
            phone="+375293334455",
            role=UserRole.CUSTOMER,
            customer_type=CustomerType.LEGAL_ENTITY,
            is_active=True
        )
        customer2 = User(
            email="client2@belmonolit.by",
            hashed_password=get_password_hash("ClientPass123!"),
            full_name_or_company="ОДО 'БелМонолит'",
            phone="+375294445566",
            role=UserRole.CUSTOMER,
            customer_type=CustomerType.LEGAL_ENTITY,
            is_active=True
        )
        session.add_all([admin_user, customer1, customer2])
        await session.flush()

        # 2. Категории
        cat_exc = Category(name="Экскаваторы", slug="excavators")
        cat_crane = Category(name="Автовышки", slug="aerial-platforms")
        session.add_all([cat_exc, cat_crane])
        await session.flush()

        # 3. Техника
        # CAT 320: разрешена аренда без оператора
        cat320 = Equipment(
            category_id=cat_exc.id,
            name="Гусеничный экскаватор CAT 320 GC",
            description="Тяжелый 20-тонный экскаватор",
            price_per_shift=750.0,
            price_per_hour=100.0,
            delivery_type=DeliveryType.LOWBOY_TRAILER,
            delivery_price=280.0,
            has_operator=True,
            allow_without_operator=True,
            operator_required_doc="Удостоверение машиниста экскаватора 6 разряда",
            specifications={"weight_kg": 20500},
            status=EquipmentStatus.AVAILABLE
        )
        # JCB 220: аренда без оператора ЗАПРЕЩЕНА
        jcb220 = Equipment(
            category_id=cat_exc.id,
            name="Гусеничный экскаватор JCB JS220",
            description="22-тонный экскаватор строго с оператором компании",
            price_per_shift=720.0,
            price_per_hour=95.0,
            delivery_type=DeliveryType.LOWBOY_TRAILER,
            delivery_price=280.0,
            has_operator=True,
            allow_without_operator=False,
            operator_required_doc=None,
            specifications={"weight_kg": 21900},
            status=EquipmentStatus.AVAILABLE
        )
        # ВС-22: автовышка
        vs22 = Equipment(
            category_id=cat_crane.id,
            name="Автовышка ВС-22",
            description="Коленчатый автогидроподъемник 22 метра",
            price_per_shift=480.0,
            price_per_hour=65.0,
            delivery_type=DeliveryType.SELF_PROPELLED,
            delivery_price=70.0,
            has_operator=True,
            allow_without_operator=False,
            operator_required_doc=None,
            specifications={"height_m": 22},
            status=EquipmentStatus.AVAILABLE
        )
        session.add_all([cat320, jcb220, vs22])
        await session.commit()


async def override_get_db():
    async with TestSessionLocal() as session:
        yield session


app.dependency_overrides[get_db] = override_get_db


def run_tests():
    asyncio.run(init_test_db())
    client = TestClient(app)

    print("=" * 80)
    print("КОМПЛЕКСНОЕ ТЕСТИРОВАНИЕ МОДУЛЯ БРОНИРОВАНИЯ И ЗАЯВОК НА АРЕНДУ (ДЕНЬ 7)")
    print("=" * 80)

    # 1. Авторизация пользователей
    print("\n[ШАГ 1] Авторизация Менеджера, Клиента 1 и Клиента 2...")
    r_mgr = client.post("/api/v1/auth/login", json={"email": "manager@spetsteh.by", "password": "ManagerSecret2026!"})
    mgr_headers = {"Authorization": f"Bearer {r_mgr.json()['access_token']}"}

    r_c1 = client.post("/api/v1/auth/login", json={"email": "client1@stroika.by", "password": "ClientPass123!"})
    c1_headers = {"Authorization": f"Bearer {r_c1.json()['access_token']}"}

    r_c2 = client.post("/api/v1/auth/login", json={"email": "client2@belmonolit.by", "password": "ClientPass123!"})
    c2_headers = {"Authorization": f"Bearer {r_c2.json()['access_token']}"}
    print("  ✓ Все 3 учетные записи успешно авторизованы")

    # 2. Получение ID техники
    r_equip = client.get("/api/v1/equipment")
    equip_items = r_equip.json()["items"]
    equip_map = {e["name"]: e["id"] for e in equip_items}
    cat320_id = equip_map["Гусеничный экскаватор CAT 320 GC"]
    jcb220_id = equip_map["Гусеничный экскаватор JCB JS220"]
    vs22_id = equip_map["Автовышка ВС-22"]

    # 3. Онлайн-калькулятор стоимости (POST /api/v1/orders/calculate-cost)
    print("\n[ШАГ 2] Тестирование калькулятора стоимости аренды (POST /api/v1/orders/calculate-cost)...")
    d_start = (date.today() + timedelta(days=2)).isoformat()
    d_end = (date.today() + timedelta(days=4)).isoformat()  # 3 смены
    calc_payload = {
        "items": [
            {"equipment_id": cat320_id, "start_date": d_start, "end_date": d_end, "without_operator": True},
            {"equipment_id": vs22_id, "start_date": d_start, "end_date": (date.today() + timedelta(days=3)).isoformat(), "without_operator": False} # 2 смены
        ]
    }
    r_calc = client.post("/api/v1/orders/calculate-cost", json=calc_payload)
    assert r_calc.status_code == 200, f"Calc failed: {r_calc.text}"
    calc_res = r_calc.json()
    # CAT: 3 смены * 750 + 280 = 2530
    # ВС-22: 2 смены * 480 + 70 = 1030
    # Итого: 2530 + 1030 = 3560
    assert calc_res["total_cost"] == 3560.0, f"Expected 3560.0, got {calc_res['total_cost']}"
    assert calc_res["requires_documents"] is True, "Должен требоваться документ для CAT 320 без оператора"
    print(f"  ✓ Калькулятор верно рассчитал смету: смены={calc_res['total_shifts_cost']}, доставка={calc_res['total_delivery_cost']}, итого={calc_res['total_cost']} BYN")

    # 4. Проверка запрета аренды без оператора на JCB 220
    print("\n[ШАГ 3] Проверка запрета аренды без оператора на защищенную технику...")
    r_calc_bad = client.post("/api/v1/orders/calculate-cost", json={
        "items": [{"equipment_id": jcb220_id, "start_date": d_start, "end_date": d_end, "without_operator": True}]
    })
    assert r_calc_bad.status_code == 400
    print(f"  ✓ Защита сработала: {r_calc_bad.json()['detail']}")

    # 5. Проверка доступности техники (GET /api/v1/orders/check-availability)
    print("\n[ШАГ 4] Проверка доступности техники до создания брони...")
    r_avail = client.get(f"/api/v1/orders/check-availability?equipment_id={cat320_id}&start_date={d_start}&end_date={d_end}")
    assert r_avail.status_code == 200
    assert r_avail.json()["available"] is True
    print("  ✓ Техника CAT 320 свободна на выбранные даты")

    # 6. Создание заказа Клиентом 1
    print("\n[ШАГ 5] Оформление заявки на аренду Клиентом 1 (POST /api/v1/orders)...")
    deliv_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    order_create_payload = {
        "site_address": "г. Минск, проспект Дзержинского, 104 (ЖК Мегаполис)",
        "contact_name": "Сидоров Виктор Михайлович (Прораб)",
        "contact_phone": "+375297776655",
        "delivery_datetime": deliv_time,
        "customer_notes": "Заезд со стороны улицы Семашко, требуется пропуск на КПП",
        "items": [
            {"equipment_id": cat320_id, "start_date": d_start, "end_date": d_end, "without_operator": True},
            {"equipment_id": vs22_id, "start_date": d_start, "end_date": (date.today() + timedelta(days=3)).isoformat(), "without_operator": False}
        ]
    }
    r_create = client.post("/api/v1/orders", json=order_create_payload, headers=c1_headers)
    assert r_create.status_code == 201, f"Create order failed: {r_create.text}"
    order_data = r_create.json()
    order_id = order_data["id"]
    order_number = order_data["order_number"]
    assert order_data["status"] == "UNDER_REVIEW", f"Ожидался UNDER_REVIEW из-за необходимости проверки прав, получен {order_data['status']}"
    assert len(order_data["items"]) == 2
    assert order_data["total_cost"] == 3560.0
    print(f"  ✓ Создан заказ #{order_number} (id={order_id}) на сумму {order_data['total_cost']} BYN со статусом '{order_data['status']}'")

    # Находим позицию CAT 320 в заказе
    cat_item = next(it for it in order_data["items"] if it["equipment_id"] == cat320_id)
    cat_item_id = cat_item["id"]
    assert cat_item["without_operator"] is True
    assert cat_item["operator_document_status"] == "PENDING_REVIEW"

    # 7. Загрузка подтверждающего удостоверения к позиции заказа
    print("\n[ШАГ 6] Загрузка удостоверения машиниста к позиции заказа Клиентом 1...")
    fake_doc_bytes = b"%PDF-1.4 Mock Tractor Machinist License Certificate"
    doc_files = {"file": ("license_cat6.pdf", io.BytesIO(fake_doc_bytes), "application/pdf")}
    r_upload_doc = client.post(
        f"/api/v1/orders/{order_id}/items/{cat_item_id}/document",
        files=doc_files,
        headers=c1_headers
    )
    assert r_upload_doc.status_code == 200, f"Doc upload failed: {r_upload_doc.text}"
    updated_order = r_upload_doc.json()
    updated_item = next(it for it in updated_order["items"] if it["id"] == cat_item_id)
    assert "/static/uploads/documents/" in updated_item["operator_document_url"]
    assert updated_item["operator_document_status"] == "PENDING_REVIEW"
    print(f"  ✓ Документ успешно прикреплен: {updated_item['operator_document_url']}")

    # 8. Попытка Клиента 2 загрузить документ к чужому заказу (403)
    print("\n[ШАГ 7] Проверка изоляции прав: Клиент 2 пытается загрузить файл в чужой заказ (403)...")
    r_hack_doc = client.post(
        f"/api/v1/orders/{order_id}/items/{cat_item_id}/document",
        files=doc_files,
        headers=c2_headers
    )
    assert r_hack_doc.status_code == 403
    print(f"  ✓ Защита сработала: чужой заказ недоступен (403 Forbidden)")

    # 9. Попытка одобрить заказ менеджером ДО проверки документов (должен отказать 400)
    print("\n[ШАГ 8] Проверка бизнес-правила: Попытка одобрить заказ с неподтвержденным документом (400)...")
    r_bad_approve = client.patch(
        f"/api/v1/orders/{order_id}/status",
        json={"status": "APPROVED"},
        headers=mgr_headers
    )
    assert r_bad_approve.status_code == 400
    print(f"  ✓ Система корректно заблокировала одобрение: {r_bad_approve.json()['detail']}")

    # 10. Менеджер проверяет и утверждает квалификационный документ
    print("\n[ШАГ 9] Верификация удостоверения машиниста менеджером...")
    r_verify = client.patch(
        f"/api/v1/orders/{order_id}/items/{cat_item_id}/verify-document",
        json={"operator_document_status": "VERIFIED", "manager_notes": "Удостоверение машиниста 6 разряда подлинное, стаж подтвержден"},
        headers=mgr_headers
    )
    assert r_verify.status_code == 200
    assert next(it for it in r_verify.json()["items"] if it["id"] == cat_item_id)["operator_document_status"] == "VERIFIED"
    print("  ✓ Документ позиции успешно верифицирован менеджером (VERIFIED)")

    # 11. Одобрение заказа менеджером (APPROVED)
    print("\n[ШАГ 10] Одобрение заказа менеджером после подтверждения документов...")
    r_approve = client.patch(
        f"/api/v1/orders/{order_id}/status",
        json={"status": "APPROVED", "manager_notes": "Заказ согласован, техника забронирована на складе"},
        headers=mgr_headers
    )
    assert r_approve.status_code == 200
    assert r_approve.json()["status"] == "APPROVED"
    print(f"  ✓ Заказ #{order_number} переведен в статус APPROVED")

    # 12. Проверка защиты от наложения дат (Overlapping Booking Protection)
    print("\n[ШАГ 11] Проверка защиты от пересечения дат: Клиент 2 пытается забронировать ту же технику...")
    r_c2_conflict = client.post("/api/v1/orders", json={
        "site_address": "г. Минск, ул. Притыцкого, 88",
        "contact_name": "Козлов А. В.",
        "contact_phone": "+375298889911",
        "delivery_datetime": deliv_time,
        "items": [
            {"equipment_id": cat320_id, "start_date": d_start, "end_date": d_end, "without_operator": False}
        ]
    }, headers=c2_headers)
    assert r_c2_conflict.status_code == 409, f"Expected 409, got {r_c2_conflict.status_code}"
    conflict_detail = r_c2_conflict.json()["detail"]
    assert conflict_detail["code"] == "BOOKING_CONFLICT"
    assert conflict_detail["conflict_order_id"] == order_id
    print(f"  ✓ Коллизия предотвращена (409 Conflict): {conflict_detail['message']}")

    # 13. Проверка эндпоинта check-availability для занятой техники
    print("\n[ШАГ 12] Проверка check-availability для занятой техники...")
    r_check_busy = client.get(f"/api/v1/orders/check-availability?equipment_id={cat320_id}&start_date={d_start}&end_date={d_end}")
    assert r_check_busy.status_code == 200
    assert r_check_busy.json()["available"] is False
    assert r_check_busy.json()["conflict_order_id"] == order_id
    print(f"  ✓ Эндпоинт подтвердил занятость: available=False (конфликт с заказом #{order_id})")

    # 14. Просмотр списка заказов с фильтрацией и разграничением прав
    print("\n[ШАГ 13] Проверка разграничения списков заказов (клиент vs менеджер)...")
    # Клиент 1 видит 1 свой заказ
    r_c1_list = client.get("/api/v1/orders", headers=c1_headers)
    assert r_c1_list.status_code == 200
    assert r_c1_list.json()["total"] == 1

    # Клиент 2 видит 0 заказов
    r_c2_list = client.get("/api/v1/orders", headers=c2_headers)
    assert r_c2_list.status_code == 200
    assert r_c2_list.json()["total"] == 0

    # Менеджер видит все заказы
    r_mgr_list = client.get("/api/v1/orders", headers=mgr_headers)
    assert r_mgr_list.status_code == 200
    assert r_mgr_list.json()["total"] >= 1
    print(f"  ✓ Разграничение заказов работает корректно: клиент видит только свои заявки")

    # 15. Проверка отмены заказа клиентом (POST /api/v1/orders/{id}/cancel)
    print("\n[ШАГ 14] Создание и отмена тестового заказа клиентом...")
    future_start = (date.today() + timedelta(days=10)).isoformat()
    future_end = (date.today() + timedelta(days=11)).isoformat()
    r_temp_order = client.post("/api/v1/orders", json={
        "site_address": "Минский р-н, д. Боровляны, ул. 40 лет Победы",
        "contact_name": "Павлов И. Г.",
        "contact_phone": "+375291234567",
        "delivery_datetime": (datetime.now(timezone.utc) + timedelta(days=10)).isoformat(),
        "items": [
            {"equipment_id": vs22_id, "start_date": future_start, "end_date": future_end, "without_operator": False}
        ]
    }, headers=c1_headers)
    assert r_temp_order.status_code == 201
    temp_id = r_temp_order.json()["id"]

    # Отменяем
    r_cancel = client.post(f"/api/v1/orders/{temp_id}/cancel", headers=c1_headers)
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"
    print(f"  ✓ Клиент успешно отменил свой заказ #{temp_id} (статус CANCELLED)")

    # 16. Завершение рабочего цикла первого заказа менеджером: IN_PROGRESS -> COMPLETED
    print("\n[ШАГ 15] Завершение жизненного цикла заказа: IN_PROGRESS -> COMPLETED...")
    r_prog = client.patch(
        f"/api/v1/orders/{order_id}/status",
        json={"status": "IN_PROGRESS", "manager_notes": "Техника доставлена на объект, смена началась"},
        headers=mgr_headers
    )
    assert r_prog.status_code == 200
    assert r_prog.json()["status"] == "IN_PROGRESS"

    r_comp = client.patch(
        f"/api/v1/orders/{order_id}/status",
        json={"status": "COMPLETED", "manager_notes": "Работы завершены, техника возвращена на базу без повреждений"},
        headers=mgr_headers
    )
    assert r_comp.status_code == 200
    assert r_comp.json()["status"] == "COMPLETED"
    print("  ✓ Заказ успешно переведен в IN_PROGRESS, а затем в COMPLETED")

    print("\n" + "=" * 80)
    print("ВСЕ 15 ТЕСТОВ ДНЯ 7 УСПЕШНО ПРОЙДЕНЫ! БРОНИРОВАНИЕ И РАСЧЁТЫ РАБОТАЮТ БЕЗУПРЕЧНО.")
    print("=" * 80)


if __name__ == "__main__":
    run_tests()
