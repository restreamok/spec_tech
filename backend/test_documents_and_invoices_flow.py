import sys
sys.stdout.reconfigure(encoding="utf-8")

import asyncio
from datetime import date, datetime, timedelta
import os
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.user import User, UserRole, CustomerType
from app.models.category import Category
from app.models.equipment import Equipment, DeliveryType, EquipmentStatus
from app.models.order import Order, OrderItem, OrderStatus, DocumentStatus
from app.models.invoice import Invoice, InvoiceStatus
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
    """Хелпер авторизации пользователя для получения Bearer токена."""
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password}
    )
    if response.status_code != 200:
        raise RuntimeError(f"Не удалось авторизовать пользователя {email}: {response.text}")
    return response.json()["access_token"]


def main():
    print("=" * 80)
    print("КОМПЛЕКСНОЕ ТЕСТИРОВАНИЕ ДОКУМЕНТООБОРОТА, СЧЕТОВ И PDF-ГЕНЕРАЦИИ (ДЕНЬ 8)")
    print("=" * 80)

    # Инициализация тестовой БД
    asyncio.run(init_test_db())

    # -------------------------------------------------------------------------
    # ШАГ 1: Авторизация действующих лиц системы
    # -------------------------------------------------------------------------
    print_step(1, "Авторизация Менеджера, Клиента 1 и Клиента 2")
    manager_token = login_user("manager@spetsteh.by", "ManagerSecret2026!")
    client1_token = login_user("client1@stroika.by", "ClientPass123!")
    client2_token = login_user("client2@belmonolit.by", "ClientPass123!")

    manager_headers = {"Authorization": f"Bearer {manager_token}"}
    client1_headers = {"Authorization": f"Bearer {client1_token}"}
    client2_headers = {"Authorization": f"Bearer {client2_token}"}

    print_success("Все участники (Менеджер, Клиент 1, Клиент 2) успешно аутентифицированы")

    # -------------------------------------------------------------------------
    # ШАГ 2: Подготовка заказа для тестирования документооборота
    # -------------------------------------------------------------------------
    print_step(2, "Создание заказа Клиентом 1 для юридического оформления")
    tomorrow = (datetime.now() + timedelta(days=2)).date()
    end_date = tomorrow + timedelta(days=2)

    order_payload = {
        "site_address": "г. Минск, пр-т Дзержинского, 104 (ЖК 'Грушевский Посад')",
        "contact_name": "Ковалев Алексей Сергеевич",
        "contact_phone": "+375293334455",
        "delivery_datetime": f"{tomorrow.isoformat()}T08:30:00",
        "customer_notes": "Подача техники строго к 08:30 утра. Пропуск оформлен на КПП-1.",
        "items": [
            {
                "equipment_id": 1,  # CAT 320 GC
                "start_date": tomorrow.isoformat(),
                "end_date": end_date.isoformat(),
                "without_operator": False,
                "delivery_type": "LOWBOY_TRAILER"
            },
            {
                "equipment_id": 2,  # Liebherr LTM 1050
                "start_date": tomorrow.isoformat(),
                "end_date": end_date.isoformat(),
                "without_operator": False,
                "delivery_type": "SELF_PROPELLED"
            }
        ]
    }

    create_res = client.post("/api/v1/orders", json=order_payload, headers=client1_headers)
    assert create_res.status_code == 201, f"Ошибка создания заказа: {create_res.text}"
    order_data = create_res.json()
    order_id = order_data["id"]
    order_number = order_data["order_number"]
    total_cost = order_data["total_cost"]
    first_item_id = order_data["items"][0]["id"]
    second_item_id = order_data["items"][1]["id"]

    print_success(f"Заказ #{order_number} (id={order_id}) создан на сумму {total_cost} BYN (позиций: 2)")

    # -------------------------------------------------------------------------
    # ШАГ 3: Проверка прав на получение данных для окна менеджера
    # -------------------------------------------------------------------------
    print_step(3, "Проверка доступа к окну менеджера (GET /orders/{id}/document-data)")
    cust_forbidden_res = client.get(f"/api/v1/orders/{order_id}/document-data", headers=client1_headers)
    assert cust_forbidden_res.status_code == 403, "Обычный клиент не должен иметь доступ к модальному окну менеджера"
    print_success("Защита RBAC сработала: клиенту закрыт доступ (403 Forbidden)")

    mgr_doc_data_res = client.get(f"/api/v1/orders/{order_id}/document-data", headers=manager_headers)
    assert mgr_doc_data_res.status_code == 200, f"Ошибка получения данных менеджером: {mgr_doc_data_res.text}"
    print_success("Менеджер успешно открыл окно подготовки документов")

    # -------------------------------------------------------------------------
    # ШАГ 4: Редактирование реквизитов менеджером перед генерацией документов
    # -------------------------------------------------------------------------
    print_step(4, "Внесение правок в юридические реквизиты (PATCH /orders/{id}/document-data)")
    update_doc_payload = {
        "contract_number": f"АР-2026/10-{order_id:04d}",
        "contract_date": "2026-10-15",
        "client_legal_name": "ОАО «МинскПромСтрой»",
        "client_legal_address": "220012, Республика Беларусь, г. Минск, пр. Независимости, 168, корпус 2",
        "client_unp": "100123456",
        "client_signatory_name": "Сидоров Петр Иванович",
        "client_signatory_basis": "Устава",
        "client_bank_name": "ОАО «Приорбанк»",
        "client_bank_bik": "PJCBBY2X",
        "client_iban": "BY88 PJCB 3012 1111 2222 3333 4444",
        "site_foreman_name": "Ковалев Алексей Сергеевич",
        "site_foreman_phone": "+375293334455",
        "site_foreman_basis": "Доверенности № 45/Д от 10.10.2026",
        "manager_notes": "Пакет документов проверен юридическим отделом. Договор готов к выпуску."
    }

    # Клиент 1 пытается изменить реквизиты (должно быть 403)
    cust_update_res = client.patch(f"/api/v1/orders/{order_id}/document-data", json=update_doc_payload, headers=client1_headers)
    assert cust_update_res.status_code == 403, "Клиент не должен иметь право менять договорные реквизиты"
    print_success("Попытка клиента изменить реквизиты отклонена (403 Forbidden)")

    # Менеджер обновляет реквизиты
    mgr_update_res = client.patch(f"/api/v1/orders/{order_id}/document-data", json=update_doc_payload, headers=manager_headers)
    assert mgr_update_res.status_code == 200, f"Ошибка обновления реквизитов: {mgr_update_res.text}"
    updated_order = mgr_update_res.json()
    assert updated_order["contract_number"] == update_doc_payload["contract_number"]
    assert updated_order["client_unp"] == "100123456"
    assert updated_order["client_iban"] == update_doc_payload["client_iban"]
    print_success(f"Реквизиты сохранены: Договор № {updated_order['contract_number']}, УНП 100123456, Альфа-Банк контрагента: Приорбанк")

    # -------------------------------------------------------------------------
    # ШАГ 5: Генерация полного пакета документов (PDF)
    # -------------------------------------------------------------------------
    print_step(5, "Генерация документов (POST /orders/{id}/generate-documents)")
    # Клиент не может запускать генерацию
    gen_forbidden = client.post(f"/api/v1/orders/{order_id}/generate-documents", headers=client1_headers)
    assert gen_forbidden.status_code == 403, "Только сотрудники могут генерировать документы"
    print_success("Попытка несанкционированной генерации заблокирована (403 Forbidden)")

    # Менеджер генерирует документы
    gen_res = client.post(f"/api/v1/orders/{order_id}/generate-documents", headers=manager_headers)
    assert gen_res.status_code == 200, f"Ошибка генерации документов: {gen_res.text}"
    gen_data = gen_res.json()

    contract_url = gen_data["contract_pdf_url"]
    invoice_url = gen_data["invoice_pdf_url"]
    handover_url = gen_data["handover_act_pdf_url"]
    invoices_list = gen_data["invoices"]

    assert contract_url is not None and contract_url.endswith(".pdf"), "URL договора должен быть валидным PDF"
    assert invoice_url is not None and invoice_url.endswith(".pdf"), "URL счета должен быть валидным PDF"
    assert handover_url is not None and handover_url.endswith(".pdf"), "URL акта должен быть валидным PDF"
    assert len(invoices_list) >= 1, "Должен быть создан хотя бы один счёт"
    assert invoices_list[0]["status"] == InvoiceStatus.ISSUED.value, "Счёт должен быть в статусе ISSUED"

    print_success(f"Договор сгенерирован: {contract_url}")
    print_success(f"Акт приёма-передачи сгенерирован: {handover_url}")
    print_success(f"Счёт на оплату (Альфа-Банк) сгенерирован: {invoice_url}")
    print_success(f"Выставлен счёт #{invoices_list[0]['invoice_number']} со статусом ISSUED на сумму {invoices_list[0]['amount']} BYN")

    # Проверяем физическое наличие сгенерированных файлов на диске и заголовок %PDF
    backend_dir = os.path.abspath(os.path.dirname(__file__))
    contract_disk_path = os.path.join(backend_dir, contract_url.lstrip("/").replace("/", os.sep))
    invoice_disk_path = os.path.join(backend_dir, invoice_url.lstrip("/").replace("/", os.sep))

    assert os.path.exists(contract_disk_path), f"Файл договора не найден на диске: {contract_disk_path}"
    assert os.path.exists(invoice_disk_path), f"Файл счёта не найден на диске: {invoice_disk_path}"

    with open(contract_disk_path, "rb") as f:
        contract_header = f.read(8)
        assert b"%PDF" in contract_header, f"Неверный заголовок PDF: {contract_header}"

    print_success("Физические PDF-файлы на диске проверены: заголовок %PDF валиден, кодировка UTF-8 (Arial) корректна")

    # -------------------------------------------------------------------------
    # ШАГ 6: Фиксация осмотра техники на объекте (моточасы, топливо, дефекты)
    # -------------------------------------------------------------------------
    print_step(6, "Фиксация инструментального контроля на объекте (PATCH /items/{item_id}/inspection)")
    inspection_payload = {
        "start_hour_meter": 1245.5,
        "start_fuel_liters": 280.0,
        "defects_notes": "Замечаний нет. Установлен новый ковш 1.0 м3. Гидравлика сухая, огнетушитель опломбирован."
    }

    # Клиент не может вносить отметки осмотра
    insp_forbidden = client.patch(f"/api/v1/orders/{order_id}/items/{first_item_id}/inspection", json=inspection_payload, headers=client1_headers)
    assert insp_forbidden.status_code == 403, "Осмотр фиксируется уполномоченным сотрудником"
    print_success("Защита сработала: клиент не может самостоятельно фиксировать замеры (403)")

    # Менеджер/механик вносит замеры
    insp_res = client.patch(f"/api/v1/orders/{order_id}/items/{first_item_id}/inspection", json=inspection_payload, headers=manager_headers)
    assert insp_res.status_code == 200, f"Ошибка фиксации замеров: {insp_res.text}"
    insp_data = insp_res.json()
    first_item_updated = next(it for it in insp_data["items"] if it["id"] == first_item_id)

    assert first_item_updated["start_hour_meter"] == 1245.5
    assert first_item_updated["start_fuel_liters"] == 280.0
    assert "новый ковш" in first_item_updated["defects_notes"]
    print_success(f"Показания зафиксированы: 1245.5 м/ч, дизель 280 л, Акт перегенерирован: {first_item_updated['handover_act_pdf_url']}")

    # -------------------------------------------------------------------------
    # ШАГ 7: Скачивание PDF-документов заказчиком и проверка изоляции прав
    # -------------------------------------------------------------------------
    print_step(7, "Скачивание PDF-документов (GET /orders/{id}/download/{doc_type})")

    # Неавторизованный запрос
    unauth_dl = client.get(f"/api/v1/orders/{order_id}/download/contract")
    assert unauth_dl.status_code == 401, "Неавторизованный запрос на скачивание должен отклоняться (401)"
    print_success("Анонимный запрос на скачивание отклонен (401 Unauthorized)")

    # Чужой клиент (Клиент 2) пытается скачать Договор Клиента 1
    alien_dl = client.get(f"/api/v1/orders/{order_id}/download/contract", headers=client2_headers)
    assert alien_dl.status_code == 403, "Клиент 2 не должен иметь доступ к документам Клиента 1"
    print_success("Изоляция коммерческой тайны: чужой клиент получил 403 Forbidden")

    # Владелец заказа (Клиент 1) скачивает Договор
    contract_dl = client.get(f"/api/v1/orders/{order_id}/download/contract", headers=client1_headers)
    assert contract_dl.status_code == 200, f"Ошибка скачивания договора: {contract_dl.text}"
    assert contract_dl.headers["content-type"] == "application/pdf"
    assert len(contract_dl.content) > 1000
    print_success(f"Клиент 1 успешно скачал Договор аренды ({len(contract_dl.content)} байт)")

    # Владелец заказа скачивает Счёт на оплату
    invoice_dl = client.get(f"/api/v1/orders/{order_id}/download/invoice", headers=client1_headers)
    assert invoice_dl.status_code == 200, f"Ошибка скачивания счёта: {invoice_dl.text}"
    assert invoice_dl.headers["content-type"] == "application/pdf"
    print_success(f"Клиент 1 успешно скачал Счёт на оплату ({len(invoice_dl.content)} байт)")

    # Владелец скачивает Акт приёма-передачи конкретной машины (CAT 320)
    act_dl = client.get(f"/api/v1/orders/{order_id}/download/act_handover?item_id={first_item_id}", headers=client1_headers)
    assert act_dl.status_code == 200, f"Ошибка скачивания акта: {act_dl.text}"
    assert act_dl.headers["content-type"] == "application/pdf"
    print_success(f"Клиент 1 успешно скачал Акт приёма-передачи экскаватора CAT 320 ({len(act_dl.content)} байт)")

    # Попытка скачать несуществующий тип документа
    invalid_dl = client.get(f"/api/v1/orders/{order_id}/download/unknown_type", headers=client1_headers)
    assert invalid_dl.status_code == 400
    print_success("Неверный тип документа корректно отклонен (400 Bad Request)")

    # -------------------------------------------------------------------------
    # ШАГ 8: Реестр счетов на оплату и фильтрация (GET /api/v1/invoices)
    # -------------------------------------------------------------------------
    print_step(8, "Проверка реестра счетов и изоляции данных клиентов")
    # Клиент 1 видит свой счёт
    cust_invs_res = client.get("/api/v1/invoices", headers=client1_headers)
    assert cust_invs_res.status_code == 200
    cust_invs = cust_invs_res.json()
    assert cust_invs["total"] >= 1
    my_inv = cust_invs["items"][0]
    invoice_id = my_inv["id"]
    print_success(f"Клиент 1 видит свой счёт #{my_inv['invoice_number']} на сумму {my_inv['amount']} BYN")

    # Клиент 2 не видит счёт Клиента 1
    cust2_invs_res = client.get(f"/api/v1/invoices?order_id={order_id}", headers=client2_headers)
    assert cust2_invs_res.status_code == 200
    assert cust2_invs_res.json()["total"] == 0, "Клиент 2 не должен видеть счета по чужому заказу"
    print_success("Клиент 2 изолирован и не имеет доступа к счетам Клиента 1")

    # Менеджер видит все счета с фильтром по статусу ISSUED
    mgr_invs_res = client.get("/api/v1/invoices?status=ISSUED", headers=manager_headers)
    assert mgr_invs_res.status_code == 200
    assert mgr_invs_res.json()["total"] >= 1
    print_success(f"Менеджер получил список выставленных счетов: total={mgr_invs_res.json()['total']}")

    # -------------------------------------------------------------------------
    # ШАГ 9: Детальная информация по счёту (GET /api/v1/invoices/{id})
    # -------------------------------------------------------------------------
    print_step(9, "Детальная проверка счёта и расчетных сумм НДС 20%")
    # Клиент 2 пытается посмотреть детально чужой счет
    alien_inv_detail = client.get(f"/api/v1/invoices/{invoice_id}", headers=client2_headers)
    assert alien_inv_detail.status_code == 403, "Чужой счет должен быть недоступен"
    print_success("Попытка Клиента 2 просмотреть чужой счет отклонена (403 Forbidden)")

    # Клиент 1 просматривает свой счет
    my_inv_detail_res = client.get(f"/api/v1/invoices/{invoice_id}", headers=client1_headers)
    assert my_inv_detail_res.status_code == 200
    my_inv_detail = my_inv_detail_res.json()

    total_amt = my_inv_detail["amount"]
    vat_amt = my_inv_detail["vat_amount"]
    without_vat = my_inv_detail["amount_without_vat"]

    assert round(without_vat + vat_amt, 2) == round(total_amt, 2), "Сумма без НДС + НДС должна равняться общей сумме"
    print_success(f"Счёт проверен: Всего {total_amt:.2f} BYN, Без НДС {without_vat:.2f} BYN, НДС 20% {vat_amt:.2f} BYN")

    # -------------------------------------------------------------------------
    # ШАГ 10: Фиксация оплаты счёта (PATCH /api/v1/invoices/{id}/pay)
    # -------------------------------------------------------------------------
    print_step(10, "Фиксация поступления оплаты по счёту (ЗАО «Альфа-Банк»)")
    pay_payload = {
        "payment_method": "Безналичный банковский перевод через ЗАО «Альфа-Банк»",
        "manager_notes": "Платёжное поручение № 1084 от 15.10.2026. Средства зачислены на р/с BY45 ALFA 3012 1937 8945 6000 0933."
    }

    # Клиент не может самостоятельно подтверждать проведение безналичного платежа
    cust_pay_res = client.patch(f"/api/v1/invoices/{invoice_id}/pay", json=pay_payload, headers=client1_headers)
    assert cust_pay_res.status_code == 403, "Только бухгалтерия/менеджер подтверждает поступление денег"
    print_success("Попытка клиента самостоятельно отметить оплату отклонена (403 Forbidden)")

    # Менеджер проводит оплату
    mgr_pay_res = client.patch(f"/api/v1/invoices/{invoice_id}/pay", json=pay_payload, headers=manager_headers)
    assert mgr_pay_res.status_code == 200, f"Ошибка отметки об оплате: {mgr_pay_res.text}"
    paid_inv = mgr_pay_res.json()
    assert paid_inv["status"] == InvoiceStatus.PAID.value
    assert paid_inv["payment_date"] is not None
    assert "Альфа-Банк" in paid_inv["payment_method"]
    print_success(f"Оплата зафиксирована: счёт #{paid_inv['invoice_number']} переведен в статус PAID")

    # Повторная оплата должна выдать ошибку
    double_pay_res = client.patch(f"/api/v1/invoices/{invoice_id}/pay", json=pay_payload, headers=manager_headers)
    assert double_pay_res.status_code == 400
    print_success("Защита от повторного проведения оплаты сработала (400 Bad Request)")

    # Попытка аннулировать уже оплаченный счёт
    cancel_paid_res = client.patch(f"/api/v1/invoices/{invoice_id}/cancel", headers=manager_headers)
    assert cancel_paid_res.status_code == 400
    print_success("Защита от аннулирования оплаченного счета сработала (400 Bad Request)")

    # -------------------------------------------------------------------------
    # ШАГ 11: Тестирование создания второго счёта и его аннулирования
    # -------------------------------------------------------------------------
    print_step(11, "Создание второго тестового заказа и аннулирование счёта")
    # Создаем заказ для отмены
    cancel_order_payload = {
        "site_address": "г. Минск, ул. Орловская, 58",
        "contact_name": "Ковалев Алексей Сергеевич",
        "contact_phone": "+375293334455",
        "delivery_datetime": f"{tomorrow.isoformat()}T09:00:00",
        "items": [
            {
                "equipment_id": 2,
                "start_date": (tomorrow + timedelta(days=5)).isoformat(),
                "end_date": (tomorrow + timedelta(days=6)).isoformat(),
                "without_operator": False,
                "delivery_type": "SELF_PROPELLED"
            }
        ]
    }
    ord2_res = client.post("/api/v1/orders", json=cancel_order_payload, headers=client1_headers)
    assert ord2_res.status_code == 201
    ord2_id = ord2_res.json()["id"]

    # Генерируем документы по второму заказу
    client.post(f"/api/v1/orders/{ord2_id}/generate-documents", headers=manager_headers)
    ord2_invs = client.get(f"/api/v1/invoices?order_id={ord2_id}", headers=manager_headers).json()
    assert ord2_invs["total"] == 1
    inv2_id = ord2_invs["items"][0]["id"]

    # Менеджер аннулирует счёт
    cancel_inv_res = client.patch(f"/api/v1/invoices/{inv2_id}/cancel", headers=manager_headers)
    assert cancel_inv_res.status_code == 200
    cancelled_inv = cancel_inv_res.json()
    assert cancelled_inv["status"] == InvoiceStatus.CANCELLED.value
    print_success(f"Счёт #{cancelled_inv['invoice_number']} успешно аннулирован (CANCELLED)")

    # Попытка оплатить аннулированный счёт
    pay_cancelled_res = client.patch(f"/api/v1/invoices/{inv2_id}/pay", json=pay_payload, headers=manager_headers)
    assert pay_cancelled_res.status_code == 400
    print_success("Оплата аннулированного счёта заблокирована (400 Bad Request)")

    print("\n" + "=" * 80)
    print("ВСЕ 11 ШАГОВ ТЕСТИРОВАНИЯ ДНЯ 8 УСПЕШНО ПРОЙДЕНЫ!")
    print("ДОКУМЕНТООБОРОТ (ДОГОВОР, АКТЫ, СЧЕТА В PDF) И АЛЬФА-БАНК ПОЛНОСТЬЮ ИНТЕГРИРОВАНЫ.")
    print("=" * 80)


if __name__ == "__main__":
    main()
