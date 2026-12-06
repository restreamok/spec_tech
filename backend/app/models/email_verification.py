from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class EmailVerificationCode(Base):
    """Одноразовый код подтверждения электронной почты.

    Код хранится только в виде хеша. Строка живёт до истечения срока или
    успешного подтверждения, после чего помечается consumed_at.
    Отправка идёт строго на email текущего пользователя, поэтому код
    привязан к user_id, а не к произвольному адресу из запроса.
    """
    __tablename__ = "email_verification_codes"
    __table_args__ = (
        Index("ix_email_verification_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="ID пользователя, чей email подтверждается"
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
        return f"<EmailVerificationCode id={self.id} user_id={self.user_id}>"
