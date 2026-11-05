from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class PhoneVerificationCode(Base):
    """Одноразовый код подтверждения номера телефона.

    Код хранится только в виде хеша. Строка живёт до истечения срока или
    успешного подтверждения, после чего помечается consumed_at.
    """
    __tablename__ = "phone_verification_codes"
    __table_args__ = (
        Index("ix_phone_verification_phone_created", "phone", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    phone: Mapped[str] = mapped_column(
        String(25),
        nullable=False,
        index=True,
        comment="Нормализованный номер телефона в формате +375XXXXXXXXX"
    )
    code_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Хеш одноразового кода подтверждения"
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="Срок действия кода"
    )
    attempts: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Количество неудачных попыток ввода кода"
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        default=5,
        nullable=False,
        comment="Допустимое количество попыток ввода"
    )
    ip_address: Mapped[Optional[str]] = mapped_column(
        String(45),
        nullable=True,
        comment="IP-адрес запроса кода (IPv4 или IPv6)"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Дата и время отправки кода"
    )
    consumed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Дата и время успешного использования кода"
    )

    def __repr__(self) -> str:
        return f"<PhoneVerificationCode id={self.id} phone='{self.phone}'>"
