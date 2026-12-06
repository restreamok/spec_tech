from datetime import date, datetime, time, timezone
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.core.timezones import as_minsk, to_utc
from app.models.equipment import DeliveryType
from app.models.order import DocumentStatus, OrderStatus, RentalMode
from app.schemas.equipment import EquipmentResponse
from app.schemas.user import UserResponse
from app.services.pricing import (
    HOURLY_MAX_HOURS,
    HOURLY_MIN_HOURS,
    validate_hourly_terms,
)


class OrderItemCreate(BaseModel):
    """Схема добавления позиции спецтехники в заказ."""
    equipment_id: int = Field(..., ge=1, description="Идентификатор единицы спецтехники")
    quantity: int = Field(
        default=1,
        ge=1,
        le=99,
        description="Количество единиц этой модели в заказе"
    )
    rental_mode: RentalMode = Field(
        default=RentalMode.SHIFT,
        description="Режим аренды: SHIFT (смена 8 часов) или HOURLY (почасовая)"
    )
    start_date: date = Field(..., description="Дата начала аренды (ГГГГ-ММ-ДД)")
    end_date: Optional[date] = Field(
        None,
        description="Дата окончания аренды включительно (ГГГГ-ММ-ДД). Для HOURLY — та же дата"
    )
    start_time: Optional[time] = Field(
        None,
        description="Время начала работ на объекте (только для HOURLY, 08:00–20:00)"
    )
    hours_count: Optional[int] = Field(
        None,
        ge=HOURLY_MIN_HOURS,
        le=HOURLY_MAX_HOURS,
        description=f"Количество часов аренды (только для HOURLY, {HOURLY_MIN_HOURS}–{HOURLY_MAX_HOURS})"
    )
    without_operator: bool = Field(default=False, description="Аренда без нашего оператора (требуется допуск)")

    @model_validator(mode="after")
    def validate_rental_terms(self):
        if self.start_date < date.today():
            raise ValueError("Дата начала аренды не может быть в прошлом")

        if self.rental_mode == RentalMode.HOURLY:
            if self.end_date is None:
                self.end_date = self.start_date
            validate_hourly_terms(
                self.start_date,
                self.end_date,
                self.start_time,
                self.hours_count,
            )
        else:
            if self.end_date is None:
                raise ValueError("Для сменной аренды укажите дату окончания (end_date)")
            if self.end_date < self.start_date:
                raise ValueError(
                    "Дата окончания аренды (end_date) не может быть раньше даты начала (start_date)"
                )
            if self.start_time is not None or self.hours_count is not None:
                raise ValueError(
                    "Время и количество часов указываются только для почасовой аренды (rental_mode=HOURLY)"
                )
        return self


class OrderCreate(BaseModel):
    """Схема создания новой заявки на аренду спецтехники."""
    site_address: str = Field(..., min_length=5, max_length=255, description="Точный адрес строительного объекта")
    contact_name: str = Field(..., min_length=2, max_length=150, description="ФИО контактного лица на объекте")
    contact_phone: str = Field(..., min_length=7, max_length=25, description="Телефон ответственного лица (+375...)")
    delivery_datetime: datetime = Field(..., description="Дата и время обязательной подачи техники на объект")
    customer_notes: Optional[str] = Field(None, max_length=1000, description="Примечания и пожелания заказчика")
    items: List[OrderItemCreate] = Field(..., min_length=1, description="Список арендуемой техники (позиции заказа)")

    @model_validator(mode="after")
    def validate_delivery_datetime(self):
        """P1-9 + P0-8: дата подачи не в прошлом и согласована с арендой.

        Naive-значения (без смещения) трактуются как местное время Минска
        (UTC+3) и нормализуются в UTC перед сохранением. Это исключает
        сдвиг правила отмены «≥ 24 часов» из-за таймзоны.
        """
        delivery_local = as_minsk(self.delivery_datetime)
        delivery_utc = to_utc(self.delivery_datetime)

        if delivery_utc < datetime.now(timezone.utc):
            raise ValueError("Дата и время подачи техники не могут быть в прошлом")

        earliest_start = min(item.start_date for item in self.items)
        delivery_date = delivery_local.date()
        if delivery_date > earliest_start:
            raise ValueError(
                "Дата подачи техники не может быть позже даты начала аренды"
            )
        if (earliest_start - delivery_date).days > 14:
            raise ValueError(
                "Дата подачи техники не может быть более чем за 14 дней до начала аренды"
            )

        # Единое представление в БД/API — UTC.
        self.delivery_datetime = delivery_utc
        return self


from app.schemas.invoice import InvoiceResponse


class OrderItemResponse(BaseModel):
    """Схема представления позиции техники в заказе."""
    id: int
    order_id: int
    equipment_id: int
    quantity: int = 1
    start_date: date
    end_date: date
    shifts_count: int
    rental_mode: RentalMode = RentalMode.SHIFT
    start_time: Optional[time] = None
    hours_count: Optional[int] = None
    without_operator: bool
    operator_document_url: Optional[str] = None
    operator_document_status: DocumentStatus
    price_per_shift_snapshot: float
    price_per_hour_snapshot: Optional[float] = None
    hours_cost: float = 0.0
    delivery_price_snapshot: float
    delivery_type_snapshot: DeliveryType
    total_item_price: float
    start_hour_meter: Optional[float] = None
    end_hour_meter: Optional[float] = None
    start_fuel_liters: Optional[float] = None
    end_fuel_liters: Optional[float] = None
    defects_notes: Optional[str] = None
    handover_act_pdf_url: Optional[str] = None
    equipment: Optional[EquipmentResponse] = None

    model_config = ConfigDict(from_attributes=True)


class OrderResponse(BaseModel):
    """Схема детального представления заявки на аренду."""
    id: int
    order_number: str
    user_id: int
    status: OrderStatus
    site_address: str
    contact_name: str
    contact_phone: str
    delivery_datetime: datetime
    customer_notes: Optional[str] = None
    manager_notes: Optional[str] = None
    total_shifts_cost: float
    total_hourly_cost: float = 0.0
    total_delivery_cost: float
    total_cost: float
    customer_type_snapshot: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    # Юридические реквизиты и договоры
    contract_number: Optional[str] = None
    contract_date: Optional[date] = None
    client_legal_name: Optional[str] = None
    client_legal_address: Optional[str] = None
    client_unp: Optional[str] = None
    client_signatory_name: Optional[str] = None
    client_signatory_basis: Optional[str] = None
    client_bank_name: Optional[str] = None
    client_bank_bik: Optional[str] = None
    client_iban: Optional[str] = None

    # Представитель на объекте
    site_foreman_name: Optional[str] = None
    site_foreman_phone: Optional[str] = None
    site_foreman_basis: Optional[str] = None

    # Ссылки на сгенерированные файлы PDF
    contract_pdf_url: Optional[str] = None
    handover_act_pdf_url: Optional[str] = None
    invoice_pdf_url: Optional[str] = None
    return_act_pdf_url: Optional[str] = None
    service_act_pdf_url: Optional[str] = None

    items: List[OrderItemResponse] = []
    invoices: List[InvoiceResponse] = []
    user: Optional[UserResponse] = None

    @field_validator("delivery_datetime", mode="before")
    @classmethod
    def normalize_delivery_datetime_response(cls, value):
        """H-2: API всегда отдаёт время подачи с явной таймзоной UTC.

        SQLite хранит DateTime без таймзоны и возвращает naive-значение;
        оно уже нормализовано в UTC при создании заказа.
        """
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    model_config = ConfigDict(from_attributes=True)


class OrderDocumentDataUpdate(BaseModel):
    """Схема для окна менеджера: редактирование реквизитов и параметров перед генерацией документов."""
    contract_number: Optional[str] = Field(None, max_length=60, description="Номер договора аренды")
    contract_date: Optional[date] = Field(None, description="Дата заключения договора")
    client_legal_name: Optional[str] = Field(None, max_length=255, description="Полное наименование заказчика")
    client_legal_address: Optional[str] = Field(None, max_length=300, description="Юридический адрес заказчика")
    client_unp: Optional[str] = Field(None, min_length=9, max_length=9, description="УНП заказчика (9 цифр)")
    client_signatory_name: Optional[str] = Field(None, max_length=150, description="ФИО подписанта со стороны заказчика")
    client_signatory_basis: Optional[str] = Field(None, max_length=100, description="Основание полномочий (Устав, доверенность)")
    client_bank_name: Optional[str] = Field(None, max_length=150, description="Наименование банка заказчика")
    client_bank_bik: Optional[str] = Field(None, max_length=12, description="БИК банка заказчика")
    client_iban: Optional[str] = Field(None, max_length=34, description="Расчётный счёт IBAN заказчика")
    site_address: Optional[str] = Field(None, max_length=255, description="Уточненный адрес стройплощадки")
    site_foreman_name: Optional[str] = Field(None, max_length=150, description="ФИО уполномоченного лица на объекте (прораб)")
    site_foreman_phone: Optional[str] = Field(None, max_length=30, description="Телефон прораба на объекте")
    site_foreman_basis: Optional[str] = Field(None, max_length=150, description="Документ полномочий на приёмку (Доверенность №...)")
    customer_notes: Optional[str] = Field(None, description="Примечания заказчика")
    manager_notes: Optional[str] = Field(None, description="Служебные примечания менеджера")


class OrderItemInspectionUpdate(BaseModel):
    """Схема фиксации данных осмотра и приёмки спецтехники на объекте."""
    start_hour_meter: Optional[float] = Field(None, ge=0, description="Показания счетчика моточасов при передаче")
    end_hour_meter: Optional[float] = Field(None, ge=0, description="Показания счетчика моточасов при возврате")
    start_fuel_liters: Optional[float] = Field(None, ge=0, description="Уровень топлива при передаче (литры)")
    end_fuel_liters: Optional[float] = Field(None, ge=0, description="Уровень топлива при возврате (литры)")
    defects_notes: Optional[str] = Field(None, description="Замечания и дефекты при осмотре на площадке")


class OrderListResponse(BaseModel):
    """Схема списка заявок с постраничной пагинацией."""
    items: List[OrderResponse]
    total: int
    page: int
    page_size: int
    pages: int


class OrderStatusUpdate(BaseModel):
    """Схема обновления статуса заявки менеджером/администратором."""
    status: OrderStatus = Field(..., description="Новый статус заявки")
    manager_notes: Optional[str] = Field(None, description="Комментарий менеджера (обязателен при REJECTED)")


class ItemDocumentVerify(BaseModel):
    """Схема подтверждения или отклонения квалификационного документа менеджером."""
    operator_document_status: DocumentStatus = Field(..., description="Статус проверки документа (VERIFIED / REJECTED)")
    manager_notes: Optional[str] = Field(None, description="Причина отклонения документа при необходимости")

    @field_validator("operator_document_status")
    @classmethod
    def validate_verification_status(cls, value: DocumentStatus) -> DocumentStatus:
        """Сотрудник может только подтвердить или отклонить загруженный документ."""
        allowed = {DocumentStatus.VERIFIED, DocumentStatus.REJECTED}
        if value not in allowed:
            raise ValueError("Допустимые статусы проверки: VERIFIED или REJECTED")
        return value


class CostCalculationRequest(BaseModel):
    """Схема запроса предварительного расчета стоимости корзины."""
    items: List[OrderItemCreate] = Field(..., min_length=1, description="Список позиций для предварительного калькулятора")


class CostItemCalculation(BaseModel):
    """Расчет стоимости по отдельной единице техники."""
    equipment_id: int
    equipment_name: str
    quantity: int = 1
    rental_mode: RentalMode = RentalMode.SHIFT
    start_date: date
    end_date: date
    start_time: Optional[time] = None
    hours_count: Optional[int] = None
    shifts_count: int
    price_per_shift: float
    shifts_cost: float
    price_per_hour: Optional[float] = None
    hours_cost: float = 0.0
    work_cost: float
    delivery_type: DeliveryType
    delivery_price: float
    item_total: float
    shift_cost_for_day: float
    savings_vs_shift: float = 0.0
    allow_without_operator: bool
    without_operator: bool
    operator_required_doc: Optional[str] = None
    requires_document: bool


class CostCalculationResponse(BaseModel):
    """Итоговый ответ калькулятора стоимости аренды и доставки."""
    items: List[CostItemCalculation]
    total_shifts_cost: float
    total_hourly_cost: float = 0.0
    total_delivery_cost: float
    total_cost: float
    requires_documents: bool
