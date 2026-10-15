import enum
from datetime import date, datetime
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.models.equipment import DeliveryType

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.equipment import Equipment


class OrderStatus(str, enum.Enum):
    """Статусы жизненного цикла заявки на аренду спецтехники."""
    PENDING = "PENDING"              # Заявка создана клиентом, ожидает проверки
    UNDER_REVIEW = "UNDER_REVIEW"    # На проверке менеджером (проверка документов, согласование)
    APPROVED = "APPROVED"            # Одобрена менеджером (техника забронирована)
    IN_PROGRESS = "IN_PROGRESS"      # Техника доставлена на объект, аренда активна
    COMPLETED = "COMPLETED"          # Смена закрыта, техника возвращена
    REJECTED = "REJECTED"            # Заявка отклонена менеджером
    CANCELLED = "CANCELLED"          # Заявка отменена клиентом

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            val_upper = value.upper()
            for member in cls:
                if member.name == val_upper or member.value == val_upper:
                    return member
        return None


class DocumentStatus(str, enum.Enum):
    """Статус проверки документов/допуска при аренде без штатного оператора."""
    NOT_REQUIRED = "NOT_REQUIRED"      # Документ не требуется (аренда с оператором компании)
    PENDING_REVIEW = "PENDING_REVIEW"  # Ожидает загрузки клиентом или проверки менеджером
    VERIFIED = "VERIFIED"              # Документ проверен и подтвержден менеджером
    REJECTED = "REJECTED"              # Документ отклонен менеджером (недействителен/нет категории)

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            val_upper = value.upper()
            for member in cls:
                if member.name == val_upper or member.value == val_upper:
                    return member
        return None


class Order(Base):
    """Модель заявки (заказа) на аренду спецтехники."""
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_number: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        index=True,
        nullable=False,
        comment="Уникальный номер заказа (например, ORD-20261015-0001)"
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Идентификатор клиента-заказчика"
    )
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, name="order_status", native_enum=True),
        default=OrderStatus.PENDING,
        nullable=False,
        index=True,
        comment="Текущий статус заявки"
    )

    # Параметры строительного объекта и логистики
    site_address: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Адрес строительного объекта (город, улица, номер объекта)"
    )
    contact_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        comment="ФИО контактного лица/прораба на объекте"
    )
    contact_phone: Mapped[str] = mapped_column(
        String(25),
        nullable=False,
        comment="Телефон контактного лица на объекте (+375...)"
    )
    delivery_datetime: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        comment="Дата и время требуемой подачи техники на объект"
    )
    customer_notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Пожелания и примечания заказчика к заказу"
    )
    manager_notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Служебные пометки менеджера / причина отказа при отклонении"
    )

    # Финансовые показатели заказа
    total_shifts_cost: Mapped[float] = mapped_column(
        Numeric(12, 2),
        default=0.0,
        nullable=False,
        comment="Суммарная стоимость аренды по сменам, BYN"
    )
    total_delivery_cost: Mapped[float] = mapped_column(
        Numeric(12, 2),
        default=0.0,
        nullable=False,
        comment="Суммарная стоимость доставки на объект, BYN"
    )
    total_cost: Mapped[float] = mapped_column(
        Numeric(12, 2),
        default=0.0,
        nullable=False,
        comment="Полная итоговая стоимость заказа, BYN"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="Дата и время создания заявки"
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        onupdate=func.now(),
        nullable=True,
        comment="Дата и время последнего обновления"
    )

    # Связи
    user: Mapped["User"] = relationship(
        "User",
        lazy="joined"
    )
    items: Mapped[List["OrderItem"]] = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Order id={self.id} number='{self.order_number}' status='{self.status.value}'>"


class OrderItem(Base):
    """Позиция техники в заявке на аренду (состав заказа / корзина)."""
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Идентификатор связанного заказа"
    )
    equipment_id: Mapped[int] = mapped_column(
        ForeignKey("equipment.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Идентификатор арендуемой единицы техники"
    )

    # Период аренды
    start_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Дата начала аренды"
    )
    end_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Дата окончания аренды (включительно)"
    )
    shifts_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        comment="Количество оплачиваемых смен (дней)"
    )

    # Условия оператора и подтверждающие документы
    without_operator: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Аренда без нашего оператора (требуется удостоверение)"
    )
    operator_document_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Ссылка на скан/фото подтверждающего документа/удостоверения"
    )
    operator_document_status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus, name="document_status", native_enum=True),
        default=DocumentStatus.NOT_REQUIRED,
        nullable=False,
        comment="Статус проверки квалификационного документа менеджером"
    )

    # Зафиксированные тарифы на момент оформления заказа
    price_per_shift_snapshot: Mapped[float] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Зафиксированная цена смены (8ч), BYN"
    )
    delivery_price_snapshot: Mapped[float] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=0.0,
        comment="Зафиксированная стоимость доставки, BYN"
    )
    delivery_type_snapshot: Mapped[DeliveryType] = mapped_column(
        Enum(DeliveryType, name="delivery_type", native_enum=True),
        nullable=False,
        comment="Зафиксированный тип доставки"
    )
    total_item_price: Mapped[float] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Итоговая сумма по позиции (смены + доставка), BYN"
    )

    # Связи
    order: Mapped["Order"] = relationship(
        "Order",
        back_populates="items"
    )
    equipment: Mapped["Equipment"] = relationship(
        "Equipment",
        lazy="joined"
    )

    def __repr__(self) -> str:
        return f"<OrderItem id={self.id} order_id={self.order_id} equipment_id={self.equipment_id}>"
