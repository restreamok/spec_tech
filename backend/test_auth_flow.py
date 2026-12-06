import sys
sys.stdout.reconfigure(encoding="utf-8")

import asyncio
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession
from tests.pg_test_env import make_test_engine
from app.db.base import Base
from app.api.deps import get_db
from app.main import app

# Создаем изолированное тестовое окружение PostgreSQL
test_engine, _ = make_test_engine("auth_flow")
TestSessionLocal = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

async def init_test_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

async def override_get_db():
    async with TestSessionLocal() as session:
        yield session

# Переопределяем внедрение зависимостей для тестов
app.dependency_overrides[get_db] = override_get_db

def run_tests():
    # Инициализация схемы
    asyncio.run(init_test_db())
    client = TestClient(app)

    print("=" * 70)
    print("КОМПЛЕКСНОЕ ТЕСТИРОВАНИЕ ПОДСИСТЕМЫ АУТЕНТИФИКАЦИИ И БЕЗОПАСНОСТИ")
    print("=" * 70)

    # 1. Проверка регистрации нового клиента
    print("\n[ТЕСТ 1] Регистрация нового пользователя (POST /api/v1/auth/register)...")
    reg_payload = {
        "email": "test_renter@spetsteh.by",
        "password": "Password123!",
        "full_name_or_company": "Ковалев Алексей Сергеевич",
        "phone": "+375298889900",
        "customer_type": "individual"
    }
    resp = client.post("/api/v1/auth/register", json=reg_payload)
    assert resp.status_code == 201, f"Expected 201, got {resp.status_code}: {resp.text}"
    user_data = resp.json()
    assert user_data["email"] == reg_payload["email"]
    assert user_data["role"].upper() == "CUSTOMER"
    assert "hashed_password" not in user_data, "Пароль не должен утекать в публичные схемы!"
    print(f"  ✓ Успешно создан пользователь id={user_data['id']}, role={user_data['role']}")

    # 2. Повторная регистрация с тем же email (ожидаем 400)
    print("\n[ТЕСТ 2] Проверка уникальности email (дубликат регистрации)...")
    resp_dup = client.post("/api/v1/auth/register", json=reg_payload)
    assert resp_dup.status_code == 400, f"Expected 400, got {resp_dup.status_code}"
    print(f"  ✓ Корректно отклонено (400 Bad Request): {resp_dup.json()['detail']}")

    # 3. Вход в систему с валидными данными (JSON body)
    print("\n[ТЕСТ 3] Авторизация пользователя (POST /api/v1/auth/login)...")
    login_payload = {
        "email": "test_renter@spetsteh.by",
        "password": "Password123!"
    }
    resp_login = client.post("/api/v1/auth/login", json=login_payload)
    assert resp_login.status_code == 200, f"Expected 200, got {resp_login.status_code}: {resp_login.text}"
    tokens = resp_login.json()
    assert "access_token" in tokens
    assert "refresh_token" in tokens
    assert tokens["token_type"] == "bearer"
    access_token = tokens["access_token"]
    refresh_token = tokens["refresh_token"]
    print(f"  ✓ Токены успешно получены (Access: {access_token[:25]}..., expires_in={tokens['expires_in']}c)")

    # 4. Попытка входа с неверным паролем (ожидаем 401)
    print("\n[ТЕСТ 4] Авторизация с неверным паролем (защита от взлома)...")
    resp_bad_login = client.post("/api/v1/auth/login", json={
        "email": "test_renter@spetsteh.by",
        "password": "WrongPassword999"
    })
    assert resp_bad_login.status_code == 401, f"Expected 401, got {resp_bad_login.status_code}"
    print(f"  ✓ Корректный отказ (401 Unauthorized): {resp_bad_login.json()['detail']}")

    # 5. Вход через форму OAuth2 для Swagger (POST /api/v1/auth/login/access-token)
    print("\n[ТЕСТ 5] Авторизация через OAuth2 Form для Swagger UI...")
    resp_swagger = client.post("/api/v1/auth/login/access-token", data={
        "username": "test_renter@spetsteh.by",
        "password": "Password123!"
    })
    assert resp_swagger.status_code == 200
    assert "access_token" in resp_swagger.json()
    print("  ✓ Кнопка Authorize в Swagger UI полностью совместима!")

    # 6. Доступ к защищенному профилю без токена (ожидаем 401)
    print("\n[ТЕСТ 6] Попытка доступа к GET /api/v1/auth/me без Bearer токена...")
    resp_me_unauth = client.get("/api/v1/auth/me")
    assert resp_me_unauth.status_code == 401
    print("  ✓ Защита сработала: неавторизованный запрос заблокирован (401).")

    # 7. Доступ к профилю с Bearer токеном
    print("\n[ТЕСТ 7] Доступ к профилю с валидным Bearer токеном...")
    headers = {"Authorization": f"Bearer {access_token}"}
    resp_me = client.get("/api/v1/auth/me", headers=headers)
    assert resp_me.status_code == 200, f"Expected 200, got {resp_me.status_code}: {resp_me.text}"
    profile = resp_me.json()
    assert profile["email"] == "test_renter@spetsteh.by"
    assert profile["full_name_or_company"] == "Ковалев Алексей Сергеевич"
    print(f"  ✓ Профиль получен: {profile['full_name_or_company']} ({profile['email']})")

    # 8. Обновление токенов через Refresh Token (POST /api/v1/auth/refresh)
    print("\n[ТЕСТ 8] Продление сессии через Refresh Token...")
    resp_refresh = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert resp_refresh.status_code == 200
    new_tokens = resp_refresh.json()
    assert "access_token" in new_tokens
    print(f"  ✓ Сессия успешно продлена, выдан новый Access Token: {new_tokens['access_token'][:25]}...")

    # 9. Частичное обновление данных пользователя (PATCH /api/v1/auth/me)
    print("\n[ТЕСТ 9] Обновление номера телефона через PATCH /api/v1/auth/me...")
    resp_update = client.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"phone": "+375299990011"}
    )
    assert resp_update.status_code == 200
    assert resp_update.json()["phone"] == "+375299990011"
    print(f"  ✓ Телефон успешно обновлен: {resp_update.json()['phone']}")

    print("\n" + "=" * 70)
    print("ВСЕ 9 ТЕСТОВ УСПЕШНО ПРОЙДЕНЫ! ПОДСИСТЕМА АУТЕНТИФИКАЦИИ ПОЛНОСТЬЮ РАБОТОСПОСОБНА.")
    print("=" * 70)

if __name__ == "__main__":
    run_tests()
