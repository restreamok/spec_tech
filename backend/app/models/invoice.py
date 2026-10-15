import enum
from datetime import datetime
from typing import TYPE_CHECKING, Optional
from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.order import Order


class InvoiceStatus(str, enum.Enum):
    """Статусы счёта на оплату аренды техники."""
    ISSUED = "ISSUED"        # Счёт выставлен клиенту, ожидает оплаты
    PAID = "PAID"            # Счёт оплачен (денежные средства поступили на р/с)
    CANCELLED = "CANCELLED"  # Счёт аннулирован

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            val_upper = value.upper()
            for member in cls:
                if member.name == val_upper or member.value == val_upper:
                    return member
        return None


class Invoice(Base):
    """Модель счёта на оплату (Invoice)."""
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    invoice_number: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        index=True,
        nullable=False,
        comment="Номер счёта (например, INV-20261015-001)"
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Идентификатор связанного заказа"
    )

    # Финансовые показатели счета
    amount: Mapped[float] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        comment="Итоговая сумма счёта к оплате с НДС 20%, BYN"
    )
    vat_amount: Mapped[float] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        comment="Сумма НДС (20%), BYN"
    )
    amount_without_vat: Mapped[float] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        comment="Сумма без НДС, BYN"
    )

    status: Mapped[InvoiceStatus] = mapped_column(
        Enum(InvoiceStatus, name="invoice_status", native_enum=True),
        default=InvoiceStatus.ISSUED,
        nullable=False,
        index=True,
        comment="Статус оплаты счёта"
    )

    # Данные о платеже
    payment_method: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Способ оплаты (безналичный расчёт через банк, ЕРИП, банковская карта)"
    )
    payment_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Дата и время фактической фиксации платежа"
    )
    pdf_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Ссылка на сгенерированный печатный PDF-документ счёта"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Дата и время выставления счёта"
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        onupdate=func.now(),
        nullable=True,
        comment="Дата и время обновления"
    )

    # Связи
    order: Mapped["Order"] = relationship(
        "Order",
        back_populates="invoices"
    )

    def __repr__(self) -> str:
        return f"<Invoice id={self.id} number='{self.invoice_number}' amount={self.amount} status='{self.status.value}'>"
