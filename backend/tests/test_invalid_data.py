"""Black-box тесты: только НЕКОРРЕКТНЫЕ данные (негативные сценарии)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.core.security import create_access_token
from tests.conftest import create_order, order_payload, set_status


# ------------------------------------------------------------------ аутентификация

def test_register_invalid_email(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "not-an-email",
            "password": "Password123!",
            "full_name_or_company": "Тестовый Пользователь",
        },
    )
    assert response.status_code == 422


def test_register_short_password(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "short@test.by",
            "password": "123",
            "full_name_or_company": "Тестовый Пользователь",
        },
    )
    assert response.status_code == 422


def test_register_duplicate_email(client):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "client1@test.by",
            "password": "Password123!",
            "full_name_or_company": "Дубликат Пользователь",
        },
    )
    assert response.status_code == 400


def test_login_wrong_password(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "client1@test.by", "password": "WrongPassword!"},
    )
    assert response.status_code == 401


def test_login_unknown_user(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "ghost@test.by", "password": "Password123!"},
    )
    assert response.status_code == 401


def test_me_without_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_with_garbage_token(client):
    response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert response.status_code == 401


def test_me_with_expired_token(client):
    expired = create_access_token(subject=1, expires_delta=timedelta(seconds=-10))
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401


def test_refresh_with_access_token_rejected(client, auth):
    access = auth["client1"]["Authorization"].split(" ", 1)[1]
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": access})
    assert response.status_code == 401


def test_refresh_with_garbage_rejected(client):
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": "garbage"})
    assert response.status_code == 401


# --------------------------------------------------------------------------- заказы

def test_order_past_start_date_rejected(client, auth):
    payload = order_payload(start_offset_days=-2)
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 422


def test_order_end_before_start_rejected(client, auth):
    start = date.today() + timedelta(days=3)
    payload = order_payload()
    payload["items"][0]["start_date"] = start.isoformat()
    payload["items"][0]["end_date"] = (start - timedelta(days=1)).isoformat()
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 422


def test_order_past_delivery_rejected(client, auth):
    payload = order_payload()
    payload["delivery_datetime"] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 422


def test_order_delivery_after_start_rejected(client, auth):
    payload = order_payload(start_offset_days=2)
    payload["delivery_datetime"] = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 422


def test_order_empty_items_rejected(client, auth):
    payload = order_payload()
    payload["items"] = []
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 422


def test_order_short_site_address_rejected(client, auth):
    payload = order_payload(site_address="ул")
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 422


def test_order_short_contact_phone_rejected(client, auth):
    payload = order_payload(contact_phone="123")
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 422


def test_order_unknown_equipment_rejected(client, auth):
    payload = order_payload(equipment_id=99999)
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 404


def test_order_archived_equipment_rejected(client, auth):
    payload = order_payload(equipment_id=4)
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 400


def test_order_maintenance_equipment_rejected(client, auth):
    payload = order_payload(equipment_id=5)
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 400


def test_order_without_operator_not_allowed(client, auth):
    payload = order_payload(equipment_id=2, without_operator=True)
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 400


def test_order_without_auth_rejected(client):
    response = client.post("/api/v1/orders", json=order_payload())
    assert response.status_code == 401


def test_create_order_malformed_json(client, auth):
    response = client.post(
        "/api/v1/orders",
        content="{not json",
        headers={**auth["client1"], "Content-Type": "application/json"},
    )
    assert response.status_code in (400, 422)


def test_unknown_order_returns_404(client, auth):
    assert client.get("/api/v1/orders/99999", headers=auth["client1"]).status_code == 404


def test_foreign_order_access_forbidden(client, auth):
    order = create_order(client, auth["client1"])
    assert client.get(f"/api/v1/orders/{order['id']}", headers=auth["client2"]).status_code == 403


def test_client_cannot_change_status(client, auth):
    order = create_order(client, auth["client1"])
    response = set_status(client, auth["client1"], order["id"], "APPROVED")
    assert response.status_code == 403


def test_invalid_status_value_rejected(client, auth):
    order = create_order(client, auth["client1"])
    response = client.patch(
        f"/api/v1/orders/{order['id']}/status",
        json={"status": "TELEPORTED"},
        headers=auth["manager"],
    )
    assert response.status_code == 422


def test_invalid_transition_from_pending_to_completed(client, auth):
    order = create_order(client, auth["client1"])
    response = set_status(client, auth["manager"], order["id"], "COMPLETED")
    assert response.status_code == 409


def test_cancel_unknown_order(client, auth):
    assert client.post("/api/v1/orders/99999/cancel", headers=auth["client1"]).status_code == 404


def test_cancel_already_cancelled_order(client, auth):
    order = create_order(client, auth["client1"])
    assert client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"]).status_code == 200
    second = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert second.status_code == 409


# ------------------------------------------------------------------------ каталог

def test_catalog_invalid_page_size_zero(client):
    assert client.get("/api/v1/equipment", params={"page_size": 0}).status_code == 422


def test_catalog_invalid_page_size_too_large(client):
    assert client.get("/api/v1/equipment", params={"page_size": 101}).status_code == 422


def test_catalog_unknown_equipment(client):
    assert client.get("/api/v1/equipment/99999").status_code == 404


def test_catalog_unknown_category(client):
    assert client.get("/api/v1/categories/does-not-exist").status_code == 404


def test_catalog_invalid_sort(client):
    assert client.get("/api/v1/equipment", params={"sort_by": "DROP TABLE"}).status_code == 422


# --------------------------------------------------------------- доступность/смета

def test_check_availability_end_before_start(client):
    response = client.get(
        "/api/v1/orders/check-availability",
        params={"equipment_id": 1, "start_date": "2026-12-10", "end_date": "2026-12-01"},
    )
    assert response.status_code == 400


def test_check_availability_unknown_equipment(client):
    response = client.get(
        "/api/v1/orders/check-availability",
        params={"equipment_id": 99999, "start_date": "2026-12-01", "end_date": "2026-12-02"},
    )
    assert response.status_code == 404


def test_calculate_cost_unknown_equipment(client):
    start = date.today() + timedelta(days=3)
    response = client.post(
        "/api/v1/orders/calculate-cost",
        json={
            "items": [
                {
                    "equipment_id": 99999,
                    "start_date": start.isoformat(),
                    "end_date": (start + timedelta(days=1)).isoformat(),
                }
            ]
        },
    )
    assert response.status_code == 404


# ------------------------------------------------------------------ документы/роли

def test_upload_invalid_extension_rejected(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, without_operator=True)
    item_id = order["items"][0]["id"]

    response = client.post(
        f"/api/v1/orders/{order['id']}/items/{item_id}/document",
        headers=auth["client1"],
        files={"file": ("virus.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert response.status_code == 400


def test_upload_document_to_wrong_item_rejected(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, without_operator=True)
    response = client.post(
        f"/api/v1/orders/{order['id']}/items/99999/document",
        headers=auth["client1"],
        files={"file": ("license.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert response.status_code == 404


def test_client_cannot_verify_document(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1, without_operator=True)
    item_id = order["items"][0]["id"]
    response = client.patch(
        f"/api/v1/orders/{order['id']}/items/{item_id}/verify-document",
        headers=auth["client1"],
        json={"operator_document_status": "VERIFIED"},
    )
    assert response.status_code == 403


def test_client_cannot_generate_documents(client, auth):
    order = create_order(client, auth["client1"])
    response = client.post(f"/api/v1/orders/{order['id']}/generate-documents", headers=auth["client1"])
    assert response.status_code == 403


def test_client_cannot_view_dashboard(client, auth):
    assert client.get("/api/v1/admin/dashboard-stats", headers=auth["client1"]).status_code == 403


def test_unauthorized_download_rejected(client):
    assert client.get("/api/v1/orders/1/download/contract").status_code == 401


def test_invalid_document_type_rejected(client, auth):
    order = create_order(client, auth["client1"])
    response = client.get(f"/api/v1/orders/{order['id']}/download/passport", headers=auth["manager"])
    assert response.status_code == 400
