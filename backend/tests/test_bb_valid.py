"""Позитивные black-box тесты API «СпецТехАренда».

Тесты работают только через HTTP-контракт (OpenAPI) и не обращаются к
внутренним модулям приложения. Используются фикстуры и помощники conftest.
"""
from datetime import date, timedelta
import base64

from tests.conftest import PASSWORDS, USERS, create_order, order_payload, set_status


def _assert_pdf(response) -> None:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.content.startswith(b"%PDF")


def test_health_and_root(client):
    response = client.get("/api/health")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["project"] == "СпецТехАренда"
    assert body["version"]

    response = client.get("/api")
    assert response.status_code == 200, response.text


def test_openapi_contract_is_available(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200, response.text
    contract = response.json()

    for path in (
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/equipment",
        "/api/v1/orders",
        "/api/v1/orders/{order_id}/cancel",
        "/api/v1/invoices",
        "/api/v1/admin/dashboard-stats",
    ):
        assert path in contract["paths"], f"В OpenAPI отсутствует {path}"

    assert "OrderStatus" in contract["components"]["schemas"]
    assert "InvoiceStatus" in contract["components"]["schemas"]
    assert "EquipmentStatus" in contract["components"]["schemas"]


def test_register_login_refresh_and_profile(client):
    registration = {
        "email": "bb.valid.user@test.by",
        "password": "Valid123!",
        "full_name_or_company": "ООО Валидный Клиент",
        "phone": "+375291110022",
        "customer_type": "LEGAL_ENTITY",
        "company_name": "ООО Валидный Клиент",
        "unp": "123456789",
    }
    response = client.post("/api/v1/auth/register", json=registration)
    assert response.status_code == 201, response.text
    registered = response.json()
    assert registered["email"] == registration["email"]
    assert registered["role"] == "CUSTOMER"
    assert registered["is_active"] is True
    assert registered["customer_type"] == "LEGAL_ENTITY"
    assert registered["company_name"] == registration["company_name"]
    assert registered["unp"] == registration["unp"]

    response = client.post(
        "/api/v1/auth/login",
        json={"email": registration["email"], "password": registration["password"]},
    )
    assert response.status_code == 200, response.text
    tokens = response.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 3600
    assert tokens["access_token"]
    assert tokens["refresh_token"]
    assert tokens["user"]["id"] == registered["id"]

    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["id"] == registered["id"]

    response = client.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"full_name_or_company": "ООО Обновлённый Клиент", "phone": "+375291110033"},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["full_name_or_company"] == "ООО Обновлённый Клиент"
    assert updated["phone"] == "+375291110033"

    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert response.status_code == 200, response.text
    refreshed = response.json()
    assert refreshed["access_token"]
    assert refreshed["refresh_token"]
    refreshed_headers = {"Authorization": f"Bearer {refreshed['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=refreshed_headers).status_code == 200

    # OAuth2-совместимая форма входа.
    response = client.post(
        "/api/v1/auth/login/access-token",
        data={
            "username": USERS["client1"][0],
            "password": PASSWORDS["client1"],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["access_token"]


def test_registration_ignores_privileged_fields(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bb.escalation@test.by",
            "password": "Client123!",
            "full_name_or_company": "Попытка эскалации",
            "role": "ADMIN",
            "is_active": False,
        },
    )
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["role"] == "CUSTOMER"
    assert created["is_active"] is True


def test_catalog_filters_pagination_and_sorting(client):
    response = client.get("/api/v1/categories")
    assert response.status_code == 200, response.text
    categories = response.json()
    assert len(categories) == 1
    category = categories[0]
    assert category["slug"] == "excavators"
    assert category["equipment_count"] == 4  # архивная единица не считается

    for reference in ("1", "excavators"):
        response = client.get(f"/api/v1/categories/{reference}")
        assert response.status_code == 200, response.text
        assert response.json()["id"] == category["id"]

    response = client.get("/api/v1/equipment")
    assert response.status_code == 200, response.text
    listing = response.json()
    assert listing["total"] == 4
    assert listing["page"] == 1
    assert listing["page_size"] == 10
    assert listing["pages"] == 1
    assert [item["id"] for item in listing["items"]] == [1, 2, 3, 5]

    cases = [
        ({"status": "AVAILABLE"}, [1, 2, 3]),
        ({"category_id": 1}, [1, 2, 3, 5]),
        ({"category_slug": "excavators"}, [1, 2, 3, 5]),
        ({"delivery_type": "SELF_PROPELLED"}, [2, 3]),
        ({"delivery_type": "LOWBOY_TRAILER"}, [1, 5]),
        ({"allow_without_operator": "true"}, [1]),
        ({"has_operator": "false"}, []),
        ({"min_price": 600}, [1, 2, 5]),
        ({"max_price": 600}, [3]),
        ({"search": "кран"}, [2]),
        ({"sort_by": "price_asc"}, [3, 2, 5, 1]),
        ({"sort_by": "price_desc"}, [1, 5, 2, 3]),
    ]
    for params, expected_ids in cases:
        response = client.get("/api/v1/equipment", params=params)
        assert response.status_code == 200, f"{params}: {response.text}"
        assert [item["id"] for item in response.json()["items"]] == expected_ids, params

    page_one = client.get("/api/v1/equipment", params={"page_size": 2, "page": 1}).json()
    page_two = client.get("/api/v1/equipment", params={"page_size": 2, "page": 2}).json()
    assert page_one["total"] == page_two["total"] == 4
    assert page_one["pages"] == page_two["pages"] == 2
    assert len(page_one["items"]) == len(page_two["items"]) == 2
    assert [item["id"] for item in page_one["items"] + page_two["items"]] == [1, 2, 3, 5]

    assert client.get("/api/v1/equipment", params={"search": ""}).json()["total"] == 4
    beyond = client.get("/api/v1/equipment", params={"page": 99}).json()
    assert beyond["items"] == []
    assert beyond["total"] == 4

    detail = client.get("/api/v1/equipment/1")
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "AVAILABLE"

    archived = client.get("/api/v1/equipment/4")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "ARCHIVED"


def test_cost_calculation(client):
    start = date.today() + timedelta(days=10)
    end = start + timedelta(days=1)
    item = {
        "equipment_id": 1,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "without_operator": False,
    }
    response = client.post("/api/v1/orders/calculate-cost", json={"items": [item]})
    assert response.status_code == 200, response.text
    calculation = response.json()
    assert calculation["total_shifts_cost"] == 2000.0
    assert calculation["total_delivery_cost"] == 100.0
    assert calculation["total_cost"] == 2100.0
    assert calculation["requires_documents"] is False
    assert calculation["items"][0]["shifts_count"] == 2
    assert calculation["items"][0]["item_total"] == 2100.0

    response = client.post(
        "/api/v1/orders/calculate-cost",
        json={"items": [{**item, "without_operator": True}]},
    )
    assert response.status_code == 200, response.text
    without_operator = response.json()
    assert without_operator["total_cost"] == 2100.0
    assert without_operator["requires_documents"] is True
    assert without_operator["items"][0]["requires_document"] is True

    second_item = {
        "equipment_id": 2,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "without_operator": False,
    }
    response = client.post(
        "/api/v1/orders/calculate-cost", json={"items": [item, second_item]}
    )
    assert response.status_code == 200, response.text
    combined = response.json()
    assert len(combined["items"]) == 2
    assert combined["total_shifts_cost"] == 3600.0
    assert combined["total_delivery_cost"] == 150.0
    assert combined["total_cost"] == 3750.0
    assert combined["total_cost"] == sum(i["item_total"] for i in combined["items"])


def test_availability_and_archived_detail(client):
    start = date.today() + timedelta(days=12)
    end = start + timedelta(days=1)
    params = {"start_date": start.isoformat(), "end_date": end.isoformat()}

    response = client.get(
        "/api/v1/orders/check-availability", params={"equipment_id": 1, **params}
    )
    assert response.status_code == 200, response.text
    available = response.json()
    assert available["available"] is True
    assert available["conflict_order_id"] is None

    response = client.get(
        "/api/v1/orders/check-availability", params={"equipment_id": 5, **params}
    )
    assert response.status_code == 200, response.text
    maintenance = response.json()
    assert maintenance["available"] is False
    assert "обслуживан" in (maintenance["reason"] or "").lower()

    response = client.get(
        "/api/v1/orders/check-availability", params={"equipment_id": 4, **params}
    )
    assert response.status_code == 404, response.text
    response = client.get(
        "/api/v1/orders/check-availability", params={"equipment_id": 999, **params}
    )
    assert response.status_code == 404, response.text


def test_order_creation_and_visibility(client, auth):
    assert client.get("/api/v1/orders", headers=auth["client1"]).json()["total"] == 0

    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=2)
    assert order["status"] == "PENDING"
    assert order["user_id"] == 3
    assert order["total_shifts_cost"] == 2000.0
    assert order["total_delivery_cost"] == 100.0
    assert order["total_cost"] == 2100.0
    assert order["order_number"].startswith("ORD-")
    assert len(order["items"]) == 1

    item = order["items"][0]
    assert item["equipment_id"] == 1
    assert item["shifts_count"] == 2
    assert item["without_operator"] is False
    assert item["operator_document_status"] == "NOT_REQUIRED"
    assert item["price_per_shift_snapshot"] == 1000.0
    assert item["delivery_price_snapshot"] == 100.0
    assert item["total_item_price"] == 2100.0

    assert client.get(f"/api/v1/orders/{order['id']}", headers=auth["client1"]).status_code == 200
    assert client.get(f"/api/v1/orders/{order['id']}", headers=auth["manager"]).status_code == 200
    assert client.get("/api/v1/orders", headers=auth["client1"]).json()["total"] == 1

    other = create_order(client, auth["client2"], equipment_id=2, start_offset_days=4)
    assert other["user_id"] == 4
    assert client.get("/api/v1/orders", headers=auth["client1"]).json()["total"] == 1
    assert client.get("/api/v1/orders", headers=auth["client2"]).json()["total"] == 1
    assert client.get("/api/v1/orders", headers=auth["manager"]).json()["total"] == 2

    filtered = client.get(
        "/api/v1/orders", params={"status": "PENDING"}, headers=auth["manager"]
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total"] == 2


def test_order_lifecycle(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=5)
    order_id = order["id"]

    for expected in ("UNDER_REVIEW", "APPROVED", "IN_PROGRESS", "COMPLETED"):
        response = set_status(client, auth["manager"], order_id, expected)
        assert response.status_code == 200, f"{expected}: {response.text}"
        assert response.json()["status"] == expected

    final = client.get(f"/api/v1/orders/{order_id}", headers=auth["client1"])
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "COMPLETED"


def test_cancellation_allowed_more_than_24_hours(client, auth):
    for index, status in enumerate((None, "UNDER_REVIEW", "APPROVED"), start=1):
        order = create_order(
            client, auth["client1"], equipment_id=1, start_offset_days=30 + index
        )
        if status is not None:
            response = set_status(client, auth["manager"], order["id"], status)
            assert response.status_code == 200, response.text

        response = client.post(
            f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"]
        )
        assert response.status_code == 200, f"{status}: {response.text}"
        assert response.json()["status"] == "CANCELLED"

    # Сотрудник также может отменить заказ клиента.
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=40)
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["manager"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED"


def test_document_upload_and_manager_verification(client, auth):
    order = create_order(
        client,
        auth["client1"],
        equipment_id=1,
        start_offset_days=50,
        without_operator=True,
    )
    assert order["status"] == "UNDER_REVIEW"
    item = order["items"][0]
    assert item["operator_document_status"] == "PENDING_REVIEW"
    assert item["operator_document_url"] is None

    response = client.post(
        f"/api/v1/orders/{order['id']}/items/{item['id']}/document",
        files={"file": ("license.pdf", b"%PDF-1.4\nblack-box test\n", "application/pdf")},
        headers=auth["client1"],
    )
    assert response.status_code == 200, response.text
    uploaded = response.json()["items"][0]
    assert uploaded["operator_document_status"] == "PENDING_REVIEW"
    assert uploaded["operator_document_url"].startswith("/static/uploads/documents/")

    response = client.patch(
        f"/api/v1/orders/{order['id']}/items/{item['id']}/verify-document",
        json={"operator_document_status": "VERIFIED", "manager_notes": "Документ читаем"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    verified = response.json()["items"][0]
    assert verified["operator_document_status"] == "VERIFIED"

    response = set_status(client, auth["manager"], order["id"], "APPROVED")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "APPROVED"


def test_order_document_data_and_inspection(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=55)
    order_id = order["id"]
    assert set_status(client, auth["manager"], order_id, "UNDER_REVIEW").status_code == 200

    document_data = {
        "contract_number": "Д-123/2026",
        "contract_date": date.today().isoformat(),
        "client_legal_name": "ООО Тестовый Клиент",
        "client_unp": "123456789",
        "site_foreman_name": "Тестовый Прораб",
        "site_foreman_phone": "+375291234567",
    }
    response = client.patch(
        f"/api/v1/orders/{order_id}/document-data",
        json=document_data,
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    for field, value in document_data.items():
        assert response.json()[field] == value

    saved = client.get(f"/api/v1/orders/{order_id}", headers=auth["manager"]).json()
    assert saved["contract_number"] == document_data["contract_number"]
    assert saved["client_unp"] == document_data["client_unp"]

    item_id = order["items"][0]["id"]
    response = client.patch(
        f"/api/v1/orders/{order_id}/items/{item_id}/inspection",
        json={
            "start_hour_meter": 123.5,
            "start_fuel_liters": 50.0,
            "defects_notes": "Без замечаний",
        },
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    inspected = response.json()["items"][0]
    assert inspected["start_hour_meter"] == 123.5
    assert inspected["start_fuel_liters"] == 50.0
    assert inspected["defects_notes"] == "Без замечаний"

    assert set_status(client, auth["manager"], order_id, "APPROVED").status_code == 200
    assert set_status(client, auth["manager"], order_id, "IN_PROGRESS").status_code == 200

    response = client.patch(
        f"/api/v1/orders/{order_id}/items/{item_id}/inspection",
        json={
            "end_hour_meter": 131.0,
            "end_fuel_liters": 41.5,
            "defects_notes": "Возврат без замечаний",
        },
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    inspected = response.json()["items"][0]
    assert inspected["start_hour_meter"] == 123.5
    assert inspected["end_hour_meter"] == 131.0
    assert inspected["end_fuel_liters"] == 41.5
    assert inspected["defects_notes"] == "Возврат без замечаний"


def test_generate_documents_invoices_and_pdf_download(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=60)
    order_id = order["id"]

    response = client.post(
        f"/api/v1/orders/{order_id}/generate-documents", headers=auth["manager"]
    )
    assert response.status_code == 200, response.text
    generated = response.json()
    assert generated["contract_pdf_url"].startswith("/static/uploads/generated_docs/")
    assert generated["invoice_pdf_url"].startswith("/static/uploads/generated_docs/")
    assert generated["handover_act_pdf_url"].startswith("/static/uploads/generated_docs/")
    assert generated["contract_number"].startswith("АР-")
    assert len(generated["invoices"]) == 1

    invoice = generated["invoices"][0]
    assert invoice["amount"] == generated["total_cost"] == 2100.0
    assert invoice["vat_amount"] == 350.0
    assert invoice["amount_without_vat"] == 1750.0
    assert invoice["status"] == "ISSUED"
    assert invoice["pdf_url"].startswith("/static/uploads/generated_docs/")

    # Повторная генерация не создаёт второй счёт.
    repeated = client.post(
        f"/api/v1/orders/{order_id}/generate-documents", headers=auth["manager"]
    )
    assert repeated.status_code == 200, repeated.text
    assert len(repeated.json()["invoices"]) == 1

    _assert_pdf(client.get(f"/api/v1/orders/{order_id}/download/contract", headers=auth["client1"]))
    _assert_pdf(client.get(f"/api/v1/orders/{order_id}/download/invoice", headers=auth["client1"]))
    item_id = order["items"][0]["id"]
    _assert_pdf(
        client.get(
            f"/api/v1/orders/{order_id}/download/act_handover",
            params={"item_id": item_id},
            headers=auth["client1"],
        )
    )

    response = client.get("/api/v1/invoices", headers=auth["client1"])
    assert response.status_code == 200, response.text
    invoice_list = response.json()
    assert invoice_list["total"] == 1
    assert invoice_list["items"][0]["id"] == invoice["id"]

    filtered = client.get(
        "/api/v1/invoices",
        params={"status": "ISSUED", "order_id": order_id},
        headers=auth["client1"],
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total"] == 1

    response = client.get(f"/api/v1/invoices/{invoice['id']}", headers=auth["client1"])
    assert response.status_code == 200, response.text
    assert response.json()["invoice_number"] == invoice["invoice_number"]

    response = client.patch(
        f"/api/v1/invoices/{invoice['id']}/pay",
        json={"payment_method": "Банк", "manager_notes": "Оплачено по счёту"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    paid = response.json()
    assert paid["status"] == "PAID"
    assert paid["payment_method"] == "Банк"
    assert paid["payment_date"] is not None


def test_invoice_cancel_is_idempotent(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=65)
    client.post(f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["manager"])
    invoice_id = client.get("/api/v1/invoices", headers=auth["client1"]).json()["items"][0]["id"]

    response = client.patch(f"/api/v1/invoices/{invoice_id}/cancel", headers=auth["manager"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED"

    response = client.patch(f"/api/v1/invoices/{invoice_id}/cancel", headers=auth["manager"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED"


def test_staff_equipment_and_category_management(client, auth):
    response = client.post(
        "/api/v1/categories",
        json={"name": "Бетонное оборудование", "slug": "concrete", "description": "Категория"},
        headers=auth["manager"],
    )
    assert response.status_code == 201, response.text
    category = response.json()
    assert category["slug"] == "concrete"
    assert category["equipment_count"] == 0

    response = client.put(
        f"/api/v1/categories/{category['id']}",
        json={"description": "Обновлённое описание"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["description"] == "Обновлённое описание"
    assert client.get("/api/v1/categories/concrete").status_code == 200

    response = client.post(
        "/api/v1/equipment",
        json={
            "category_id": category["id"],
            "name": "Бетононасос тестовый",
            "description": "Тестовый бетононасос для black-box проверки",
            "price_per_shift": 150.0,
            "price_per_hour": 25.0,
        },
        headers=auth["manager"],
    )
    assert response.status_code == 201, response.text
    equipment = response.json()
    assert equipment["status"] == "AVAILABLE"
    assert equipment["category_id"] == category["id"]

    response = client.put(
        f"/api/v1/equipment/{equipment['id']}",
        json={"price_per_shift": 175.0},
        headers=auth["admin"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["price_per_shift"] == 175.0

    filtered = client.get(
        "/api/v1/equipment", params={"category_id": category["id"]}
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total"] == 1

    response = client.delete(f"/api/v1/equipment/{equipment['id']}", headers=auth["manager"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ARCHIVED"
    assert client.get(f"/api/v1/equipment/{equipment['id']}").json()["status"] == "ARCHIVED"

    empty = client.post(
        "/api/v1/categories",
        json={"name": "Пустая категория", "slug": "empty-category"},
        headers=auth["admin"],
    ).json()
    response = client.delete(f"/api/v1/categories/{empty['id']}", headers=auth["manager"])
    assert response.status_code == 200, response.text
    assert client.get(f"/api/v1/categories/{empty['id']}").status_code == 404


def test_dashboard_timeline_and_maintenance(client, auth):
    response = client.get("/api/v1/admin/dashboard-stats", headers=auth["manager"])
    assert response.status_code == 200, response.text
    stats = response.json()
    assert stats["total_equipment"] == 4
    assert stats["available_equipment"] == 3
    assert stats["maintenance_equipment"] == 1
    assert stats["pending_orders_count"] == 0
    assert client.get("/api/v1/admin/dashboard-stats", headers=auth["admin"]).status_code == 200

    response = client.get("/api/v1/admin/schedule-timeline", headers=auth["manager"])
    assert response.status_code == 200, response.text
    timeline = response.json()
    assert {entry["equipment_id"] for entry in timeline} == {1, 2, 3, 5}
    assert all(entry["bookings"] == [] for entry in timeline)

    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=10)
    assert set_status(client, auth["manager"], order["id"], "APPROVED").status_code == 200
    timeline = client.get("/api/v1/admin/schedule-timeline", headers=auth["manager"]).json()
    equipment_one = next(entry for entry in timeline if entry["equipment_id"] == 1)
    assert any(booking["order_id"] == order["id"] for booking in equipment_one["bookings"])

    response = client.patch(
        "/api/v1/admin/equipment/3/maintenance",
        json={"status": "MAINTENANCE", "notes": "Плановое ТО"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    maintenance = response.json()
    assert maintenance["status"] == "MAINTENANCE"
    assert maintenance["specifications"]["maintenance_notes"] == "Плановое ТО"

    start = date.today() + timedelta(days=71)
    response = client.get(
        "/api/v1/orders/check-availability",
        params={
            "equipment_id": 3,
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=1)).isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["available"] is False

    response = client.patch(
        "/api/v1/admin/equipment/3/maintenance",
        json={"status": "AVAILABLE", "notes": "ТО завершено"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "AVAILABLE"


def test_equipment_image_upload_and_public_access(client, auth):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "/x8AAusB9Y9Zl1sAAAAASUVORK5CYII="
    )
    response = client.post(
        "/api/v1/equipment/1/images",
        files={"file": ("photo.png", png, "image/png")},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    equipment = response.json()
    assert equipment["images"]
    image_url = equipment["main_image_url"]
    assert image_url.startswith("/static/uploads/equipment/")
    assert image_url in equipment["images"]

    response = client.get(image_url)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("image/png")
    assert response.content == png
