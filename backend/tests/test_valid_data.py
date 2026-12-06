"""Black-box тесты: только КОРРЕКТНЫЕ данные (happy path)."""
from datetime import date, timedelta

import pytest

from tests.conftest import PASSWORDS, USERS, create_order, login, order_payload, set_status


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] in ("ok", "healthy", "online")


def test_auth_full_valid_flow(client):
    register = client.post(
        "/api/v1/auth/register",
        json={
            "email": "newuser@test.by",
            "password": "StrongPass123!",
            "full_name_or_company": "Новый Пользователь",
            "phone": "+375291112244",
            "customer_type": "individual",
        },
    )
    assert register.status_code == 201, register.text
    assert register.json()["role"] == "CUSTOMER"

    tokens = client.post(
        "/api/v1/auth/login",
        json={"email": "newuser@test.by", "password": "StrongPass123!"},
    )
    assert tokens.status_code == 200
    access = tokens.json()["access_token"]
    refresh = tokens.json()["refresh_token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["email"] == "newuser@test.by"

    updated = client.patch(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access}"},
        json={"phone": "+375293334455"},
    )
    assert updated.status_code == 200
    assert updated.json()["phone"] == "+375293334455"

    renewed = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert renewed.status_code == 200
    assert renewed.json()["access_token"]


def test_catalog_valid_filters_and_pagination(client):
    response = client.get(
        "/api/v1/equipment",
        params={
            "category_slug": "excavators",
            "min_price": 100,
            "max_price": 2000,
            "delivery_type": "LOWBOY_TRAILER",
            "allow_without_operator": "true",
            "sort_by": "price_asc",
            "page": 1,
            "page_size": 50,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["page_size"] == 50
    assert data["page"] == 1
    assert data["total"] >= 1
    assert all(item["status"] != "ARCHIVED" for item in data["items"])


def test_catalog_page_size_respected(client):
    response = client.get("/api/v1/equipment", params={"page_size": 2})
    assert response.status_code == 200
    assert len(response.json()["items"]) <= 2
    assert response.json()["page_size"] == 2


def test_equipment_card_valid(client):
    response = client.get("/api/v1/equipment/1")
    assert response.status_code == 200
    assert response.json()["id"] == 1
    assert response.json()["category"]["slug"] == "excavators"


def test_calculate_cost_valid(client):
    start = date.today() + timedelta(days=3)
    end = start + timedelta(days=2)
    response = client.post(
        "/api/v1/orders/calculate-cost",
        json={
            "items": [
                {"equipment_id": 1, "start_date": start.isoformat(), "end_date": end.isoformat(), "without_operator": False}
            ]
        },
    )
    assert response.status_code == 200
    data = response.json()
    # 1000 BYN × 3 смены + 100 BYN доставка
    assert data["items"][0]["shifts_count"] == 3
    assert data["total_cost"] == 3100.0


def test_check_availability_valid(client):
    start = date.today() + timedelta(days=10)
    end = start + timedelta(days=1)
    response = client.get(
        "/api/v1/orders/check-availability",
        params={"equipment_id": 1, "start_date": start.isoformat(), "end_date": end.isoformat()},
    )
    assert response.status_code == 200
    assert response.json()["available"] is True


def test_create_order_valid_totals(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, duration_days=3)
    assert order["status"] == "PENDING"
    assert len(order["items"]) == 1
    assert order["items"][0]["shifts_count"] == 3
    assert order["items"][0]["price_per_shift_snapshot"] == 1000.0
    assert order["total_shifts_cost"] == 3000.0
    assert order["total_delivery_cost"] == 100.0
    assert order["total_cost"] == 3100.0


def test_order_lifecycle_valid(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1)
    order_id = order["id"]

    approved = set_status(client, auth["manager"], order_id, "APPROVED")
    assert approved.status_code == 200
    in_progress = set_status(client, auth["manager"], order_id, "IN_PROGRESS")
    assert in_progress.status_code == 200
    completed = set_status(client, auth["manager"], order_id, "COMPLETED")
    assert completed.status_code == 200
    assert completed.json()["status"] == "COMPLETED"


def test_client_sees_only_own_orders_valid(client, auth):
    own = create_order(client, auth["client1"])
    create_order(client, auth["client2"], equipment_id=2)

    listing = client.get("/api/v1/orders", headers=auth["client1"])
    assert listing.status_code == 200
    ids = [item["id"] for item in listing.json()["items"]]
    assert own["id"] in ids
    assert len(ids) == 1

    staff_listing = client.get("/api/v1/orders", headers=auth["manager"])
    assert staff_listing.json()["total"] == 2


def test_documents_generation_and_secure_download_valid(client, auth, tmp_path):
    order = create_order(client, auth["client1"], equipment_id=2)
    set_status(client, auth["manager"], order["id"], "APPROVED")

    generated = client.post(f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["manager"])
    assert generated.status_code == 200, generated.text
    body = generated.json()
    assert body["contract_pdf_url"]
    assert body["invoice_pdf_url"]

    pdf = client.get(f"/api/v1/orders/{order['id']}/download/contract", headers=auth["client1"])
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")


def test_invoice_list_valid(client, auth):
    order = create_order(client, auth["client1"], equipment_id=2)
    set_status(client, auth["manager"], order["id"], "APPROVED")
    client.post(f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["manager"])

    invoices = client.get("/api/v1/invoices", headers=auth["client1"])
    assert invoices.status_code == 200
    assert invoices.json()["total"] >= 1

    invoice_id = invoices.json()["items"][0]["id"]
    paid = client.patch(
        f"/api/v1/invoices/{invoice_id}/pay",
        headers=auth["manager"],
        json={"payment_method": "bank_transfer"},
    )
    assert paid.status_code == 200
    assert paid.json()["status"] == "PAID"


def test_dispatcher_dashboard_valid(client, auth):
    stats = client.get("/api/v1/admin/dashboard-stats", headers=auth["manager"])
    assert stats.status_code == 200
    timeline = client.get("/api/v1/admin/schedule-timeline", headers=auth["manager"])
    assert timeline.status_code == 200


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_staff_login_valid(client, role):
    headers = login(client, role)
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == USERS[role][0]
