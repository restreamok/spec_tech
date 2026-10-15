from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.models.equipment import DeliveryType
from app.models.order import DocumentStatus, OrderStatus
from app.schemas.equipment import EquipmentResponse
from app.schemas.user import UserResponse


class OrderItemCreate(BaseModel):
    """Схема добавления позиции спецтехники в заказ."""
    equipment_id: int = Field(..., ge=1, description="Идентификатор единицы спецтехники")
    start_date: date = Field(..., description="Дата начала аренды (ГГГГ-ММ-ДД)")
    end_date: date = Field(..., description="Дата окончания аренды включительно (ГГГГ-ММ-ДД)")
    without_operator: bool = Field(default=False, description="Аренда без нашего оператора (требуется допуск)")

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date < self.start_date:
            raise ValueError("Дата окончания аренды (end_date) не может быть раньше даты начала (start_date)")
        if self.start_date < date.today():
            raise ValueError("Дата начала аренды не может быть в прошлом")
        return self


class OrderCreate(BaseModel):
    """Схема создания новой заявки на аренду спецтехники."""
    site_address: str = Field(..., min_length=5, max_length=255, description="Точный адрес строительного объекта")
    contact_name: str = Field(..., min_length=2, max_length=150, description="ФИО контактного лица на объекте")
    contact_phone: str = Field(..., min_length=7, max_length=25, description="Телефон ответственного лица (+375...)")
    delivery_datetime: datetime = Field(..., description="Дата и время обязательной подачи техники на объект")
    customer_notes: Optional[str] = Field(None, max_length=1000, description="Примечания и пожелания заказчика")
    items: List[OrderItemCreate] = Field(..., min_length=1, description="Список арендуемой техники (позиции заказа)")


class OrderItemResponse(BaseModel):
    """Схема представления позиции техники в заказе."""
    id: int
    order_id: int
    equipment_id: int
    start_date: date
    end_date: date
    shifts_count: int
    without_operator: bool
    operator_document_url: Optional[str] = None
    operator_document_status: DocumentStatus
    price_per_shift_snapshot: float
    delivery_price_snapshot: float
    delivery_type_snapshot: DeliveryType
    total_item_price: float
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
    total_delivery_cost: float
    total_cost: float
    created_at: datetime
    updated_at: Optional[datetime] = None
    items: List[OrderItemResponse] = []
    user: Optional[UserResponse] = None

    model_config = ConfigDict(from_attributes=True)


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


class CostCalculationRequest(BaseModel):
    """Схема запроса предварительного расчета стоимости корзины."""
    items: List[OrderItemCreate] = Field(..., min_length=1, description="Список позиций для предварительного калькулятора")


class CostItemCalculation(BaseModel):
    """Расчет стоимости по отдельной единице техники."""
    equipment_id: int
    equipment_name: str
    start_date: date
    end_date: date
    shifts_count: int
    price_per_shift: float
    shifts_cost: float
    delivery_type: DeliveryType
    delivery_price: float
    item_total: float
    allow_without_operator: bool
    without_operator: bool
    operator_required_doc: Optional[str] = None
    requires_document: bool


class CostCalculationResponse(BaseModel):
    """Итоговый ответ калькулятора стоимости аренды и доставки."""
    items: List[CostItemCalculation]
    total_shifts_cost: float
    total_delivery_cost: float
    total_cost: float
    requires_documents: bool
