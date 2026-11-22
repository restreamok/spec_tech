from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.equipment import DeliveryType, EquipmentStatus
from app.schemas.category import CategoryResponse


class EquipmentBase(BaseModel):
    """Базовые атрибуты единицы техники."""
    category_id: int = Field(..., description="ID категории спецтехники")
    name: str = Field(..., min_length=2, max_length=255, description="Наименование модели")
    description: str = Field(..., min_length=5, description="Подробное описание и назначение")
    price_per_shift: float = Field(..., gt=0, description="Стоимость аренды за смену (8ч), BYN")
    price_per_hour: float = Field(..., gt=0, description="Стоимость почасовой аренды за 1 час, BYN")
    overtime_hour_rate: Optional[float] = Field(
        None,
        gt=0,
        description="Стоимость часа переработки сверх смены (8 часов), BYN"
    )
    delivery_type: DeliveryType = Field(
        default=DeliveryType.SELF_PROPELLED,
        description="Тип доставки: SELF_PROPELLED (своим ходом) или LOWBOY_TRAILER (трал)"
    )
    delivery_price: float = Field(default=0.0, ge=0, description="Базовая стоимость доставки на объект, BYN")
    has_operator: bool = Field(default=True, description="Предоставляется ли оператор")
    allow_without_operator: bool = Field(default=False, description="Разрешена ли аренда без оператора")
    operator_required_doc: Optional[str] = Field(
        None,
        max_length=255,
        description="Требуемый документ/допуск при аренде без оператора"
    )
    specifications: Dict[str, Any] = Field(
        default_factory=dict,
        description="Технические характеристики (масса, грузоподъемность, вылет стрелы и т.д.)"
    )
    status: EquipmentStatus = Field(
        default=EquipmentStatus.AVAILABLE,
        description="Статус: AVAILABLE, RENTED, MAINTENANCE, ARCHIVED"
    )
    units_count: int = Field(
        1,
        ge=1,
        le=999,
        description="Количество единиц этой модели в парке"
    )
    main_image_url: Optional[str] = Field(None, description="Ссылка на главное изображение")
    images: List[str] = Field(default_factory=list, description="Список ссылок на дополнительные фото")


class EquipmentCreate(EquipmentBase):
    """Схема создания новой единицы техники."""
    pass


class EquipmentUpdate(BaseModel):
    """Схема частичного обновления единицы техники."""
    category_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=2, max_length=255)
    description: Optional[str] = Field(None, min_length=5)
    price_per_shift: Optional[float] = Field(None, gt=0)
    price_per_hour: Optional[float] = Field(None, gt=0)
    overtime_hour_rate: Optional[float] = Field(None, gt=0)
    delivery_type: Optional[DeliveryType] = None
    delivery_price: Optional[float] = Field(None, ge=0)
    has_operator: Optional[bool] = None
    allow_without_operator: Optional[bool] = None
    operator_required_doc: Optional[str] = None
    specifications: Optional[Dict[str, Any]] = None
    status: Optional[EquipmentStatus] = None
    units_count: Optional[int] = Field(None, ge=1, le=999, description="Количество единиц этой модели в парке")
    main_image_url: Optional[str] = None
    images: Optional[List[str]] = None


class EquipmentResponse(EquipmentBase):
    """Схема ответа для детального представления спецтехники."""
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    category: Optional[CategoryResponse] = None

    model_config = ConfigDict(from_attributes=True)


class EquipmentListResponse(BaseModel):
    """Схема ответа со списком спецтехники и пагинацией."""
    items: List[EquipmentResponse]
    total: int = Field(..., description="Общее количество единиц техники по фильтру")
    page: int = Field(..., description="Текущая страница (начиная с 1)")
    page_size: int = Field(..., description="Фиксированное количество элементов на странице")
    pages: int = Field(..., description="Всего страниц")
