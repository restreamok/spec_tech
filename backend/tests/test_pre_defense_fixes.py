"""Тесты предзащитных фиксов: инспекция, ТО, документы и веб-страницы."""
from datetime import date, timedelta
from types import SimpleNamespace

from app.models.order import OrderStatus
from app.services import email as email_service
from tests.conftest import create_order, order_payload, set_status


def _item_id(order: dict) -> int:
    return order["items"][0]["id"]


def test_start_inspection_rejected_on_pending(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=30)

    response = client.patch(
        f"/api/v1/orders/{order['id']}/items/{_item_id(order)}/inspection",
        json={"start_hour_meter": 100.0, "start_fuel_liters": 200.0},
        headers=auth["manager"],
    )
    assert response.status_code == 400, response.text
    assert "UNDER_REVIEW" in response.json()["detail"]


def test_end_inspection_rejected_before_start(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=30)
    order_id = order["id"]
    assert set_status(client, auth["manager"], order_id, "UNDER_REVIEW").status_code == 200
    assert set_status(client, auth["manager"], order_id, "APPROVED").status_code == 200

    response = client.patch(
        f"/api/v1/orders/{order_id}/items/{_item_id(order)}/inspection",
        json={"end_hour_meter": 120.0, "end_fuel_liters": 150.0},
        headers=auth["manager"],
    )
    assert response.status_code == 400, response.text
    assert "IN_PROGRESS" in response.json()["detail"]


def test_start_inspection_allowed_on_approved(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=30)
    order_id = order["id"]
    item_id = _item_id(order)
    assert set_status(client, auth["manager"], order_id, "UNDER_REVIEW").status_code == 200
    assert set_status(client, auth["manager"], order_id, "APPROVED").status_code == 200

    response = client.patch(
        f"/api/v1/orders/{order_id}/items/{item_id}/inspection",
        json={"start_hour_meter": 111.5, "start_fuel_liters": 190.0},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    item = response.json()["items"][0]
    assert item["start_hour_meter"] == 111.5
    assert item["start_fuel_liters"] == 190.0
    assert item["handover_act_pdf_url"]


def test_maintenance_blocked_by_active_order(client, auth):
    order = create_order(client, auth["client1"], equipment_id=2, start_offset_days=30)
    order_id = order["id"]
    assert set_status(client, auth["manager"], order_id, "UNDER_REVIEW").status_code == 200
    assert set_status(client, auth["manager"], order_id, "APPROVED").status_code == 200

    response = client.patch(
        "/api/v1/admin/equipment/2/maintenance",
        json={"status": "MAINTENANCE", "notes": "Плановое ТО"},
        headers=auth["manager"],
    )
    assert response.status_code == 409, response.text
    assert "активные заказы" in response.json()["detail"]

    assert set_status(client, auth["manager"], order_id, "IN_PROGRESS").status_code == 200
    assert set_status(client, auth["manager"], order_id, "COMPLETED").status_code == 200

    response = client.patch(
        "/api/v1/admin/equipment/2/maintenance",
        json={"status": "MAINTENANCE", "notes": "Плановое ТО"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "MAINTENANCE"


def test_maintenance_allowed_without_active_orders(client, auth):
    response = client.patch(
        "/api/v1/admin/equipment/3/maintenance",
        json={"status": "MAINTENANCE", "notes": "Замена фильтров"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "MAINTENANCE"


def test_legal_page_has_terms_and_privacy_anchors(client):
    response = client.get("/legal")
    assert response.status_code == 200, response.text
    html = response.text
    assert 'id="terms"' in html
    assert 'id="privacy"' in html
    assert "99-З" in html
    assert "Договор аренды" in html


def test_missing_equipment_renders_404_page(client):
    response = client.get("/equipment/999")
    assert response.status_code == 404, response.text
    html = response.text
    assert "Техника не найдена" in html
    assert "/catalog" in html
    # Вместо лендинга показывается отдельная страница ошибки.
    assert "404" in html


def test_verify_phone_redirects_to_email(client):
    response = client.get("/verify-phone", follow_redirects=False)
    assert response.status_code == 303, response.text
    assert response.headers["location"] == "/verify-email"


def test_equipment_put_maintenance_blocked_by_active_order(client, auth):
    order = create_order(client, auth["client1"], equipment_id=2, start_offset_days=30)
    assert set_status(client, auth["manager"], order["id"], "UNDER_REVIEW").status_code == 200
    assert set_status(client, auth["manager"], order["id"], "APPROVED").status_code == 200

    response = client.put(
        "/api/v1/equipment/2",
        json={"status": "MAINTENANCE"},
        headers=auth["manager"],
    )
    assert response.status_code == 409, response.text
    assert "активные заказы" in response.json()["detail"]


def test_category_delete_blocked_by_archived_equipment(client, auth):
    category = client.post(
        "/api/v1/categories",
        json={"name": "Категория с архивом", "slug": "archived-only"},
        headers=auth["manager"],
    )
    assert category.status_code == 201, category.text
    category_id = category.json()["id"]

    equipment = client.post(
        "/api/v1/equipment",
        json={
            "category_id": category_id,
            "name": "Архивная единица",
            "description": "Техника для проверки удаления категории",
            "price_per_shift": 100.0,
            "price_per_hour": 20.0,
        },
        headers=auth["manager"],
    )
    assert equipment.status_code == 201, equipment.text
    equipment_id = equipment.json()["id"]

    assert client.delete(
        f"/api/v1/equipment/{equipment_id}", headers=auth["manager"]
    ).status_code == 200

    response = client.delete(
        f"/api/v1/categories/{category_id}", headers=auth["manager"]
    )
    assert response.status_code == 400, response.text
    assert "спецтехника" in response.json()["detail"]


def test_category_delete_allowed_when_empty(client, auth):
    category = client.post(
        "/api/v1/categories",
        json={"name": "Пустая категория", "slug": "empty-for-delete"},
        headers=auth["manager"],
    )
    assert category.status_code == 201, category.text
    category_id = category.json()["id"]

    response = client.delete(
        f"/api/v1/categories/{category_id}", headers=auth["manager"]
    )
    assert response.status_code == 200, response.text


def test_login_form_uses_custom_russian_validation(client):
    response = client.get("/login")
    assert response.status_code == 200, response.text
    html = response.text
    assert 'id="loginForm"' in html
    assert "novalidate" in html
    assert 'data-error-email="Введите корректный email' in html
    assert 'data-error-required="Введите пароль"' in html


def test_dispatcher_equipment_form_has_category_spec_fields(client, auth):
    response = client.get("/admin", headers=auth["manager"])
    assert response.status_code == 200, response.text
    html = response.text
    assert 'id="equipSpecFields"' in html
    assert 'id="equipExtraSpecRows"' in html
    assert 'id="equipSpecifications"' not in html
    assert "Технические характеристики (JSON)" not in html


# ---------------------------------------------------------------------------
# Несколько единиц техники, количество в заказе и проверка доступности
# ---------------------------------------------------------------------------

def _create_equipment(client, auth, *, units_count: int = 3) -> dict:
    response = client.post(
        "/api/v1/equipment",
        json={
            "category_id": 1,
            "name": f"Экскаватор парка ({units_count} ед.)",
            "description": "Техника для проверки нескольких единиц в парке",
            "price_per_shift": 1000.0,
            "price_per_hour": 150.0,
            "delivery_price": 100.0,
            "units_count": units_count,
        },
        headers=auth["manager"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def _items_payload(equipment_id: int, quantity: int, offset_days: int = 20, duration_days: int = 2) -> dict:
    payload = order_payload(
        equipment_id=equipment_id,
        start_offset_days=offset_days,
        duration_days=duration_days,
    )
    payload["items"][0]["quantity"] = quantity
    return payload


def _availability(client, equipment_id: int, quantity: int, offset_days: int = 20) -> dict:
    start = date.today() + timedelta(days=offset_days)
    end = start + timedelta(days=1)
    response = client.get(
        "/api/v1/orders/check-availability",
        params={
            "equipment_id": equipment_id,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "quantity": quantity,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_equipment_units_count_is_saved_and_returned(client, auth):
    equipment = _create_equipment(client, auth, units_count=4)
    assert equipment["units_count"] == 4

    fetched = client.get(f"/api/v1/equipment/{equipment['id']}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["units_count"] == 4


def test_order_quantity_is_saved_and_priced_per_unit(client, auth):
    equipment = _create_equipment(client, auth, units_count=3)
    payload = _items_payload(equipment["id"], quantity=2, offset_days=25, duration_days=1)
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 201, response.text
    order = response.json()

    item = order["items"][0]
    assert item["quantity"] == 2
    # Две единицы на смену: 2 × 1000 BYN работы + 2 × 100 BYN доставки.
    assert item["total_item_price"] == 2200.0
    assert order["total_cost"] == 2200.0

    single = client.post(
        "/api/v1/orders/calculate-cost",
        json={"items": [{**payload["items"][0], "quantity": 1}]},
    )
    assert single.status_code == 200, single.text
    double = client.post(
        "/api/v1/orders/calculate-cost",
        json={"items": [{**payload["items"][0], "quantity": 2}]},
    )
    assert double.status_code == 200, double.text
    assert double.json()["total_cost"] == single.json()["total_cost"] * 2
    assert double.json()["items"][0]["quantity"] == 2


def test_multi_unit_availability_counts_booked_units(client, auth):
    equipment = _create_equipment(client, auth, units_count=3)
    payload = _items_payload(equipment["id"], quantity=2, offset_days=30)

    first = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert first.status_code == 201, first.text
    order_id = first.json()["id"]
    assert set_status(client, auth["manager"], order_id, "UNDER_REVIEW").status_code == 200
    assert set_status(client, auth["manager"], order_id, "APPROVED").status_code == 200

    one_free = _availability(client, equipment["id"], quantity=1, offset_days=30)
    assert one_free["units_count"] == 3
    assert one_free["booked_units"] == 2
    assert one_free["available_units"] == 1
    assert one_free["available"] is True

    no_free = _availability(client, equipment["id"], quantity=2, offset_days=30)
    assert no_free["available_units"] == 1
    assert no_free["available"] is False
    assert no_free["conflict_order_id"] == order_id


def test_pending_request_does_not_block_but_approval_checks_units(client, auth):
    equipment = _create_equipment(client, auth, units_count=3)

    first = client.post(
        "/api/v1/orders", json=_items_payload(equipment["id"], 2, 35), headers=auth["client1"]
    )
    second = client.post(
        "/api/v1/orders", json=_items_payload(equipment["id"], 2, 35), headers=auth["client2"]
    )
    assert first.status_code == 201, first.text
    # Пока заявка не одобрена, она не занимает единицы парка.
    assert second.status_code == 201, second.text

    first_id = first.json()["id"]
    second_id = second.json()["id"]
    assert set_status(client, auth["manager"], first_id, "UNDER_REVIEW").status_code == 200
    assert set_status(client, auth["manager"], first_id, "APPROVED").status_code == 200

    assert set_status(client, auth["manager"], second_id, "UNDER_REVIEW").status_code == 200
    conflict = set_status(client, auth["manager"], second_id, "APPROVED")
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["detail"]["code"] == "BOOKING_CONFLICT"


def test_create_order_blocks_when_units_exhausted(client, auth):
    equipment = _create_equipment(client, auth, units_count=1)
    payload = _items_payload(equipment["id"], quantity=1, offset_days=40)

    first = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert first.status_code == 201, first.text
    assert set_status(client, auth["manager"], first.json()["id"], "UNDER_REVIEW").status_code == 200
    assert set_status(client, auth["manager"], first.json()["id"], "APPROVED").status_code == 200

    blocked = client.post("/api/v1/orders", json=payload, headers=auth["client2"])
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["detail"]["code"] == "BOOKING_CONFLICT"


# ---------------------------------------------------------------------------
# Email-уведомления о смене статуса заявки
# ---------------------------------------------------------------------------

class _RecordingEmailProvider:
    def __init__(self):
        self.sent: list[tuple[str, str, str]] = []

    async def send(self, email: str, subject: str, text: str) -> None:
        self.sent.append((email, subject, text))


def test_status_change_sends_email_notification(client, auth, monkeypatch):
    provider = _RecordingEmailProvider()
    monkeypatch.setattr(email_service, "get_email_provider", lambda: provider)

    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=45)
    order_id = order["id"]
    assert set_status(client, auth["manager"], order_id, "UNDER_REVIEW").status_code == 200
    assert set_status(client, auth["manager"], order_id, "APPROVED").status_code == 200

    assert provider.sent, "письмо о смене статуса не отправлено"
    email, subject, text = provider.sent[-1]
    assert email == "client1@test.by"
    assert order["order_number"] in subject
    assert "одобрена" in subject
    assert order["order_number"] in text


def test_email_failure_does_not_rollback_status_change(client, auth, monkeypatch):
    class _BrokenProvider:
        async def send(self, email: str, subject: str, text: str) -> None:
            raise RuntimeError("SMTP недоступен")

    monkeypatch.setattr(email_service, "get_email_provider", lambda: _BrokenProvider())

    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=50)
    order_id = order["id"]
    assert set_status(client, auth["manager"], order_id, "UNDER_REVIEW").status_code == 200
    response = set_status(client, auth["manager"], order_id, "APPROVED")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "APPROVED"


def test_order_status_notification_builds_message_with_units():
    order = SimpleNamespace(
        order_number="ORD-TEST-0001",
        status=OrderStatus.APPROVED,
        site_address="г. Минск, ул. Тестовая, 1",
        delivery_datetime="2026-12-01 08:00",
        manager_notes=None,
        user=SimpleNamespace(email="client@test.by", full_name_or_company="ООО Тест"),
        items=[
            SimpleNamespace(
                equipment_id=1,
                quantity=3,
                start_date="2026-12-01",
                end_date="2026-12-03",
                equipment=SimpleNamespace(name="Экскаватор"),
            )
        ],
    )
    text = email_service.build_order_status_message(order, "PENDING", "APPROVED")
    assert "Экскаватор × 3 ед." in text
    assert "ORD-TEST-0001" in text


def test_dispatcher_has_conflict_highlighting_markup(client, auth):
    response = client.get("/admin", headers=auth["manager"])
    assert response.status_code == 200, response.text
    html = response.text
    assert 'id="tabConflictBadge"' in html
    assert "computeDispatcherConflicts" in html
    assert "queue-alert" in html
    assert "has-conflict" in html
