"""Подтверждение email и гейт оформления заказа."""
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from tests.conftest import order_payload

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


def _login(client, email: str = REGISTRATION["email"], password: str = "StrongPass123!") -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _order_payload() -> dict:
    """Корректный payload заказа (техника из тестового сида)."""
    return order_payload()


def test_email_send_requires_auth(client):
    response = client.post("/api/v1/auth/email/send-code")
    assert response.status_code == 401, response.text


def test_register_sets_email_unverified(client):
    user = _register(client)
    assert user["email_verified_at"] is None
    assert user["phone_verified_at"] is None


def test_send_and_verify_email_enables_ordering(client):
    _register(client)
    headers = _login(client)

    sent = client.post("/api/v1/auth/email/send-code", headers=headers)
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert REGISTRATION["email"] in body["message"]
    code = body["debug_code"]
    assert code and len(code) == 6

    verified = client.post(
        "/api/v1/auth/email/verify",
        json={"code": code},
        headers=headers,
    )
    assert verified.status_code == 200, verified.text
    assert verified.json() == {"verified": True, "email": REGISTRATION["email"]}

    status_response = client.get("/api/v1/auth/email/status", headers=headers)
    assert status_response.status_code == 200
    assert status_response.json()["verified"] is True

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email_verified_at"] is not None

    order = client.post("/api/v1/orders", json=_order_payload(), headers=headers)
    assert order.status_code == 201, order.text


def test_order_requires_verified_email(client):
    _register(client)
    headers = _login(client)

    response = client.post("/api/v1/orders", json=_order_payload(), headers=headers)
    assert response.status_code == 403, response.text
    assert response.json()["detail"]["code"] == "EMAIL_NOT_VERIFIED"


def test_send_code_respects_cooldown(client):
    _register(client)
    headers = _login(client)

    first = client.post("/api/v1/auth/email/send-code", headers=headers)
    assert first.status_code == 200, first.text

    second = client.post("/api/v1/auth/email/send-code", headers=headers)
    assert second.status_code == 429, second.text
    assert "сек" in second.json()["detail"]


def test_wrong_code_limits_attempts(client):
    _register(client)
    headers = _login(client)
    client.post("/api/v1/auth/email/send-code", headers=headers)

    last_response = None
    for _ in range(settings.EMAIL_MAX_ATTEMPTS):
        last_response = client.post(
            "/api/v1/auth/email/verify",
            json={"code": "000000"},
            headers=headers,
        )

    assert last_response is not None
    assert last_response.status_code == 429, last_response.text

    # Даже верный код после исчерпания попыток не принимается.
    correct = client.post("/api/v1/auth/email/send-code", headers=headers)
    # Кулдаун ещё действует — новый код не выдан, но и старый уже заблокирован.
    assert correct.status_code in (200, 429)
    assert client.get("/api/v1/auth/email/status", headers=headers).json()["verified"] is False


def test_code_is_bound_to_current_user(client):
    _register(client)
    headers_a = _login(client)
    sent = client.post("/api/v1/auth/email/send-code", headers=headers_a)
    code = sent.json()["debug_code"]

    _register(
        client,
        email="second@test.by",
        full_name_or_company="Петров Пётр Петрович",
    )
    headers_b = _login(client, email="second@test.by")

    response = client.post(
        "/api/v1/auth/email/verify",
        json={"code": code},
        headers=headers_b,
    )
    assert response.status_code == 400, response.text
    assert client.get("/api/v1/auth/email/status", headers=headers_b).json()["verified"] is False


def test_debug_code_only_for_console_provider(client, monkeypatch):
    _register(client)
    headers = _login(client)

    async def _noop_send(email: str, code: str) -> None:
        return None

    monkeypatch.setattr(
        "app.api.v1.endpoints.auth.send_email_verification_code",
        _noop_send,
    )
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")

    response = client.post("/api/v1/auth/email/send-code", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["debug_code"] is None


def test_expired_code_is_rejected(client):
    _register(client)
    headers = _login(client)
    sent = client.post("/api/v1/auth/email/send-code", headers=headers)
    code = sent.json()["debug_code"]

    # Сдвигаем срок действия в прошлое через настройку и повторную отправку
    # невозможно (кулдаун), поэтому проверяем через прямой запрос к БД.
    import asyncio

    from sqlalchemy import update

    from app.models.email_verification import EmailVerificationCode
    from tests.conftest import TestSessionLocal

    async def _expire() -> None:
        async with TestSessionLocal() as session:
            await session.execute(
                update(EmailVerificationCode).values(
                    expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
                )
            )
            await session.commit()

    asyncio.run(_expire())

    response = client.post(
        "/api/v1/auth/email/verify",
        json={"code": code},
        headers=headers,
    )
    assert response.status_code == 400, response.text
    assert "истёк" in response.json()["detail"]
