"""Регрессионные тесты по итогам независимого code review.

Покрывают исправления H-1…H-5, M-1, M-3 и H-2:
- обязательный SECRET_KEY на чистом checkout;
- трактовка naive delivery_datetime как времени Минска;
- запрет пересекающихся позиций одной машины в одном заказе;
- границы правила отмены 24 часа;
- доверие X-Forwarded-For только при включённом флаге;
- закрытие прямой раздачи приватных файлов и защищённый endpoint удостоверений.
"""
from datetime import date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.rate_limit import reset_all_limiters
from tests.conftest import create_order, order_payload, set_status


# ------------------------------------------------------------------ H-1: ключ

def test_settings_without_secret_key_fails(monkeypatch):
    """Без SECRET_KEY приложение не должно стартовать (нет небезопасного дефолта)."""
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None)
    assert "SECRET_KEY" in str(exc_info.value)


# ------------------------------------------------------- H-2: время Минска

def test_naive_delivery_datetime_is_treated_as_minsk(client, auth):
    """Naive-время трактуется как Минск (UTC+3) и хранится/отдаётся в UTC."""
    payload = order_payload(equipment_id=2, start_offset_days=60)
    start = date.fromisoformat(payload["items"][0]["start_date"])
    payload["delivery_datetime"] = f"{start.isoformat()}T10:00:00"

    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 201, response.text

    value = response.json()["delivery_datetime"].replace("Z", "+00:00")
    expected = datetime(start.year, start.month, start.day, 7, 0, tzinfo=timezone.utc)
    assert datetime.fromisoformat(value) == expected


def test_aware_delivery_datetime_is_converted_to_utc(client, auth):
    """Время с явным смещением переводится в UTC без потери момента."""
    payload = order_payload(equipment_id=3, start_offset_days=61)
    start = date.fromisoformat(payload["items"][0]["start_date"])
    payload["delivery_datetime"] = f"{start.isoformat()}T10:00:00+02:00"

    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 201, response.text

    value = response.json()["delivery_datetime"].replace("Z", "+00:00")
    expected = datetime(start.year, start.month, start.day, 8, 0, tzinfo=timezone.utc)
    assert datetime.fromisoformat(value) == expected


# ------------------------------------------- M-1: пересечения внутри заказа

def _with_second_item(payload: dict, equipment_id: int, start: date, end: date) -> dict:
    second = dict(payload["items"][0])
    second["equipment_id"] = equipment_id
    second["start_date"] = start.isoformat()
    second["end_date"] = end.isoformat()
    payload["items"].append(second)
    return payload


def test_same_equipment_overlapping_items_in_one_order_conflict(client, auth):
    """Одна машина на пересекающиеся даты в одном заказе — 409, а не двойная бронь."""
    payload = order_payload(equipment_id=2, start_offset_days=10, duration_days=2)
    start = date.today() + timedelta(days=10)
    # Первая позиция: 10..11, вторая: 11..12 — день 11 пересекается.
    _with_second_item(payload, equipment_id=2, start=start + timedelta(days=1), end=start + timedelta(days=2))

    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "BOOKING_CONFLICT"
    assert detail["equipment_id"] == 2


def test_same_equipment_adjacent_items_in_one_order_allowed(client, auth):
    """Соседние (непересекающиеся) даты для одной машины в одном заказе допустимы."""
    payload = order_payload(equipment_id=2, start_offset_days=12, duration_days=2)
    start = date.today() + timedelta(days=12)
    # Первая позиция: 12..13, вторая: 14..15 — пересечения нет.
    _with_second_item(payload, equipment_id=2, start=start + timedelta(days=2), end=start + timedelta(days=3))

    response = client.post("/api/v1/orders", json=payload, headers=auth["client1"])
    assert response.status_code == 201, response.text
    assert len(response.json()["items"]) == 2


# --------------------------------------------------- H-5: правило 24 часов

def test_cancel_approved_23_5h_rejected(client, auth):
    """23.5 часа до подачи — меньше суток, клиент отменить не может."""
    order = create_order(client, auth["client1"], equipment_id=3, delivery_hours=23.5)
    assert set_status(client, auth["manager"], order["id"], "APPROVED").status_code == 200

    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 400, response.text
    assert "24" in response.json()["detail"]


def test_cancel_approved_24_5h_allowed(client, auth):
    """24.5 часа до подачи — правило соблюдено, отмена разрешена."""
    order = create_order(client, auth["client1"], equipment_id=3, delivery_hours=24.5)
    assert set_status(client, auth["manager"], order["id"], "APPROVED").status_code == 200

    response = client.post(f"/api/v1/orders/{order['id']}/cancel", headers=auth["client1"])
    assert response.status_code == 200, response.text


# ------------------------------------------------------ M-3: X-Forwarded-For

def _wrong_login(client, client_ip: str):
    return client.post(
        "/api/v1/auth/login",
        json={"email": "client1@test.by", "password": "WrongPassword!"},
        headers={"X-Forwarded-For": client_ip},
    )


def test_forwarded_for_does_not_bypass_limit_by_default(client, monkeypatch):
    """Если прокси не доверенный, смена X-Forwarded-For не обходит лимит."""
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_TRUST_PROXY", False)
    reset_all_limiters()

    for i in range(5):
        assert _wrong_login(client, f"10.0.0.{i}").status_code == 401

    assert _wrong_login(client, "10.0.0.6").status_code == 429


def test_forwarded_for_is_used_when_proxy_trusted(client, monkeypatch):
    """За доверенным прокси разные клиентские IP считаются отдельно."""
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_TRUST_PROXY", True)
    reset_all_limiters()

    for i in range(6):
        assert _wrong_login(client, f"10.0.0.{i}").status_code == 401


# ------------------------------------------- H-5: приватные файлы и endpoint

def _upload_license(client, order: dict, headers: dict) -> tuple[dict, bytes]:
    pdf = b"%PDF-1.4\nreview test license\n"
    item = order["items"][0]
    response = client.post(
        f"/api/v1/orders/{order['id']}/items/{item['id']}/document",
        files={"file": ("license.pdf", pdf, "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["items"][0], pdf


def test_private_static_directories_are_blocked(client):
    """Прямые ссылки /static/uploads/documents|generated_docs больше не раздают файлы."""
    for path in (
        "/static/uploads/documents/anything.pdf",
        "/static/uploads/documents",
        "/static/uploads/generated_docs/anything.pdf",
        "/static/uploads/generated_docs",
        "/static//uploads/documents/anything.pdf",
    ):
        response = client.get(path)
        assert response.status_code == 404, f"{path}: {response.status_code}"


def test_operator_document_endpoint_access_control(client, auth):
    """Удостоверение доступно владельцу, но не чужому клиенту и не анониму."""
    order = create_order(
        client, auth["client1"], equipment_id=1, start_offset_days=70, without_operator=True
    )
    item, pdf = _upload_license(client, order, auth["client1"])

    # Старый публичный URL: файл физически есть, но прямой доступ закрыт.
    assert client.get(item["operator_document_url"]).status_code == 404

    url = f"/api/v1/orders/{order['id']}/items/{item['id']}/document"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=auth["client2"]).status_code == 403

    owner = client.get(url, headers=auth["client1"])
    assert owner.status_code == 200, owner.text
    assert owner.content == pdf

    staff = client.get(url, headers=auth["manager"])
    assert staff.status_code == 200, staff.text
