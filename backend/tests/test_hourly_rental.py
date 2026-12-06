"""Почасовая аренда: расчёт, валидация и конфликты бронирования."""
import asyncio
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import update

from app.models.order import Order, RentalMode
from app.services.pricing import (
    RentalTermsError,
    calculate_item_pricing,
    hourly_end_time,
)
from tests.conftest import TestSessionLocal, create_order, set_status


def _start_date(offset_days: int = 2) -> date:
    return date.today() + timedelta(days=offset_days)


def hourly_payload(
    equipment_id: int = 1,
    start_offset_days: int = 2,
    start_time: str = "10:00",
    hours_count: int = 3,
    **overrides,
) -> dict:
    start = _start_date(start_offset_days)
    payload = {
        "site_address": "г. Минск, ул. Тестовая, 1",
        "contact_name": "Тестовый Прораб",
        "contact_phone": "+375291234567",
        "delivery_datetime": datetime.combine(start, time(8, 0)).isoformat(),
        "items": [
            {
                "equipment_id": equipment_id,
                "rental_mode": "HOURLY",
                "start_date": start.isoformat(),
                "start_time": start_time,
                "hours_count": hours_count,
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_hourly_cost_calculation(client):
    """3 часа крана: 3 × 150 + доставка 100."""
    response = client.post(
        "/api/v1/orders/calculate-cost",
        json=hourly_payload(equipment_id=1, hours_count=3),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    item = body["items"][0]

    assert item["rental_mode"] == "HOURLY"
    assert item["hours_count"] == 3
    assert item["shifts_count"] == 0
    assert item["price_per_hour"] == 150.0
    assert item["hours_cost"] == 450.0
    assert item["work_cost"] == 450.0
    assert item["delivery_price"] == 100.0
    assert item["item_total"] == 550.0
    assert item["savings_vs_shift"] == 0.0

    assert body["total_hourly_cost"] == 450.0
    assert body["total_shifts_cost"] == 0.0
    assert body["total_cost"] == 550.0


def test_hourly_cost_shows_shift_saving(client):
    """8 часов дороже смены: подсказка об экономии 200 BYN."""
    response = client.post(
        "/api/v1/orders/calculate-cost",
        json=hourly_payload(equipment_id=1, hours_count=8),
    )
    assert response.status_code == 200, response.text
    item = response.json()["items"][0]

    assert item["hours_cost"] == 1200.0
    assert item["shift_cost_for_day"] == 1000.0
    assert item["savings_vs_shift"] == 200.0


@pytest.mark.parametrize(
    "item_patch",
    [
        {"start_time": "07:00", "hours_count": 2},   # раньше рабочего окна
        {"start_time": "19:00", "hours_count": 2},   # позже 20:00
        {"start_time": "10:00", "hours_count": 1},   # меньше минимума
        {"start_time": "10:00", "hours_count": 13},  # больше максимума
        {"start_time": None, "hours_count": 2},      # нет времени
        {"start_time": "10:00", "hours_count": None},  # нет часов
    ],
)
def test_hourly_invalid_terms(client, item_patch):
    payload = hourly_payload()
    payload["items"][0].update(item_patch)
    response = client.post("/api/v1/orders/calculate-cost", json=payload)
    assert response.status_code == 422, response.text


def test_hourly_must_finish_same_day(client):
    payload = hourly_payload()
    payload["items"][0]["end_date"] = (
        _start_date(2) + timedelta(days=1)
    ).isoformat()
    response = client.post("/api/v1/orders/calculate-cost", json=payload)
    assert response.status_code == 422, response.text


def test_shift_item_rejects_hourly_fields(client):
    payload = hourly_payload()
    payload["items"][0]["rental_mode"] = "SHIFT"
    payload["items"][0]["end_date"] = payload["items"][0]["start_date"]
    response = client.post("/api/v1/orders/calculate-cost", json=payload)
    assert response.status_code == 422, response.text


def test_create_hourly_order_snapshots(client, auth):
    response = client.post(
        "/api/v1/orders",
        json=hourly_payload(equipment_id=1, hours_count=4),
        headers=auth["client1"],
    )
    assert response.status_code == 201, response.text
    order = response.json()
    item = order["items"][0]

    assert order["total_hourly_cost"] == 600.0
    assert order["total_shifts_cost"] == 0.0
    assert order["total_cost"] == 700.0
    assert order["customer_type_snapshot"] == "INDIVIDUAL"

    assert item["rental_mode"] == "HOURLY"
    assert item["start_time"] == "10:00:00"
    assert item["hours_count"] == 4
    assert item["shifts_count"] == 0
    assert item["price_per_hour_snapshot"] == 150.0
    assert item["hours_cost"] == 600.0
    assert item["total_item_price"] == 700.0


def test_hourly_conflict_with_approved_hourly(client, auth):
    first = client.post(
        "/api/v1/orders",
        json=hourly_payload(start_time="10:00", hours_count=2),
        headers=auth["client1"],
    )
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]
    assert set_status(client, auth["manager"], first_id, "APPROVED").status_code == 200

    overlapping = client.post(
        "/api/v1/orders",
        json=hourly_payload(start_time="11:00", hours_count=2),
        headers=auth["client2"],
    )
    assert overlapping.status_code == 409, overlapping.text
    assert overlapping.json()["detail"]["code"] == "BOOKING_CONFLICT"
    assert overlapping.json()["detail"]["conflict_order_id"] == first_id

    # Соседний интервал в тот же день свободен.
    free = client.post(
        "/api/v1/orders",
        json=hourly_payload(start_time="12:00", hours_count=2),
        headers=auth["client2"],
    )
    assert free.status_code == 201, free.text


def test_shift_blocks_hourly_and_vice_versa(client, auth):
    shift = create_order(client, auth["client1"], equipment_id=1)
    assert set_status(client, auth["manager"], shift["id"], "APPROVED").status_code == 200

    hourly = client.post(
        "/api/v1/orders",
        json=hourly_payload(start_offset_days=2, start_time="10:00", hours_count=2),
        headers=auth["client2"],
    )
    assert hourly.status_code == 409, hourly.text

    # Обратная ситуация: одобренная почасовая блокирует смену в тот же день.
    hourly_order = client.post(
        "/api/v1/orders",
        json=hourly_payload(start_offset_days=5, start_time="10:00", hours_count=2),
        headers=auth["client1"],
    )
    assert hourly_order.status_code == 201, hourly_order.text
    hourly_id = hourly_order.json()["id"]
    assert set_status(client, auth["manager"], hourly_id, "APPROVED").status_code == 200

    shift_payload = {
        "site_address": "г. Минск, ул. Тестовая, 1",
        "contact_name": "Тестовый Прораб",
        "contact_phone": "+375291234567",
        "delivery_datetime": datetime.combine(
            _start_date(5), time(8, 0)
        ).isoformat(),
        "items": [
            {
                "equipment_id": 1,
                "start_date": _start_date(5).isoformat(),
                "end_date": _start_date(5).isoformat(),
            }
        ],
    }
    conflict = client.post("/api/v1/orders", json=shift_payload, headers=auth["client2"])
    assert conflict.status_code == 409, conflict.text


def test_self_overlap_hourly_in_one_order(client, auth):
    start = _start_date(2)
    payload = {
        "site_address": "г. Минск, ул. Тестовая, 1",
        "contact_name": "Тестовый Прораб",
        "contact_phone": "+375291234567",
        "delivery_datetime": datetime.combine(start, time(8, 0)).isoformat(),
        "items": [
            {
                "equipment_id": 1,
                "rental_mode": "HOURLY",
                "start_date": start.isoformat(),
                "start_time": "10:00",
                "hours_count": 2,
            },
            {
                "equipment_id": 1,
                "rental_mode": "HOURLY",
                "start_date": start.isoformat(),
                "start_time": "11:00",
                "hours_count": 2,
            },
        ],
    }
    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 409, response.text


def test_check_availability_hourly(client, auth):
    created = client.post(
        "/api/v1/orders",
        json=hourly_payload(start_time="10:00", hours_count=2),
        headers=auth["client1"],
    )
    assert created.status_code == 201, created.text
    assert set_status(
        client, auth["manager"], created.json()["id"], "APPROVED"
    ).status_code == 200

    params = {
        "equipment_id": 1,
        "start_date": _start_date(2).isoformat(),
        "rental_mode": "HOURLY",
        "start_time": "11:00",
        "hours_count": 2,
    }
    busy = client.get("/api/v1/orders/check-availability", params=params)
    assert busy.status_code == 200, busy.text
    assert busy.json()["available"] is False
    assert busy.json()["end_time"] == "13:00:00"

    params["start_time"] = "12:00"
    free = client.get("/api/v1/orders/check-availability", params=params)
    assert free.status_code == 200, free.text
    assert free.json()["available"] is True


def test_hourly_end_time_boundaries():
    assert hourly_end_time(time(8, 0), 12) == time(20, 0)
    assert hourly_end_time(time(18, 0), 2) == time(20, 0)
    with pytest.raises(RentalTermsError):
        hourly_end_time(time(18, 0), 3)


def test_pricing_service_matches_api():
    pricing = calculate_item_pricing(
        rental_mode=RentalMode.HOURLY,
        price_per_shift=1000.0,
        price_per_hour=150.0,
        delivery_price=100.0,
        start_date=_start_date(2),
        end_date=_start_date(2),
        start_time=time(10, 0),
        hours_count=2,
    )
    assert pricing.hours_cost == 300.0
    assert pricing.item_total == 400.0
    assert pricing.shifts_count == 0


def _set_customer_type_snapshot(order_id: int, value: str) -> None:
    async def _update() -> None:
        async with TestSessionLocal() as session:
            await session.execute(
                update(Order)
                .where(Order.id == order_id)
                .values(customer_type_snapshot=value)
            )
            await session.commit()

    asyncio.run(_update())


def test_individual_can_download_offer_and_receipt(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1)
    assert order["customer_type_snapshot"] == "INDIVIDUAL"

    for doc_type in ("offer", "receipt"):
        response = client.get(
            f"/api/v1/orders/{order['id']}/download/{doc_type}",
            headers=auth["client1"],
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "application/pdf"
        assert response.content.startswith(b"%PDF-")


def test_legal_entity_cannot_download_offer_or_receipt(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1)
    _set_customer_type_snapshot(order["id"], "LEGAL_ENTITY")

    for doc_type in ("offer", "receipt"):
        response = client.get(
            f"/api/v1/orders/{order['id']}/download/{doc_type}",
            headers=auth["manager"],
        )
        assert response.status_code == 400, response.text
        assert "физического лица" in response.json()["detail"]


def test_foreign_client_cannot_download_individual_offer(client, auth):
    order = create_order(client, auth["client1"], equipment_id=1)

    response = client.get(
        f"/api/v1/orders/{order['id']}/download/offer",
        headers=auth["client2"],
    )
    assert response.status_code == 403, response.text
