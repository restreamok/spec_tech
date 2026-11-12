import enum
from datetime import datetime
from typing import Optional
from sqlalchemy import String, Boolean, DateTime, func, Enum
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class UserRole(str, enum.Enum):
    """Роли пользователей в системе (RBAC)."""
    CUSTOMER = "CUSTOMER"    # Заказчик (арендатор техники)
    MANAGER = "MANAGER"      # Диспетчер / менеджер бронирований
    ADMIN = "ADMIN"          # Администратор системы

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            val_upper = value.upper()
            if val_upper in ("CLIENT", "CUSTOMER"):
                return cls.CUSTOMER
            for member in cls:
                if member.name == val_upper or member.value.upper() == val_upper:
                    return member
        return None


UserRole.CLIENT = UserRole.CUSTOMER


class CustomerType(str, enum.Enum):
    """Тип заказчика."""
    INDIVIDUAL = "INDIVIDUAL"        # Физическое лицо
    LEGAL_ENTITY = "LEGAL_ENTITY"    # Юридическое лицо

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            val_upper = value.upper()
            for member in cls:
                if member.name == val_upper or member.value.upper() == val_upper:
                    return member
        return None


class User(Base):
    """Модель пользователя (таблица users)."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
        comment="Электронная почта (логин)"
    )
    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Хеш пароля (bcrypt)"
    )
    phone: Mapped[Optional[str]] = mapped_column(
        String(25),
        nullable=True,
        comment="Номер телефона (+375XXXXXXXXX)"
    )
    phone_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Дата и время подтверждения номера телефона кодом из SMS"
    )
    email_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Дата и время подтверждения email кодом из письма"
    )
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=True),
        default=UserRole.CUSTOMER,
        nullable=False,
        comment="Роль пользователя в системе"
    )
    customer_type: Mapped[Optional[CustomerType]] = mapped_column(
        Enum(CustomerType, name="customer_type", native_enum=True),
        default=CustomerType.INDIVIDUAL,
        nullable=True,
        comment="Тип клиента: физлицо или юрлицо"
    )
    full_name_or_company: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="ФИО гражданина или контактного лица"
    )
    company_name: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="Наименование организации (для юридических лиц)"
    )
    unp: Mapped[Optional[str]] = mapped_column(
        String(9),
        nullable=True,
        comment="УНП (9 цифр, для юридических лиц)"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Флаг активности учетной записи"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Дата и время регистрации"
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        onupdate=func.now(),
        nullable=True,
        comment="Дата и время последнего обновления"
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} email='{self.email}' role='{self.role.value}'>"
