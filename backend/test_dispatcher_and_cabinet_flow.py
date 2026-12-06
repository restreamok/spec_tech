import sys
sys.stdout.reconfigure(encoding="utf-8")

import asyncio
from datetime import date, datetime, timedelta
import io
import os
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession
from tests.pg_test_env import make_test_engine

from app.db.base import Base
from app.models.user import User, UserRole, CustomerType
from app.models.category import Category
from app.models.equipment import Equipment, DeliveryType, EquipmentStatus
from app.models.order import Order, OrderItem, OrderStatus, DocumentStatus
from app.models.invoice import Invoice, InvoiceStatus
from app.core.security import get_password_hash
from app.api.deps import get_db
from app.main import app

# Создаем изолированную базу данных PostgreSQL для этого сьюта
test_engine, _ = make_test_engine("dispatcher_cabinet_flow")
TestSessionLocal = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)


async def init_test_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with TestSessionLocal() as session:
        # 1. Пользователи
        manager = User(
            email="manager@spetsteh.by",
            hashed_password=get_password_hash("ManagerSecret2026!"),
            full_name_or_company="Чижик Никита Русланович (Диспетчер)",
            phone="+375173887799",
            role=UserRole.MANAGER,
            customer_type=CustomerType.LEGAL_ENTITY,
            is_active=True
        )
        customer1 = User(
            email="client1@stroika.by",
            hashed_password=get_password_hash("ClientPass123!"),
            full_name_or_company="ОАО «МинскПромСтрой»",
            phone="+375293334455",
            role=UserRole.CUSTOMER,
            customer_type=CustomerType.LEGAL_ENTITY,
            unp="100123456",
            is_active=True
        )
        customer2 = User(
            email="client2@belmonolit.by",
            hashed_password=get_password_hash("ClientPass123!"),
            full_name_or_company="ОДО «БелМонолит»",
            phone="+375294445566",
            role=UserRole.CUSTOMER,
            customer_type=CustomerType.LEGAL_ENTITY,
            unp="190987654",
            is_active=True
        )
        session.add_all([manager, customer1, customer2])
        await session.flush()

        # 2. Категории
        cat_exc = Category(name="Экскаваторы", slug="excavators")
        cat_crane = Category(name="Автокраны", slug="truck-cranes")
        session.add_all([cat_exc, cat_crane])
        await session.flush()

        # 3. Техника
        cat320 = Equipment(
            category_id=cat_exc.id,
            name="Гусеничный экскаватор CAT 320 GC",
            description="20-тонный тяжелый экскаватор",
            price_per_shift=750.0,
            price_per_hour=100.0,
            delivery_type=DeliveryType.LOWBOY_TRAILER,
            delivery_price=280.0,
            has_operator=True,
            allow_without_operator=True,
            operator_required_doc="Удостоверение машиниста экскаватора 6 разряда",
            specifications={"weight_kg": 20500, "bucket_m3": 1.0},
            status=EquipmentStatus.AVAILABLE
        )
        liebherr = Equipment(
            category_id=cat_crane.id,
            name="Автокран Liebherr LTM 1050-3.1",
            description="50-тонный мобильный кран",
            price_per_shift=1100.0,
            price_per_hour=150.0,
            delivery_type=DeliveryType.SELF_PROPELLED,
            delivery_price=120.0,
            has_operator=True,
            allow_without_operator=False,
            operator_required_doc=None,
            specifications={"capacity_tons": 50, "boom_length_m": 38},
            status=EquipmentStatus.AVAILABLE
        )
        session.add_all([cat320, liebherr])
        await session.commit()


async def override_get_db():
    async with TestSessionLocal() as session:
        yield session


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)


def print_step(num: int, title: str):
    print(f"\n[ШАГ {num}] {title}...")


def print_success(message: str):
    print(f"  ✓ {message}")


def login_user(email: str, password: str) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password}
    )
    if response.status_code != 200:
        raise RuntimeError(f"Не удалось авторизовать пользователя {email}: {response.text}")
    return response.json()["access_token"]


def main():
    print("=" * 80)
    print("КОМПЛЕКСНОЕ ТЕСТИРОВАНИЕ ДИСПЕТЧЕРСКОЙ (FLEET), КАБИНЕТА И UI (ДЕНЬ 9)")
    print("=" * 80)

    # Инициализация тестовой БД
    asyncio.run(init_test_db())

    # -------------------------------------------------------------------------
    # ШАГ 1: Авторизация действующих лиц системы
    # -------------------------------------------------------------------------
    print_step(1, "Авторизация Диспетчера, Клиента 1 и Клиента 2")
    manager_token = login_user("manager@spetsteh.by", "ManagerSecret2026!")
    client1_token = login_user("client1@stroika.by", "ClientPass123!")
    client2_token = login_user("client2@belmonolit.by", "ClientPass123!")

    manager_headers = {"Authorization": f"Bearer {manager_token}"}
    client1_headers = {"Authorization": f"Bearer {client1_token}"}
    client2_headers = {"Authorization": f"Bearer {client2_token}"}
    print_success("Диспетчер парка и Клиенты успешно авторизованы")

    # -------------------------------------------------------------------------
    # ШАГ 2: Тестирование генерации HTML-страниц интерфейса (Jinja2 + Tailwind)
    # -------------------------------------------------------------------------
    print_step(2, "Проверка доступности и рендеринга веб-страниц")
    
    # 1. Витрина каталога
    cat_page = client.get("/")
    assert cat_page.status_code == 200, f"Ошибка загрузки каталога: {cat_page.status_code}"
    assert "СпецТех" in cat_page.text
    assert "Гусеничный экскаватор CAT 320 GC" in cat_page.text
    print_success("Витрина каталога (GET /) успешно отрендерена: карточки техники и фильтры на месте")

    # 2. Личный кабинет (серверная авторизация)
    unauth_cab = client.get("/cabinet", follow_redirects=False)
    assert unauth_cab.status_code == 303, f"Неавторизованный запрос /cabinet должен возвращать 303, получено: {unauth_cab.status_code}"
    cab_page = client.get("/cabinet", cookies={"access_token": client1_token})
    assert cab_page.status_code == 200
    assert "Личный кабинет" in cab_page.text
    print_success("Личный кабинет (GET /cabinet) успешно защищен и отрендерен")

    # 3. Диспетчерская (серверная авторизация персонала)
    unauth_adm = client.get("/admin", follow_redirects=False)
    assert unauth_adm.status_code == 303, f"Неавторизованный запрос /admin должен возвращать 303, получено: {unauth_adm.status_code}"
    adm_page = client.get("/admin", cookies={"access_token": manager_token})
    assert adm_page.status_code == 200
    assert "Панель управления парком" in adm_page.text
    assert "<span>Загрузка парка</span>" in adm_page.text
    print_success("Диспетчерская панель (GET /admin) успешно защищена и отрендерена")

    # 4. Страница логина с демо-переключателем
    login_page = client.get("/login")
    assert login_page.status_code == 200
    assert "Демонстрационные роли" in login_page.text
    print_success("Страница входа (GET /login) с быстрыми демо-кнопками отрендерена")

    # 5. Системный эндпоинт статуса API
    api_info = client.get("/api")
    assert api_info.status_code == 200
    assert api_info.json()["status"] == "online"
    print_success("Системный информационный эндпоинт (GET /api) возвращает online")

    # -------------------------------------------------------------------------
    # ШАГ 3: Тестирование KPI-метрик парка диспетчера (GET /admin/dashboard-stats)
    # -------------------------------------------------------------------------
    print_step(3, "Проверка KPI-метрик диспетчера (Fleet аналитика парка)")
    
    # Обычный клиент не имеет доступа к аналитике парка
    cust_kpi_res = client.get("/api/v1/admin/dashboard-stats", headers=client1_headers)
    assert cust_kpi_res.status_code == 403, "Обычный клиент не должен иметь доступ к аналитике"
    print_success("Защита RBAC: клиенту заблокирован доступ к коммерческой аналитике парка (403)")

    # Диспетчер получает аналитику
    mgr_kpi_res = client.get("/api/v1/admin/dashboard-stats", headers=manager_headers)
    assert mgr_kpi_res.status_code == 200
    kpi_data = mgr_kpi_res.json()
    assert kpi_data["total_equipment"] == 2
    assert kpi_data["available_equipment"] == 2
    assert kpi_data["maintenance_equipment"] == 0
    assert kpi_data["pending_orders_count"] == 0
    print_success(f"Метрики получены: Всего={kpi_data['total_equipment']}, Свободно={kpi_data['available_equipment']}, Загрузка={kpi_data['utilization_rate']}%")

    # -------------------------------------------------------------------------
    # ШАГ 4: Оформление заказа клиентом с загрузкой удостоверения
    # -------------------------------------------------------------------------
    print_step(4, "Создание заявки на аренду без оператора с прикреплением удостоверения")
    tomorrow = (datetime.now() + timedelta(days=2)).date()
    end_date = tomorrow + timedelta(days=2)

    order_payload = {
        "site_address": "г. Минск, пр-т Победителей, 84",
        "contact_name": "Ковалев Алексей Сергеевич",
        "contact_phone": "+375293334455",
        "delivery_datetime": f"{tomorrow.isoformat()}T08:30:00",
        "customer_notes": "Подача техники строго к 08:30 утра.",
        "items": [
            {
                "equipment_id": 1,  # CAT 320 GC (аренда без машиниста)
                "start_date": tomorrow.isoformat(),
                "end_date": end_date.isoformat(),
                "without_operator": True,
                "delivery_type": "LOWBOY_TRAILER"
            }
        ]
    }

    ord_res = client.post("/api/v1/orders", json=order_payload, headers=client1_headers)
    assert ord_res.status_code == 201
    order_data = ord_res.json()
    order_id = order_data["id"]
    item_id = order_data["items"][0]["id"]
    original_total_cost = order_data["total_cost"]

    # Загружаем удостоверение машиниста
    pdf_content = b"%PDF-1.4 Mock Driver License Certificate of 6th category"
    files = {"file": ("license_cat6.pdf", io.BytesIO(pdf_content), "application/pdf")}
    upload_res = client.post(f"/api/v1/orders/{order_id}/items/{item_id}/document", files=files, headers=client1_headers)
    assert upload_res.status_code == 200
    assert upload_res.json()["items"][0]["operator_document_url"] is not None
    print_success(f"Заказ #{order_data['order_number']} создан на сумму {original_total_cost} BYN, удостоверение прикреплено")

    # -------------------------------------------------------------------------
    # ШАГ 5: Проверка и одобрение заказа диспетчером
    # -------------------------------------------------------------------------
    print_step(5, "Верификация прав машиниста и перевод заказа в APPROVED")
    # Диспетчер подтверждает права
    v_res = client.patch(
        f"/api/v1/orders/{order_id}/items/{item_id}/verify-document",
        json={"operator_document_status": "VERIFIED"},
        headers=manager_headers
    )
    assert v_res.status_code == 200
    assert v_res.json()["items"][0]["operator_document_status"] == DocumentStatus.VERIFIED.value
    print_success("Диспетчер верифицировал удостоверение машиниста (VERIFIED)")

    # Диспетчер одобряет заказ
    appr_res = client.patch(
        f"/api/v1/orders/{order_id}/status",
        json={"status": "APPROVED"},
        headers=manager_headers
    )
    assert appr_res.status_code == 200
    assert appr_res.json()["status"] == OrderStatus.APPROVED.value
    print_success(f"Заказ #{order_data['order_number']} переведен в статус APPROVED")

    # -------------------------------------------------------------------------
    # ШАГ 6: Выпуск документов (Договор, Акт, Счёт в Альфа-Банке)
    # -------------------------------------------------------------------------
    print_step(6, "Выпуск полного пакета документов (Договор, Акты, Счёт Альфа-Банка)")
    # Менеджер обновляет юридические реквизиты
    client.patch(
        f"/api/v1/orders/{order_id}/document-data",
        json={
            "contract_number": f"АР-2026/10-{order_id:04d}",
            "client_legal_name": "ОАО «МинскПромСтрой»",
            "client_unp": "100123456",
            "client_iban": "BY88 PJCB 3012 1111 2222 3333 4444"
        },
        headers=manager_headers
    )

    # Генерация PDF
    gen_res = client.post(f"/api/v1/orders/{order_id}/generate-documents", headers=manager_headers)
    assert gen_res.status_code == 200
    gen_doc_order = gen_res.json()
    assert gen_doc_order["contract_pdf_url"] is not None
    assert gen_doc_order["invoice_pdf_url"] is not None
    assert gen_doc_order["handover_act_pdf_url"] is not None
    invoice_id = gen_doc_order["invoices"][0]["id"]
    invoice_amount = gen_doc_order["invoices"][0]["amount"]
    print_success(f"Пакет PDF выпущен: Договор, Акт и Счёт на сумму {invoice_amount} BYN")

    # -------------------------------------------------------------------------
    # ШАГ 7: Инструментальный контроль водителей на объекте (без изменения цены договора)
    # -------------------------------------------------------------------------
    print_step(7, "Инструментальный контроль на объекте (моточасы и топливо без перерасчета цены)")
    inspection_payload = {
        "start_hour_meter": 1520.0,
        "start_fuel_liters": 300.0,
        "defects_notes": "Замечаний нет. Гидравлика сухая, бак опечатан, опломбирован счетчик моточасов."
    }

    insp_res = client.patch(
        f"/api/v1/orders/{order_id}/items/{item_id}/inspection",
        json=inspection_payload,
        headers=manager_headers
    )
    assert insp_res.status_code == 200
    inspected_order = insp_res.json()
    inspected_item = inspected_order["items"][0]

    assert inspected_item["start_hour_meter"] == 1520.0
    assert inspected_item["start_fuel_liters"] == 300.0
    # Проверяем незыблемость цены для заказчика
    assert inspected_order["total_cost"] == original_total_cost, "Стоимость договора не должна меняться при замере счетчиков"
    print_success(f"Замеры зафиксированы: 1520.0 м/ч, 300.0 л. Цена договора осталась строго фиксированной: {inspected_order['total_cost']} BYN")

    # -------------------------------------------------------------------------
    # ШАГ 8: Оплата счёта через Альфа-Банк и обновление KPI
    # -------------------------------------------------------------------------
    print_step(8, "Фиксация поступления оплаты в Альфа-Банке и сверка KPI")
    pay_res = client.patch(
        f"/api/v1/invoices/{invoice_id}/pay",
        json={
            "payment_method": "Безналичный банковский перевод через ЗАО «Альфа-Банк»",
            "manager_notes": "П/п № 943 от 15.10.2026. Оплата поступила на р/с BY45 ALFA..."
        },
        headers=manager_headers
    )
    assert pay_res.status_code == 200
    assert pay_res.json()["status"] == InvoiceStatus.PAID.value

    # Проверяем KPI после оплаты
    stats_after_pay = client.get("/api/v1/admin/dashboard-stats", headers=manager_headers).json()
    assert stats_after_pay["total_revenue"] >= invoice_amount
    print_success(f"Оплата проведена. KPI Выручка в Альфа-Банке: {stats_after_pay['total_revenue']} BYN")

    # -------------------------------------------------------------------------
    # ШАГ 9: Управление техническим обслуживанием парка (MAINTENANCE)
    # -------------------------------------------------------------------------
    print_step(9, "Перевод техники в статус ТО / Ремонт (MAINTENANCE) и проверка блокировок")
    
    # Отправляем автокран Liebherr на ТО
    maint_payload = {
        "status": "MAINTENANCE",
        "notes": "Плановая замена гидравлического масла, фильтров и троса лебедки"
    }
    maint_res = client.patch("/api/v1/admin/equipment/2/maintenance", json=maint_payload, headers=manager_headers)
    assert maint_res.status_code == 200
    eq2_updated = maint_res.json()
    assert eq2_updated["status"] == EquipmentStatus.MAINTENANCE.value
    assert "Плановая замена" in eq2_updated["specifications"]["maintenance_notes"]
    print_success("Автокран Liebherr переведен в статус MAINTENANCE, сервисные пометки сохранены")

    # Проверяем check-availability: должно вернуть available=False
    avail_res = client.get(
        f"/api/v1/orders/check-availability?equipment_id=2&start_date={tomorrow.isoformat()}&end_date={end_date.isoformat()}"
    )
    assert avail_res.status_code == 200
    avail_data = avail_res.json()
    assert avail_data["available"] is False
    assert "техническом обслуживании" in avail_data["reason"]
    print_success(f"check-availability заблокировал занятую ремонтом технику: {avail_data['reason']}")

    # Попытка оформить заказ на машину на ТО должна отклониться
    order_maint_fail = client.post(
        "/api/v1/orders",
        json={
            "site_address": "г. Минск, ул. Орловская, 58",
            "contact_name": "Тест",
            "contact_phone": "+375293334455",
            "delivery_datetime": f"{tomorrow.isoformat()}T09:00:00",
            "items": [
                {
                    "equipment_id": 2,
                    "start_date": tomorrow.isoformat(),
                    "end_date": end_date.isoformat(),
                    "without_operator": False,
                    "delivery_type": "SELF_PROPELLED"
                }
            ]
        },
        headers=client1_headers
    )
    assert order_maint_fail.status_code == 400
    assert "техническом обслуживании" in order_maint_fail.json()["detail"]
    print_success("Попытка бронирования машины на ТО заблокирована с ошибкой 400 Bad Request")

    # Возвращаем автокран в строй
    restore_res = client.patch(
        "/api/v1/admin/equipment/2/maintenance",
        json={"status": "AVAILABLE"},
        headers=manager_headers
    )
    assert restore_res.status_code == 200
    assert restore_res.json()["status"] == EquipmentStatus.AVAILABLE.value
    print_success("Автокран успешно возвращен в строй (AVAILABLE)")

    # -------------------------------------------------------------------------
    # ШАГ 10: Шахматка занятости техники (GET /admin/schedule-timeline)
    # -------------------------------------------------------------------------
    print_step(10, "Проверка шахматки занятости парка спецтехники (Schedule Timeline)")
    timeline_res = client.get("/api/v1/admin/schedule-timeline", headers=manager_headers)
    assert timeline_res.status_code == 200
    timeline = timeline_res.json()
    assert len(timeline) >= 2

    cat320_timeline = next(t for t in timeline if t["equipment_id"] == 1)
    assert len(cat320_timeline["bookings"]) >= 1
    booking_entry = cat320_timeline["bookings"][0]
    assert booking_entry["order_id"] == order_id
    assert "ОАО «МинскПромСтрой»" in booking_entry["client_name"]
    print_success(f"Шахматка подтверждена: экскаватор CAT 320 занят заказом #{booking_entry['order_number']} на объекте '{booking_entry['site_address']}'")

    # -------------------------------------------------------------------------
    # ШАГ 11: Завершение жизненного цикла заказа
    # -------------------------------------------------------------------------
    print_step(11, "Перевод заказа: APPROVED -> IN_PROGRESS -> COMPLETED")
    # Перевод в работу
    client.patch(f"/api/v1/orders/{order_id}/status", json={"status": "IN_PROGRESS"}, headers=manager_headers)
    # Завершение
    comp_res = client.patch(f"/api/v1/orders/{order_id}/status", json={"status": "COMPLETED"}, headers=manager_headers)
    assert comp_res.status_code == 200
    assert comp_res.json()["status"] == OrderStatus.COMPLETED.value
    print_success(f"Заказ #{order_data['order_number']} переведен в статус COMPLETED")

    print("\n" + "=" * 80)
    print("ВСЕ 11 ШАГОВ ТЕСТИРОВАНИЯ ДНЯ 9 УСПЕШНО ПРОЙДЕНЫ!")
    print("ДИСПЕТЧЕРСКАЯ FLEET, КАБИНЕТ, ИНТЕРФЕЙС И УПРАВЛЕНИЕ ТО ПОЛНОСТЬЮ ГОТОВЫ.")
    print("=" * 80)


if __name__ == "__main__":
    main()
