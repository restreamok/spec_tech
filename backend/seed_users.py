import asyncio
import sys
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding="utf-8")

from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.models.user import User, UserRole, CustomerType
from app.core.security import get_password_hash


INITIAL_USERS = [
    {
        "email": "admin@spetsteh.by",
        "password": "Admin123!",
        "full_name_or_company": "Главный Администратор Системы",
        "phone": "+375291112233",
        "role": UserRole.ADMIN,
        "customer_type": CustomerType.INDIVIDUAL,
        "is_active": True
    },
    {
        "email": "manager@spetsteh.by",
        "password": "ManagerSecret2026!",
        "full_name_or_company": "Диспетчер Арендного Парка",
        "phone": "+375292223344",
        "role": UserRole.MANAGER,
        "customer_type": CustomerType.INDIVIDUAL,
        "is_active": True
    },
    {
        "email": "client1@stroika.by",
        "password": "ClientPass123!",
        "full_name_or_company": "ОАО «МинскПромСтрой»",
        "company_name": "ОАО «МинскПромСтрой»",
        "unp": "100123456",
        "phone": "+375293334455",
        "role": UserRole.CUSTOMER,
        "customer_type": CustomerType.LEGAL_ENTITY,
        "is_active": True
    },
    {
        "email": "client2@belmonolit.by",
        "password": "ClientPass123!",
        "full_name_or_company": "ОДО «БелМонолит»",
        "company_name": "ОДО «БелМонолит»",
        "unp": "190987654",
        "phone": "+375294445566",
        "role": UserRole.CUSTOMER,
        "customer_type": CustomerType.LEGAL_ENTITY,
        "is_active": True
    },
    {
        "email": "company@spetsteh.by",
        "password": "Company123!",
        "full_name_or_company": "ООО «СтройБелМонолит»",
        "company_name": "ООО «СтройБелМонолит»",
        "unp": "193645821",
        "phone": "+375173004050",
        "role": UserRole.CUSTOMER,
        "customer_type": CustomerType.LEGAL_ENTITY,
        "is_active": True
    },
    {
        "email": "client@spetsteh.by",
        "password": "Client123!",
        "full_name_or_company": "Иванов Иван Иванович",
        "phone": "+375293334455",
        "role": UserRole.CUSTOMER,
        "customer_type": CustomerType.INDIVIDUAL,
        "is_active": True
    }
]


async def seed_users():
    """Начальный посев пользователей в базу данных."""
    print("=" * 60)
    print("Инициализация начальных пользователей системы «СпецТехАренда»")
    print("=" * 60)

    async with AsyncSessionLocal() as session:
        created_count = 0
        for u_data in INITIAL_USERS:
            # Проверяем, существует ли уже такой email
            query = select(User).where(User.email == u_data["email"])
            res = await session.execute(query)
            existing = res.scalar_one_or_none()

            if existing:
                print(f"[SKIP] Пользователь {u_data['email']} ({existing.role.value}) уже существует в базе.")
            else:
                user = User(
                    email=u_data["email"],
                    hashed_password=get_password_hash(u_data["password"]),
                    full_name_or_company=u_data["full_name_or_company"],
                    phone=u_data.get("phone"),
                    phone_verified_at=datetime.now(timezone.utc),
                    email_verified_at=datetime.now(timezone.utc),
                    role=u_data["role"],
                    customer_type=u_data.get("customer_type"),
                    company_name=u_data.get("company_name"),
                    unp=u_data.get("unp"),
                    is_active=u_data.get("is_active", True)
                )
                session.add(user)
                created_count += 1
                print(f"[OK] Создан пользователь: {u_data['email']} | Роль: {u_data['role'].value} | Пароль: {u_data['password']}")

        if created_count > 0:
            await session.commit()
            print(f"\nУспешно добавлено {created_count} новых учетных записей в БД.")
        else:
            print("\nВсе тестовые учетные записи уже присутствуют в базе данных.")


if __name__ == "__main__":
    try:
        asyncio.run(seed_users())
    except Exception as e:
        print(f"Ошибка при подключении к БД: {e}")
