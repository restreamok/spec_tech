"""Регистрация физлица и подтверждение телефона."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import settings
from tests.conftest import USERS

REGISTRATION = {
    "email": "individual@test.by",
    "password": "StrongPass123!",
    "full_name_or_company": "Иванов Иван Иванович",
    "phone": "+375 (29) 123-45-67",
    "customer_type": "INDIVIDUAL",
}


def _register(client, **overrides) -> dict:
    payload = {**REGISTRATION, **overrides}
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _login(client, email: str, password: str = "StrongPass123!") -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_register_individual_normalizes_phone(client):
    user = _register(client)
    assert user["customer_type"] == "INDIVIDUAL"
    assert user["phone"] == "+375291234567"
    assert user["phone_verified_at"] is None


def test_send_and_verify_phone_enables_ordering(client):
    _register(client)
    headers = _login(client, REGISTRATION["email"])

    sent = client.post(
        "/api/v1/auth/phone/send-code",
        json={"phone": REGISTRATION["phone"]},
        headers=headers,
    )
    assert sent.status_code == 200, sent.text
    code = sent.json()["debug_code"]
    assert code and len(code) == 6

    verified = client.post(
        "/api/v1/auth/phone/verify",
        json={"phone": REGISTRATION["phone"], "code": code},
        headers=headers,
    )
    assert verified.status_code == 200, verified.text
    assert verified.json() == {"verified": True, "phone": "+375291234567"}

    status_response = client.get("/api/v1/auth/phone/status", headers=headers)
    assert status_response.status_code == 200
    assert status_response.json()["verified"] is True


def test_order_requires_verified_phone(client):
    _register(client)
    headers = _login(client, REGISTRATION["email"])

    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        hour=8, minute=0, second=0, microsecond=0
    )
    payload = {
        "site_address": "г. Минск, ул. Тестовая, 1",
        "contact_name": "Иванов Иван",
        "contact_phone": "+375291234567",
        "delivery_datetime": (start.replace(hour=8, minute=0)).isoformat(),
        "items": [
            {
                "equipment_id": 2,
                "rental_mode": "HOURLY",
                "start_date": start.date().isoformat(),
                "start_time": "10:00",
                "hours_count": 2,
            }
        ],
    }
    response = client.post("/api/v1/orders", json=payload, headers=headers)
    assert response.status_code == 403, response.text
    assert response.json()["detail"]["code"] == "PHONE_NOT_VERIFIED"


def test_wrong_code_limits_attempts(client):
    _register(client)
    headers = _login(client, REGISTRATION["email"])
    client.post(
        "/api/v1/auth/phone/send-code",
        json={"phone": REGISTRATION["phone"]},
        headers=headers,
    )

    statuses = []
    for _ in range(settings.SMS_MAX_ATTEMPTS):
        response = client.post(
            "/api/v1/auth/phone/verify",
            json={"phone": REGISTRATION["phone"], "code": "000000"},
            headers=headers,
        )
        statuses.append(response.status_code)

    assert statuses[:-1] == [400] * (settings.SMS_MAX_ATTEMPTS - 1)
    assert statuses[-1] == 429


def test_resend_cooldown(client):
    _register(client)
    headers = _login(client, REGISTRATION["email"])

    first = client.post(
        "/api/v1/auth/phone/send-code",
        json={"phone": REGISTRATION["phone"]},
        headers=headers,
    )
    assert first.status_code == 200

    second = client.post(
        "/api/v1/auth/phone/send-code",
        json={"phone": REGISTRATION["phone"]},
        headers=headers,
    )
    assert second.status_code == 429
    assert "Retry-After" in second.headers


def test_daily_code_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "SMS_RESEND_COOLDOWN_SECONDS", 0)
    _register(client)
    headers = _login(client, REGISTRATION["email"])

    for _ in range(settings.SMS_MAX_PER_PHONE_PER_DAY):
        response = client.post(
            "/api/v1/auth/phone/send-code",
            json={"phone": REGISTRATION["phone"]},
            headers=headers,
        )
        assert response.status_code == 200, response.text

    over_limit = client.post(
        "/api/v1/auth/phone/send-code",
        json={"phone": REGISTRATION["phone"]},
        headers=headers,
    )
    assert over_limit.status_code == 429


def test_phone_cannot_be_bound_to_two_accounts(client):
    _register(client)
    headers = _login(client, REGISTRATION["email"])
    sent = client.post(
        "/api/v1/auth/phone/send-code",
        json={"phone": REGISTRATION["phone"]},
        headers=headers,
    )
    client.post(
        "/api/v1/auth/phone/verify",
        json={"phone": REGISTRATION["phone"], "code": sent.json()["debug_code"]},
        headers=headers,
    )

    _register(client, email="second@test.by")
    second_headers = _login(client, "second@test.by")
    response = client.post(
        "/api/v1/auth/phone/send-code",
        json={"phone": REGISTRATION["phone"]},
        headers=second_headers,
    )
    assert response.status_code == 409, response.text


def test_invalid_phone_rejected(client):
    response = client.post(
        "/api/v1/auth/register",
        json={**REGISTRATION, "phone": "123"},
    )
    assert response.status_code == 422


def test_demo_user_is_grandfathered(client, auth):
    """Тестовые аккаунты подтверждены и могут оформлять заказы."""
    me = client.get("/api/v1/auth/me", headers=auth["client1"])
    assert me.status_code == 200
    assert me.json()["phone_verified_at"] is not None
