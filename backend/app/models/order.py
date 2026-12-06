import enum
from datetime import date, datetime, time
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
    Time,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base
from app.models.equipment import DeliveryType
from app.models.user import CustomerType

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.equipment import Equipment
    from app.models.invoice import Invoice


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


class RentalMode(str, enum.Enum):
    """Режим аренды техники."""
    SHIFT = "SHIFT"      # Стандартная смена 8 часов (может быть несколько дней)
    HOURLY = "HOURLY"    # Почасовая аренда в пределах одного дня

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            val_upper = value.upper()
            for member in cls:
                if member.name == val_upper or member.value.upper() == val_upper:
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
    total_hourly_cost: Mapped[float] = mapped_column(
        Numeric(12, 2),
        default=0.0,
        nullable=False,
        comment="Суммарная стоимость почасовой аренды, BYN"
    )
    customer_type_snapshot: Mapped[Optional[CustomerType]] = mapped_column(
        Enum(CustomerType, name="customer_type", native_enum=True),
        nullable=True,
        comment="Тип заказчика на момент оформления (физлицо или юрлицо)"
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

    # Юридические реквизиты договора (для формирования документов)
    contract_number: Mapped[Optional[str]] = mapped_column(
        String(60),
        nullable=True,
        comment="Номер официального договора аренды"
    )
    contract_date: Mapped[Optional[date]] = mapped_column(
        Date,
        nullable=True,
        comment="Дата заключения договора"
    )

    # Реквизиты Заказчика (юридического лица или ИП)
    client_legal_name: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="Полное наименование заказчика (ООО, ОАО, ИП)"
    )
    client_legal_address: Mapped[Optional[str]] = mapped_column(
        String(300),
        nullable=True,
        comment="Юридический адрес заказчика"
    )
    client_unp: Mapped[Optional[str]] = mapped_column(
        String(9),
        nullable=True,
        comment="УНП заказчика (9 цифр)"
    )
    client_signatory_name: Mapped[Optional[str]] = mapped_column(
        String(150),
        nullable=True,
        comment="ФИО руководителя или подписанта со стороны заказчика"
    )
    client_signatory_basis: Mapped[Optional[str]] = mapped_column(
        String(100),
        default="Устава",
        nullable=True,
        comment="Основание полномочий (Устав, доверенность)"
    )
    client_bank_name: Mapped[Optional[str]] = mapped_column(
        String(150),
        nullable=True,
        comment="Наименование банка заказчика"
    )
    client_bank_bik: Mapped[Optional[str]] = mapped_column(
        String(12),
        nullable=True,
        comment="БИК банка заказчика"
    )
    client_iban: Mapped[Optional[str]] = mapped_column(
        String(34),
        nullable=True,
        comment="Расчетный счет IBAN заказчика"
    )

    # Представитель Заказчика на строительной площадке (прораб)
    site_foreman_name: Mapped[Optional[str]] = mapped_column(
        String(150),
        nullable=True,
        comment="ФИО уполномоченного лица на стройплощадке (прораб)"
    )
    site_foreman_phone: Mapped[Optional[str]] = mapped_column(
        String(30),
        nullable=True,
        comment="Телефон прораба на объекте"
    )
    site_foreman_basis: Mapped[Optional[str]] = mapped_column(
        String(150),
        nullable=True,
        comment="Документ полномочий на приёмку (Доверенность №... или Спецификация)"
    )

    # Ссылки на сгенерированные файлы PDF
    contract_pdf_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Ссылка на PDF договора аренды"
    )
    handover_act_pdf_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Ссылка на общий PDF акта приёма-передачи техники"
    )
    invoice_pdf_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Ссылка на PDF счёта на оплату"
    )
    return_act_pdf_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Ссылка на PDF акта возврата"
    )
    service_act_pdf_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Ссылка на бухгалтерский акт оказанных услуг"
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
    invoices: Mapped[List["Invoice"]] = relationship(
        "Invoice",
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
    quantity: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default="1",
        nullable=False,
        comment="Сколько единиц этой модели требуется в заказе"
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
        comment="Количество оплачиваемых смен (0 для почасовой аренды)"
    )
    rental_mode: Mapped[RentalMode] = mapped_column(
        Enum(RentalMode, name="rental_mode", native_enum=True),
        default=RentalMode.SHIFT,
        nullable=False,
        comment="Режим аренды позиции: смена или почасовая"
    )
    start_time: Mapped[Optional[time]] = mapped_column(
        Time,
        nullable=True,
        comment="Время начала работы на объекте (для почасовой аренды)"
    )
    hours_count: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        comment="Количество оплачиваемых часов работы (для почасовой аренды)"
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
    price_per_hour_snapshot: Mapped[Optional[float]] = mapped_column(
        Numeric(10, 2),
        nullable=True,
        comment="Зафиксированная цена часа работы (для почасовой аренды), BYN"
    )
    hours_cost: Mapped[float] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=0.0,
        comment="Стоимость почасовой работы по позиции, BYN"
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

    # Метрологические показатели и состояние при физической приёмке на объекте
    start_hour_meter: Mapped[Optional[float]] = mapped_column(
        Numeric(10, 1),
        nullable=True,
        comment="Показания счетчика моточасов при передаче техники Заказчику"
    )
    end_hour_meter: Mapped[Optional[float]] = mapped_column(
        Numeric(10, 1),
        nullable=True,
        comment="Показания счетчика моточасов при возврате техники из аренды"
    )
    start_fuel_liters: Mapped[Optional[float]] = mapped_column(
        Numeric(8, 1),
        nullable=True,
        comment="Уровень дизельного топлива в баке при передаче (литры)"
    )
    end_fuel_liters: Mapped[Optional[float]] = mapped_column(
        Numeric(8, 1),
        nullable=True,
        comment="Уровень дизельного топлива в баке при возврате (литры)"
    )
    defects_notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Особые отметки по состоянию и дефектам при приёмке"
    )
    handover_act_pdf_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Ссылка на индивидуальный акт приёма-передачи на данную машину"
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

