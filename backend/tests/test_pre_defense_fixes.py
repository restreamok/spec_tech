"""Тесты предзащитных фиксов: инспекция, ТО, документы и веб-страницы."""
from tests.conftest import create_order, set_status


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
