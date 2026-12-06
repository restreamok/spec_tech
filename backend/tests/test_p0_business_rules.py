"""P0: бизнес-правила — статус-машина, отмена ≥24ч, конфликты бронирования."""
import asyncio
import os

import httpx
import pytest

from tests.conftest import (
    TEST_DATABASE_URL,
    create_order,
    order_payload,
    set_status,
)

IS_POSTGRES = TEST_DATABASE_URL.startswith("postgresql")


def _advance_to(client, headers, order_id: int, target: str) -> None:
    """Переводит заказ в целевой статус только разрешёнными переходами."""
    path = {
        "PENDING": [],
        "UNDER_REVIEW": ["UNDER_REVIEW"],
        "APPROVED": ["APPROVED"],
        "IN_PROGRESS": ["APPROVED", "IN_PROGRESS"],
        "COMPLETED": ["APPROVED", "IN_PROGRESS", "COMPLETED"],
        "REJECTED": ["REJECTED"],
        "CANCELLED": ["CANCELLED"],
    }[target]
    for status in path:
        response = set_status(client, headers, order_id, status, notes="Причина отказа" if status == "REJECTED" else None)
        assert response.status_code == 200, f"{status}: {response.text}"


# ---------------------------------------------------------------- статус-машина

def test_valid_lifecycle_pending_to_completed(client, auth):
    """Допустимый путь PENDING → APPROVED → IN_PROGRESS → COMPLETED."""
    order = create_order(client, auth["client1"])
    assert order["status"] == "PENDING"

    assert set_status(client, auth["manager"], order["id"], "APPROVED").status_code == 200
    assert set_status(client, auth["manager"], order["id"], "IN_PROGRESS").status_code == 200
    completed = set_status(client, auth["manager"], order["id"], "COMPLETED")
    assert completed.status_code == 200
    assert completed.json()["status"] == "COMPLETED"


def test_pending_to_under_review_allowed(client, auth):
    order = create_order(client, auth["client1"])
    response = set_status(client, auth["manager"], order["id"], "UNDER_REVIEW")
    assert response.status_code == 200
    assert response.json()["status"] == "UNDER_REVIEW"


@pytest.mark.parametrize(
    "from_status,target",
    [
        ("PENDING", "IN_PROGRESS"),
        ("PENDING", "COMPLETED"),
        ("UNDER_REVIEW", "IN_PROGRESS"),
        ("UNDER_REVIEW", "COMPLETED"),
        ("APPROVED", "PENDING"),
        ("APPROVED", "COMPLETED"),
        ("IN_PROGRESS", "APPROVED"),
        ("COMPLETED", "APPROVED"),
        ("REJECTED", "APPROVED"),
        ("CANCELLED", "APPROVED"),
    ],
)
def test_invalid_transition_returns_409(client, auth, from_status, target):
    """Недопустимые переходы статусов → 409 (P0-7)."""
    order = create_order(client, auth["client1"])
    _advance_to(client, auth["manager"], order["id"], from_status)

    response = set_status(client, auth["manager"], order["id"], target)
    assert response.status_code == 409, response.text

    # Статус не изменился
    current = client.get(f"/api/v1/orders/{order['id']}", headers=auth["manager"])
    assert current.json()["status"] == from_status


def test_terminal_statuses_have_no_transitions(client, auth):
    order = create_order(client, auth["client1"])
    set_status(client, auth["manager"], order["id"], "REJECTED", notes="Не подходит объект")

    for target in ("PENDING", "UNDER_REVIEW", "APPROVED", "IN_PROGRESS", "COMPLETED", "CANCELLED"):
        assert set_status(client, auth["manager"], order["id"], target).status_code == 409


def test_reject_requires_manager_notes(client, auth):
    order = create_order(client, auth["client1"])
    response = set_status(client, auth["manager"], order["id"], "REJECTED")
    assert response.status_code == 400
    assert "manager_notes" in response.json()["detail"]

    ok = set_status(client, auth["manager"], order["id"], "REJECTED", notes="Нет свободной техники")
    assert ok.status_code == 200
    assert ok.json()["manager_notes"] == "Нет свободной техники"


def test_approve_without_verified_operator_document_is_blocked(client, auth):
    """APPROVED для позиции без оператора требует VERIFIED-документ."""
    order = create_order(client, auth["client1"], equipment_id=1, without_operator=True)
    assert order["status"] == "UNDER_REVIEW"

    blocked = set_status(client, auth["manager"], order["id"], "APPROVED")
    assert blocked.status_code == 400
    assert "удостоверение" in blocked.json()["detail"].lower()


# ------------------------------------------------------------------- отмена 24ч

def test_cancel_pending_always_allowed(client, auth):
    order = create_order(client, auth["client1"])
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"


def test_cancel_approved_more_than_24h_allowed(client, auth):
    order = create_order(client, auth["client1"], delivery_hours=25)
    set_status(client, auth["manager"], order["id"], "APPROVED")

    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CANCELLED"


def test_cancel_approved_less_than_24h_rejected(client, auth):
    order = create_order(client, auth["client1"], delivery_hours=23)
    set_status(client, auth["manager"], order["id"], "APPROVED")

    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 400, response.text
    assert "24" in response.json()["detail"]


def test_cancel_approved_23h59_rejected(client, auth):
    order = create_order(client, auth["client1"], delivery_hours=23)
    set_status(client, auth["manager"], order["id"], "APPROVED")
    # 23 часа 59 минут = 23.9833 ч (delivery_hours целочисленный, берём 23 и проверяем текст)
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 400


def test_cancel_in_progress_forbidden(client, auth):
    order = create_order(client, auth["client1"])
    _advance_to(client, auth["manager"], order["id"], "IN_PROGRESS")

    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 409


def test_staff_can_cancel_approved_within_24h(client, auth):
    order = create_order(client, auth["client1"], delivery_hours=2)
    set_status(client, auth["manager"], order["id"], "APPROVED")

    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["manager"])
    assert response.status_code == 200, response.text


def test_foreign_customer_cannot_cancel(client, auth):
    order = create_order(client, auth["client1"])
    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client2"])
    assert response.status_code == 403


# --------------------------------------------------------- конфликты бронирования

def test_booking_conflict_on_approval_returns_409_structured(client, auth):
    """P0-6: конфликт при одобрении — единый формат 409."""
    first = create_order(client, auth["client1"], equipment_id=2, start_offset_days=3, duration_days=3)
    second = create_order(client, auth["client2"], equipment_id=2, start_offset_days=4, duration_days=1)

    assert set_status(client, auth["manager"], first["id"], "APPROVED").status_code == 200

    conflict = set_status(client, auth["manager"], second["id"], "APPROVED")
    assert conflict.status_code == 409, conflict.text
    detail = conflict.json()["detail"]
    assert detail["code"] == "BOOKING_CONFLICT"
    assert detail["conflict_order_id"] == first["id"]
    assert detail["equipment_id"] == 2


def test_booking_conflict_on_creation_returns_409_structured(client, auth):
    first = create_order(client, auth["client1"], equipment_id=3, start_offset_days=5, duration_days=2)
    set_status(client, auth["manager"], first["id"], "APPROVED")

    response = client.post(
        "/api/v1/orders",
        json=order_payload(equipment_id=3, start_offset_days=5, duration_days=2),
        headers=auth["client2"],
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "BOOKING_CONFLICT"


@pytest.mark.skipif(not IS_POSTGRES, reason="Конкурентность проверяется только на PostgreSQL (TEST_DATABASE_URL)")
def test_concurrent_approvals_only_one_succeeds(client, auth):
    """P0-5: два параллельных одобрения одной машины — ровно один успех, второй 409."""
    first = create_order(client, auth["client1"], equipment_id=2, start_offset_days=7, duration_days=2)
    second = create_order(client, auth["client2"], equipment_id=2, start_offset_days=8, duration_days=1)
    headers = auth["manager"]

    async def approve_both():
        from app.main import app

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            return await asyncio.gather(
                ac.patch(f"/api/v1/orders/{first['id']}/status", json={"status": "APPROVED"}, headers=headers),
                ac.patch(f"/api/v1/orders/{second['id']}/status", json={"status": "APPROVED"}, headers=headers),
            )

    responses = asyncio.run(approve_both())
    codes = sorted(response.status_code for response in responses)
    assert codes == [200, 409], [(r.status_code, r.text) for r in responses]
