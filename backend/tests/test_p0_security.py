"""P0: регрессионные тесты безопасности (SECRET_KEY, JWT в query, rate limiting)."""
from pathlib import Path

from app.core.config import Settings, settings
from app.core.rate_limit import reset_all_limiters

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "app" / "web" / "templates"


def test_secret_key_is_required_and_min_length():
    """P0-1: SECRET_KEY обязателен и не короче 32 символов."""
    field = Settings.model_fields["SECRET_KEY"]
    assert field.is_required(), "SECRET_KEY должен быть обязательным полем"
    metadata = field.metadata
    min_lengths = [getattr(item, "min_length", None) for item in metadata]
    assert 32 in min_lengths, "Для SECRET_KEY должна быть задана min_length=32"


def test_hardcoded_secret_key_is_gone():
    """P0-1: старый захардкоженный ключ отсутствует в исходниках."""
    backend_dir = Path(__file__).resolve().parents[1]
    old_key = "spetsteh-secret-jwt-key-" + "2026-po2409-minsk-college"
    for path in backend_dir.rglob("*.py"):
        if ".venv" in path.parts:
            continue
        assert old_key not in path.read_text(encoding="utf-8", errors="ignore"), path


def test_templates_do_not_pass_token_in_query():
    """P0-2: ни один шаблон не передаёт JWT в query-строке."""
    offenders = []
    for path in TEMPLATES_DIR.glob("*.html"):
        text = path.read_text(encoding="utf-8")
        if "?token=" in text:
            offenders.append(path.name)
    assert not offenders, f"JWT всё ещё передаётся в query: {offenders}"


def test_download_ignores_token_query(client, auth):
    """P0-2: ?token= больше не даёт доступ к PDF — нужен заголовок Authorization."""
    token = auth["client1"]["Authorization"].split(" ", 1)[1]
    response = client.get(f"/api/v1/orders/1/download/contract?token={token}")
    assert response.status_code == 401, response.text


def test_login_rate_limit_returns_429(client, monkeypatch):
    """P0-4: шестая попытка входа за минуту возвращает 429."""
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    reset_all_limiters()

    for attempt in range(5):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "client1@test.by", "password": "WrongPassword!"},
        )
        assert response.status_code == 401, f"attempt={attempt} -> {response.status_code}"

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "client1@test.by", "password": "WrongPassword!"},
    )
    assert blocked.status_code == 429, blocked.text
    assert "Retry-After" in blocked.headers


def test_register_rate_limit_returns_429(client, monkeypatch):
    """P0-4: регистрация ограничена 10 запросами в минуту."""
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    reset_all_limiters()

    for i in range(10):
        response = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"spam{i}@test.by",
                "password": "Password123!",
                "full_name_or_company": "Спам Тестовый",
                "phone": "+375291112233",
                "customer_type": "individual",
            },
        )
        assert response.status_code == 201, response.text

    blocked = client.post(
        "/api/v1/auth/register",
        json={
            "email": "spam_extra@test.by",
            "password": "Password123!",
            "full_name_or_company": "Спам Тестовый",
            "phone": "+375291112233",
            "customer_type": "individual",
        },
    )
    assert blocked.status_code == 429, blocked.text


def test_security_headers_present(client):
    """P1-11: базовые защитные заголовки присутствуют."""
    response = client.get("/api/health")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Referrer-Policy")
    assert response.headers.get("X-Request-ID")
