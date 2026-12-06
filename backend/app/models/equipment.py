import enum
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional, Dict, Any
from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    JSON,
    func
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

if TYPE_CHECKING:
    from app.models.category import Category


class DeliveryType(str, enum.Enum):
    """Тип доставки техники на строительный объект."""
    SELF_PROPELLED = "SELF_PROPELLED"   # Своим ходом (колесная техника: автокран, манипулятор)
    LOWBOY_TRAILER = "LOWBOY_TRAILER"   # Трал / спецприцеп (гусеничные экскаваторы, катки)

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            val_upper = value.upper()
            for member in cls:
                if member.name == val_upper or member.value == val_upper:
                    return member
        return None


class EquipmentStatus(str, enum.Enum):
    """Статус доступности единицы техники в арендном парке."""
    AVAILABLE = "AVAILABLE"       # Доступна для аренды
    RENTED = "RENTED"             # В настоящее время на объекте
    MAINTENANCE = "MAINTENANCE"   # На ТО / сервисном обслуживании
    ARCHIVED = "ARCHIVED"         # Снята с проката (мягкое удаление Soft Delete)

    @classmethod
    def _missing_(cls, value):
        if isinstance(value, str):
            val_upper = value.upper()
            for member in cls:
                if member.name == val_upper or member.value == val_upper:
                    return member
        return None


class Equipment(Base):
    """Модель единицы строительной и специальной техники."""
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Идентификатор категории техники"
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
        comment="Наименование модели (например, Гусеничный экскаватор CAT 320 GC)"
    )
    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Подробное техническое описание и область применения"
    )
    
    # Финансовые условия и тарифы
    price_per_shift: Mapped[float] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Стоимость аренды за стандартную смену (8 часов), BYN"
    )
    price_per_hour: Mapped[float] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Стоимость почасовой аренды за 1 час работы, BYN"
    )
    overtime_hour_rate: Mapped[Optional[float]] = mapped_column(
        Numeric(10, 2),
        nullable=True,
        comment="Стоимость часа переработки сверх смены (8 часов), BYN"
    )

    # Параметры логистики и доставки
    delivery_type: Mapped[DeliveryType] = mapped_column(
        Enum(DeliveryType, name="delivery_type", native_enum=True),
        default=DeliveryType.SELF_PROPELLED,
        nullable=False,
        comment="Тип подачи: своим ходом или на низкорамном трале"
    )
    delivery_price: Mapped[float] = mapped_column(
        Numeric(10, 2),
        default=0.0,
        nullable=False,
        comment="Базовая стоимость доставки техники на объект, BYN"
    )

    # Условия работы оператора (машиниста)
    has_operator: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Возможность предоставления штатного оператора/машиниста"
    )
    allow_without_operator: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Разрешена ли аренда техники без нашего машиниста"
    )
    operator_required_doc: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="Требуемое удостоверение/допуск при аренде без оператора"
    )

    # Детальные технические характеристики (JSON: объем ковша, масса, длина стрелы и т.д.)
    specifications: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
        comment="Спецификация машины (масса, габариты, емкость ковша, вылет стрелы)"
    )

    # Статус в каталоге
    status: Mapped[EquipmentStatus] = mapped_column(
        Enum(EquipmentStatus, name="equipment_status", native_enum=True),
        default=EquipmentStatus.AVAILABLE,
        nullable=False,
        index=True,
        comment="Статус доступности (AVAILABLE, RENTED, MAINTENANCE, ARCHIVED)"
    )

    # Количество одинаковых машин в парке (одна карточка модели = несколько единиц)
    units_count: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default="1",
        nullable=False,
        comment="Количество единиц техники этой модели в парке"
    )

    # Фотографии и медиа
    main_image_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Основное фото единицы техники"
    )
    images: Mapped[List[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
        comment="Список дополнительных фотографий машины"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        onupdate=func.now(),
        nullable=True
    )

    # Связь с категорией
    category: Mapped["Category"] = relationship(
        "Category",
        back_populates="equipment_items",
        lazy="joined"
    )

    def __repr__(self) -> str:
        return f"<Equipment id={self.id} name='{self.name}' status='{self.status.value}'>"
