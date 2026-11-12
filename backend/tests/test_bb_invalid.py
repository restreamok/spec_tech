"""Негативные и security black-box тесты API «СпецТехАренда».

Изначально часть тестов была помечена ``xfail`` как воспроизведение
подтверждённых дефектов. После исправлений маркеры сняты: теперь это
обычные регрессионные проверки корректного поведения.
"""
from datetime import date, datetime, time, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.rate_limit import reset_all_limiters
from app.main import app
from tests.conftest import PASSWORDS, USERS, create_order, order_payload, set_status


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _access_token(headers: dict) -> str:
    return headers["Authorization"].split(" ", 1)[1]


def _jwt(payload: dict, secret: str | None = None) -> str:
    return jwt.encode(
        payload,
        secret or settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def _post_order(client, headers, payload):
    return client.post("/api/v1/orders", json=payload, headers=headers)


def test_registration_input_validation(client):
    base = {
        "email": "bb.invalid@test.by",
        "password": "Client123!",
        "full_name_or_company": "Некорректный клиент",
    }

    for payload in (
        {**base, "email": "not-an-email"},
        {**base, "password": "12345"},
        {**base, "full_name_or_company": "Я"},
        {**base, "customer_type": "OOO"},
        {**base, "unp": "123"},
        {**base, "password": "x" * 129},
    ):
        response = client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 422, f"{payload}: {response.text}"

    response = client.post(
        "/api/v1/auth/register",
        json={**base, "email": USERS["client1"][0]},
    )
    assert response.status_code == 400, response.text
    assert "уже зарегистрирован" in response.json()["detail"].lower()


def test_registration_duplicate_email_is_case_insensitive(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "CLIENT1@TEST.BY",
            "password": "Client123!",
            "full_name_or_company": "Дубль по регистру",
        },
    )
    assert response.status_code == 400, response.text


def test_login_email_is_case_insensitive(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "CLIENT1@TEST.BY", "password": PASSWORDS["client1"]},
    )
    assert response.status_code == 200, response.text


def test_legal_entity_requires_company_and_unp(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bb.legal.nocompany@test.by",
            "password": "Client123!",
            "full_name_or_company": "Юрлицо без реквизитов",
            "customer_type": "LEGAL_ENTITY",
        },
    )
    assert response.status_code == 422, response.text


def test_login_and_token_validation(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": USERS["client1"][0], "password": "WrongPassword1!"},
    )
    assert response.status_code == 401, response.text

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@test.by", "password": "Client123!"},
    )
    assert response.status_code == 401, response.text

    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401, response.text
    assert response.json()["detail"] == "Not authenticated"

    for headers in (
        _bearer("garbage"),
        {"Authorization": "Bearer"},
        {"Authorization": "Basic abc"},
        {"Authorization": ""},
    ):
        response = client.get("/api/v1/auth/me", headers=headers)
        assert response.status_code == 401, f"{headers}: {response.text}"

    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": USERS["client1"][0], "password": PASSWORDS["client1"]},
    )
    assert login_response.status_code == 200, login_response.text
    tokens = login_response.json()

    # Access-токен нельзя использовать как refresh и наоборот.
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]}
    )
    assert response.status_code == 401, response.text
    response = client.get(
        "/api/v1/auth/me", headers=_bearer(tokens["refresh_token"])
    )
    assert response.status_code == 401, response.text

    response = client.post("/api/v1/auth/refresh", json={"refresh_token": "garbage"})
    assert response.status_code == 401, response.text

    now = datetime.now(timezone.utc)
    expired_payload = {
        "sub": "3",
        "exp": now - timedelta(minutes=5),
        "iat": now - timedelta(hours=1),
        "type": "access",
        "email": USERS["client1"][0],
        "role": "CUSTOMER",
    }
    response = client.get("/api/v1/auth/me", headers=_bearer(_jwt(expired_payload)))
    assert response.status_code == 401, response.text

    response = client.get(
        "/api/v1/auth/me",
        headers=_bearer(_jwt(expired_payload, secret="wrong-secret-" + "x" * 40)),
    )
    assert response.status_code == 401, response.text

    missing_sub = {
        "exp": now + timedelta(minutes=30),
        "iat": now,
        "type": "access",
        "email": USERS["client1"][0],
        "role": "CUSTOMER",
    }
    response = client.get("/api/v1/auth/me", headers=_bearer(_jwt(missing_sub)))
    assert response.status_code == 401, response.text

    unknown_sub = {**missing_sub, "sub": "99999"}
    response = client.get("/api/v1/auth/me", headers=_bearer(_jwt(unknown_sub)))
    assert response.status_code == 401, response.text

    expired_refresh = {
        "sub": "3",
        "exp": now - timedelta(days=1),
        "iat": now - timedelta(days=2),
        "type": "refresh",
    }
    response = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": _jwt(expired_refresh)},
    )
    assert response.status_code == 401, response.text


def test_rate_limit_login(monkeypatch, client):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    reset_all_limiters()

    for attempt in range(1, 6):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": USERS["client1"][0], "password": "WrongPassword1!"},
        )
        assert response.status_code == 401, f"attempt {attempt}: {response.text}"

    response = client.post(
        "/api/v1/auth/login",
        json={"email": USERS["client1"][0], "password": "WrongPassword1!"},
    )
    assert response.status_code == 429, response.text
    assert "Слишком много запросов" in response.json()["detail"]
    assert int(response.headers["Retry-After"]) > 0

    # Блокировка действует и для корректного пароля.
    response = client.post(
        "/api/v1/auth/login",
        json={"email": USERS["client1"][0], "password": PASSWORDS["client1"]},
    )
    assert response.status_code == 429, response.text


def test_equipment_query_validation(client):
    for params in (
        {"page_size": 0},
        {"page_size": 101},
        {"page": 0},
        {"sort_by": "cheapest"},
        {"min_price": -1},
        {"max_price": -1},
        {"delivery_type": "PLANE"},
        {"status": "UNKNOWN"},
    ):
        response = client.get("/api/v1/equipment", params=params)
        assert response.status_code == 422, f"{params}: {response.text}"

    response = client.get("/api/v1/equipment", params={"category_slug": "nope"})
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 0

    beyond = client.get("/api/v1/equipment", params={"page": 99}).json()
    assert beyond["total"] == 4
    assert beyond["items"] == []

    for equipment_id in (0, 999):
        response = client.get(f"/api/v1/equipment/{equipment_id}")
        assert response.status_code == 404, response.text

    response = client.get("/api/v1/categories/nope")
    assert response.status_code == 404, response.text


def test_order_creation_validation(client, auth):
    headers = auth["client1"]

    empty_items = order_payload(equipment_id=1, start_offset_days=10)
    empty_items["items"] = []
    response = _post_order(client, headers, empty_items)
    assert response.status_code == 422, response.text

    for equipment_id, expected in ((999, 404), (4, 400), (5, 400)):
        response = _post_order(
            client, headers, order_payload(equipment_id=equipment_id, start_offset_days=10)
        )
        assert response.status_code == expected, f"equipment {equipment_id}: {response.text}"

    response = _post_order(
        client,
        headers,
        order_payload(equipment_id=2, start_offset_days=10, without_operator=True),
    )
    assert response.status_code == 400, response.text
    assert "штатным машинистом" in response.json()["detail"]

    past_start = order_payload(equipment_id=1, start_offset_days=10)
    past_start["items"][0]["start_date"] = (date.today() - timedelta(days=2)).isoformat()
    past_start["items"][0]["end_date"] = (date.today() - timedelta(days=1)).isoformat()
    past_start["delivery_datetime"] = (
        datetime.now(timezone.utc) + timedelta(hours=2)
    ).isoformat()
    response = _post_order(client, headers, past_start)
    assert response.status_code == 422, response.text

    reversed_dates = order_payload(equipment_id=1, start_offset_days=10)
    start = date.today() + timedelta(days=10)
    reversed_dates["items"][0]["end_date"] = (start - timedelta(days=1)).isoformat()
    response = _post_order(client, headers, reversed_dates)
    assert response.status_code == 422, response.text

    past_delivery = order_payload(equipment_id=1, start_offset_days=10)
    past_delivery["delivery_datetime"] = (
        datetime.now(timezone.utc) - timedelta(days=1)
    ).isoformat()
    response = _post_order(client, headers, past_delivery)
    assert response.status_code == 422, response.text

    too_early_delivery = order_payload(equipment_id=1, start_offset_days=30)
    too_early_delivery["delivery_datetime"] = datetime.combine(
        start, time(8, 0)
    ).isoformat()
    response = _post_order(client, headers, too_early_delivery)
    assert response.status_code == 422, response.text

    late_delivery = order_payload(equipment_id=1, start_offset_days=10)
    late_delivery["delivery_datetime"] = datetime.combine(
        start + timedelta(days=1), time(8, 0)
    ).isoformat()
    response = _post_order(client, headers, late_delivery)
    assert response.status_code == 422, response.text

    bad_date = order_payload(equipment_id=1, start_offset_days=10)
    bad_date["items"][0]["start_date"] = "2026-13-40"
    assert _post_order(client, headers, bad_date).status_code == 422

    short_address = order_payload(equipment_id=1, start_offset_days=10, site_address="abc")
    assert _post_order(client, headers, short_address).status_code == 422

    short_phone = order_payload(equipment_id=1, start_offset_days=10, contact_phone="1")
    assert _post_order(client, headers, short_phone).status_code == 422

    missing_items = order_payload(equipment_id=1, start_offset_days=10)
    missing_items.pop("items")
    assert _post_order(client, headers, missing_items).status_code == 422

    response = _post_order(
        client, None, order_payload(equipment_id=1, start_offset_days=10)
    )
    assert response.status_code == 401, response.text


def test_order_access_control(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=20)

    assert client.get(f"/api/v1/orders/{order['id']}", headers=auth["client2"]).status_code == 403
    assert client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client2"]).status_code == 403
    assert set_status(client, auth["client2"], order["id"], "APPROVED").status_code == 403
    assert set_status(client, auth["client1"], order["id"], "APPROVED").status_code == 403
    assert client.post(
        f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["client1"]
    ).status_code == 403
    assert client.get(f"/api/v1/orders/{order['id']}").status_code == 401

    foreign_order = create_order(
        client,
        auth["client2"],
        equipment_id=1,
        start_offset_days=21,
        without_operator=True,
    )
    foreign_item_id = foreign_order["items"][0]["id"]
    response = client.post(
        f"/api/v1/orders/{foreign_order['id']}/items/{foreign_item_id}/document",
        files={"file": ("doc.pdf", b"%PDF-1.4\n", "application/pdf")},
        headers=auth["client1"],
    )
    assert response.status_code == 403, response.text

    client.post(
        f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["manager"]
    )
    invoice_id = client.get("/api/v1/invoices", headers=auth["client1"]).json()["items"][0]["id"]
    assert client.get(f"/api/v1/invoices/{invoice_id}", headers=auth["client2"]).status_code == 403
    assert client.patch(
        f"/api/v1/invoices/{invoice_id}/pay",
        json={"payment_method": "Банк"},
        headers=auth["client2"],
    ).status_code == 403
    assert client.get(
        f"/api/v1/orders/{order['id']}/download/contract", headers=auth["client2"]
    ).status_code == 403


def test_status_transition_rules(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=22)

    for target in ("COMPLETED", "IN_PROGRESS"):
        response = set_status(client, auth["manager"], order["id"], target)
        assert response.status_code == 409, f"{target}: {response.text}"
        assert "Недопустимый переход статуса" in response.json()["detail"]

    response = set_status(client, auth["manager"], order["id"], "NOPE")
    assert response.status_code == 422, response.text
    assert set_status(client, auth["client1"], order["id"], "APPROVED").status_code == 403


def test_cancel_rules(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=25)
    assert set_status(client, auth["manager"], order["id"], "APPROVED").status_code == 200
    assert set_status(client, auth["manager"], order["id"], "IN_PROGRESS").status_code == 200
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 409, response.text

    foreign = create_order(client, auth["client1"], equipment_id=1, start_offset_days=30)
    response = client.post(f"/api/v1/orders/{foreign['id']}/cancel", headers=auth["client2"])
    assert response.status_code == 403, response.text

    assert client.post("/api/v1/orders/999/cancel", headers=auth["client1"]).status_code == 404
    assert client.post(f"/api/v1/orders/{foreign['id']}/cancel").status_code == 401


def test_cancel_less_than_24_hours_is_rejected(client, auth):
    order = create_order(
        client,
        auth["client1"],
        equipment_id=1,
        start_offset_days=1,
        delivery_hours=10,
    )
    assert set_status(client, auth["manager"], order["id"], "APPROVED").status_code == 200
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 400, response.text
    assert "24" in response.json()["detail"]


def test_booking_conflict_at_approval_and_pending_observation(client, auth):
    params = {
        "equipment_id": 1,
        "start_date": (date.today() + timedelta(days=40)).isoformat(),
        "end_date": (date.today() + timedelta(days=41)).isoformat(),
    }
    first = create_order(client, auth["client1"], equipment_id=1, start_offset_days=40)
    response = client.get("/api/v1/orders/check-availability", params=params)
    assert response.status_code == 200, response.text
    assert response.json()["available"] is True

    second = create_order(client, auth["client2"], equipment_id=1, start_offset_days=40)
    response = client.get("/api/v1/orders/check-availability", params=params)
    assert response.status_code == 200, response.text
    # Наблюдение: заявка в статусе PENDING даты не резервирует.
    assert response.json()["available"] is True

    assert set_status(client, auth["manager"], first["id"], "APPROVED").status_code == 200

    response = client.get("/api/v1/orders/check-availability", params=params)
    assert response.status_code == 200, response.text
    availability = response.json()
    assert availability["available"] is False
    assert availability["conflict_order_id"] == first["id"]

    response = set_status(client, auth["manager"], second["id"], "APPROVED")
    assert response.status_code == 409, response.text
    conflict = response.json()["detail"]
    assert conflict["code"] == "BOOKING_CONFLICT"
    assert conflict["equipment_id"] == 1
    assert conflict["conflict_order_id"] == first["id"]

    still_pending = client.get(f"/api/v1/orders/{second['id']}", headers=auth["manager"])
    assert still_pending.json()["status"] == "PENDING"


def test_same_order_overlapping_positions_rejected(client, auth):
    start = date.today() + timedelta(days=50)
    payload = order_payload(equipment_id=1, start_offset_days=50, duration_days=4)
    payload["items"] = [
        {
            "equipment_id": 1,
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=2)).isoformat(),
            "without_operator": False,
        },
        {
            "equipment_id": 1,
            "start_date": (start + timedelta(days=1)).isoformat(),
            "end_date": (start + timedelta(days=3)).isoformat(),
            "without_operator": False,
        },
    ]
    response = _post_order(client, auth["client1"], payload)
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "BOOKING_CONFLICT"


def test_document_upload_and_verification_rules(client, auth):
    with_operator = create_order(
        client, auth["client1"], equipment_id=1, start_offset_days=30
    )
    item_id = with_operator["items"][0]["id"]
    response = client.post(
        f"/api/v1/orders/{with_operator['id']}/items/{item_id}/document",
        files={"file": ("doc.pdf", b"%PDF-1.4\n", "application/pdf")},
        headers=auth["client1"],
    )
    assert response.status_code == 400, response.text
    assert "оператор предоставляется компанией" in response.json()["detail"].lower()

    without_operator = create_order(
        client,
        auth["client1"],
        equipment_id=1,
        start_offset_days=31,
        without_operator=True,
    )
    item_id = without_operator["items"][0]["id"]
    response = client.post(
        f"/api/v1/orders/{without_operator['id']}/items/{item_id}/document",
        files={"file": ("doc.exe", b"MZ", "application/octet-stream")},
        headers=auth["client1"],
    )
    assert response.status_code == 400, response.text

    response = client.post(
        f"/api/v1/orders/{without_operator['id']}/items/{item_id}/document",
        files={"file": ("doc.pdf", b"%PDF-1.4\n", "application/pdf")},
    )
    assert response.status_code == 401, response.text

    response = client.patch(
        f"/api/v1/orders/{without_operator['id']}/items/{item_id}/verify-document",
        json={"operator_document_status": "VERIFIED"},
        headers=auth["client1"],
    )
    assert response.status_code == 403, response.text

    foreign = create_order(
        client,
        auth["client2"],
        equipment_id=1,
        start_offset_days=32,
        without_operator=True,
    )
    foreign_item_id = foreign["items"][0]["id"]
    response = client.post(
        f"/api/v1/orders/{foreign['id']}/items/{foreign_item_id}/document",
        files={"file": ("doc.pdf", b"%PDF-1.4\n", "application/pdf")},
        headers=auth["client1"],
    )
    assert response.status_code == 403, response.text


def test_rejected_document_blocks_approval(client, auth):
    order = create_order(
        client,
        auth["client1"],
        equipment_id=1,
        start_offset_days=33,
        without_operator=True,
    )
    item_id = order["items"][0]["id"]
    client.post(
        f"/api/v1/orders/{order['id']}/items/{item_id}/document",
        files={"file": ("doc.pdf", b"%PDF-1.4\n", "application/pdf")},
        headers=auth["client1"],
    )
    response = client.patch(
        f"/api/v1/orders/{order['id']}/items/{item_id}/verify-document",
        json={"operator_document_status": "REJECTED", "manager_notes": "Нечитаемо"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["operator_document_status"] == "REJECTED"

    response = set_status(client, auth["manager"], order["id"], "APPROVED")
    assert response.status_code == 400, response.text
    assert "не подтверждено" in response.json()["detail"].lower()


def test_document_cannot_be_verified_without_upload(client, auth):
    order = create_order(
        client,
        auth["client1"],
        equipment_id=1,
        start_offset_days=34,
        without_operator=True,
    )
    item_id = order["items"][0]["id"]
    assert order["items"][0]["operator_document_url"] is None
    response = client.patch(
        f"/api/v1/orders/{order['id']}/items/{item_id}/verify-document",
        json={"operator_document_status": "VERIFIED"},
        headers=auth["manager"],
    )
    assert response.status_code in (400, 422), response.text


def test_document_verification_rejects_terminal_statuses(client, auth):
    order = create_order(
        client,
        auth["client1"],
        equipment_id=1,
        start_offset_days=35,
        without_operator=True,
    )
    item_id = order["items"][0]["id"]
    client.post(
        f"/api/v1/orders/{order['id']}/items/{item_id}/document",
        files={"file": ("doc.pdf", b"%PDF-1.4\n", "application/pdf")},
        headers=auth["client1"],
    )
    response = client.patch(
        f"/api/v1/orders/{order['id']}/items/{item_id}/verify-document",
        json={"operator_document_status": "NOT_REQUIRED"},
        headers=auth["manager"],
    )
    assert response.status_code in (400, 422), response.text


def test_generated_pdf_is_not_public(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=36)
    generated = client.post(
        f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["manager"]
    ).json()
    response = client.get(generated["contract_pdf_url"])
    assert response.status_code == 404, response.text


def test_static_path_traversal_is_blocked(client):
    response = client.get("/static/uploads/generated_docs/../../.env")
    assert response.status_code == 404, response.text


def test_category_duplicate_cross_match_returns_400(client, auth):
    with TestClient(app, raise_server_exceptions=False) as raw:
        first = raw.post(
            "/api/v1/categories",
            json={"name": "Первая", "slug": "first"},
            headers=auth["admin"],
        )
        second = raw.post(
            "/api/v1/categories",
            json={"name": "Вторая", "slug": "second"},
            headers=auth["admin"],
        )
        assert first.status_code == 201, first.text
        assert second.status_code == 201, second.text

        response = raw.post(
            "/api/v1/categories",
            json={"name": "Первая", "slug": "second"},
            headers=auth["admin"],
        )
        assert response.status_code == 400, response.text


def test_category_and_equipment_management_rules(client, auth):
    category_payload = {"name": "Дубль", "slug": "dup", "description": "Категория"}
    assert client.post(
        "/api/v1/categories", json=category_payload, headers=auth["client1"]
    ).status_code == 403
    first = client.post(
        "/api/v1/categories", json=category_payload, headers=auth["manager"]
    )
    assert first.status_code == 201, first.text

    assert client.post(
        "/api/v1/categories",
        json={"name": "Дубль", "slug": "other"},
        headers=auth["manager"],
    ).status_code == 400
    assert client.post(
        "/api/v1/categories",
        json={"name": "Другое", "slug": "dup"},
        headers=auth["manager"],
    ).status_code == 400

    equipment_payload = {
        "category_id": 1,
        "name": "Новая единица",
        "description": "Описание техники",
        "price_per_shift": 100.0,
        "price_per_hour": 20.0,
    }
    assert client.post(
        "/api/v1/equipment", json=equipment_payload, headers=auth["client1"]
    ).status_code == 403
    assert client.delete("/api/v1/equipment/1", headers=auth["client1"]).status_code == 403
    assert client.put(
        "/api/v1/equipment/1", json={"price_per_shift": 0}, headers=auth["admin"]
    ).status_code == 422
    assert client.post(
        "/api/v1/equipment",
        json={**equipment_payload, "description": "abc"},
        headers=auth["manager"],
    ).status_code == 422

    response = client.delete("/api/v1/categories/1", headers=auth["admin"])
    assert response.status_code == 400, response.text
    assert client.delete("/api/v1/categories/999", headers=auth["admin"]).status_code == 404

    empty = client.post(
        "/api/v1/categories",
        json={"name": "Временная", "slug": "temporary"},
        headers=auth["manager"],
    ).json()
    assert client.delete(
        f"/api/v1/categories/{empty['id']}", headers=auth["manager"]
    ).status_code == 200
    assert client.delete(
        f"/api/v1/categories/{empty['id']}", headers=auth["manager"]
    ).status_code == 404


def test_maintenance_rejects_rented_status(client, auth):
    response = client.patch(
        "/api/v1/admin/equipment/3/maintenance",
        json={"status": "RENTED", "notes": "Некорректный статус"},
        headers=auth["manager"],
    )
    assert response.status_code == 422, response.text


def test_equipment_with_active_order_cannot_go_to_maintenance(client, auth):
    order = create_order(client, auth["client1"], equipment_id=3, start_offset_days=45)
    assert set_status(client, auth["manager"], order["id"], "APPROVED").status_code == 200

    response = client.patch(
        "/api/v1/admin/equipment/3/maintenance",
        json={"status": "MAINTENANCE", "notes": "ТО"},
        headers=auth["manager"],
    )
    assert response.status_code == 409, response.text
    assert "активные заказы" in response.json()["detail"]

    # Заказ остаётся рабочим: техника не ушла на ТО.
    assert client.get(f"/api/v1/orders/{order['id']}", headers=auth["manager"]).json()["status"] == "APPROVED"


def test_dashboard_and_timeline_rbac_and_validation(client, auth):
    assert client.get("/api/v1/admin/dashboard-stats", headers=auth["client1"]).status_code == 403
    assert client.get("/api/v1/admin/schedule-timeline", headers=auth["client1"]).status_code == 403

    response = client.get(
        "/api/v1/admin/schedule-timeline",
        params={
            "start_date": (date.today() + timedelta(days=10)).isoformat(),
            "end_date": date.today().isoformat(),
        },
        headers=auth["manager"],
    )
    assert response.status_code == 400, response.text

    assert client.patch(
        "/api/v1/admin/equipment/3/maintenance",
        json={"status": "NOPE"},
        headers=auth["manager"],
    ).status_code == 422
    assert client.patch(
        "/api/v1/admin/equipment/999/maintenance",
        json={"status": "MAINTENANCE"},
        headers=auth["manager"],
    ).status_code == 404


def test_invoice_business_rules(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=50)
    client.post(f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["manager"])
    invoice = client.get("/api/v1/invoices", headers=auth["client1"]).json()["items"][0]

    assert client.get(f"/api/v1/invoices/{invoice['id']}", headers=auth["client2"]).status_code == 403
    assert client.get("/api/v1/invoices", headers=auth["client2"]).json()["total"] == 0
    assert client.patch(
        f"/api/v1/invoices/{invoice['id']}/pay",
        json={"payment_method": "Банк"},
        headers=auth["client1"],
    ).status_code == 403

    response = client.patch(
        f"/api/v1/invoices/{invoice['id']}/pay",
        json={"payment_method": "Банк"},
        headers=auth["manager"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "PAID"

    response = client.patch(
        f"/api/v1/invoices/{invoice['id']}/pay",
        json={"payment_method": "Банк"},
        headers=auth["manager"],
    )
    assert response.status_code == 400, response.text
    assert "уже был оплачен" in response.json()["detail"].lower()

    response = client.patch(
        f"/api/v1/invoices/{invoice['id']}/cancel", headers=auth["manager"]
    )
    assert response.status_code == 400, response.text

    assert client.get("/api/v1/invoices/999", headers=auth["manager"]).status_code == 404
    assert client.get(
        "/api/v1/invoices", params={"status": "NOPE"}, headers=auth["manager"]
    ).status_code == 422
    assert client.get(
        "/api/v1/invoices", params={"page": 0}, headers=auth["manager"]
    ).status_code == 422

    second = create_order(client, auth["client1"], equipment_id=2, start_offset_days=51)
    client.post(f"/api/v1/orders/{second['id']}/generate-documents", headers=auth["manager"])
    cancelled = [
        item
        for item in client.get("/api/v1/invoices", headers=auth["client1"]).json()["items"]
        if item["order_id"] == second["id"]
    ][0]
    response = client.patch(
        f"/api/v1/invoices/{cancelled['id']}/cancel", headers=auth["manager"]
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED"

    response = client.patch(
        f"/api/v1/invoices/{cancelled['id']}/pay",
        json={"payment_method": "Банк"},
        headers=auth["manager"],
    )
    assert response.status_code == 400, response.text


def test_download_document_rules(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, start_offset_days=55)
    client.post(f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["manager"])
    token = _access_token(auth["client1"])

    assert client.get(f"/api/v1/orders/{order['id']}/download/contract").status_code == 401
    response = client.get(
        f"/api/v1/orders/{order['id']}/download/contract", params={"token": token}
    )
    assert response.status_code == 401, response.text

    response = client.get(
        f"/api/v1/orders/{order['id']}/download/nonsense", headers=auth["client1"]
    )
    assert response.status_code == 400, response.text
    assert client.get(
        f"/api/v1/orders/{order['id']}/download/contract", headers=auth["client2"]
    ).status_code == 403

    response = client.get(
        f"/api/v1/orders/{order['id']}/download/act_handover",
        params={"item_id": 999},
        headers=auth["client1"],
    )
    assert response.status_code == 404, response.text
    response = client.get(
        f"/api/v1/orders/{order['id']}/download/return_act", headers=auth["client1"]
    )
    assert response.status_code == 400, response.text
    assert client.get(
        "/api/v1/orders/999/download/contract", headers=auth["client1"]
    ).status_code == 404


def test_equipment_image_content_is_validated(client, auth):
    response = client.post(
        "/api/v1/equipment/1/images",
        files={"file": ("fake.png", b"MZ\x90\x00not-an-image", "image/png")},
        headers=auth["manager"],
    )
    assert response.status_code == 400, response.text


def test_svg_upload_is_rejected(client, auth):
    """SVG с активным содержимым отклоняется (закрыто по итогам ревью).

    Ранее файл принимался и отдавался с того же origin — это позволяло
    исполнить JS при прямом открытии картинки. Теперь SVG не входит в
    список разрешённых форматов изображений техники.
    """
    svg = (
        b'<svg xmlns="http://www.w3.org/2000/svg">'
        b"<script>alert(1)</script></svg>"
    )
    response = client.post(
        "/api/v1/equipment/1/images",
        files={"file": ("vector.svg", svg, "image/svg+xml")},
        headers=auth["manager"],
    )
    assert response.status_code == 400, response.text
