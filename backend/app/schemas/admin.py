from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.models.equipment import EquipmentStatus


class DashboardStatsResponse(BaseModel):
    """Сводные показатели эффективности и аналитики автопарка (Yandex Fleet KPI)."""
    # Парк техники
    total_equipment: int = Field(..., description="Всего единиц техники на балансе")
    available_equipment: int = Field(..., description="Свободно и готово к выезду")
    rented_equipment: int = Field(..., description="В работе на строительных объектах")
    maintenance_equipment: int = Field(..., description="На техническом обслуживании / ремонте")
    utilization_rate: float = Field(..., description="Коэффициент загрузки парка, %")

    # Операционная очередь
    pending_orders_count: int = Field(..., description="Заявок ожидают проверки диспетчером")
    pending_documents_count: int = Field(default=0, description="Документов/удостоверений на проверке диспетчером")
    active_orders_count: int = Field(..., description="Активных заказов в работе")
    completed_orders_count: int = Field(..., description="Успешно завершенных заказов")

    # Финансовые показатели (ЗАО «Альфа-Банк»)
    total_revenue: float = Field(..., description="Фактическая оплаченная выручка, BYN")
    pending_revenue: float = Field(..., description="Дебиторская задолженность (выставленные счета), BYN")
    total_orders_volume: float = Field(..., description="Суммарный объем договоров аренды, BYN")

    model_config = ConfigDict(from_attributes=True)


class EquipmentMaintenanceUpdate(BaseModel):
    """Схема перевода техники на сервисное обслуживание или возврат в строй."""
    status: EquipmentStatus = Field(..., description="Новый статус техники (AVAILABLE / MAINTENANCE / ARCHIVED)")
    notes: Optional[str] = Field(None, max_length=500, description="Причина отправки на ТО (замена масла, ремонт РВД, плановое ТО)")

    @field_validator("status")
    @classmethod
    def validate_maintenance_status(cls, value: EquipmentStatus) -> EquipmentStatus:
        """Через сервисный эндпоинт нельзя вручную выставить RENTED.

        RENTED — вычисляемый статус занятости на объекте; он управляется
        жизненным циклом заказов, а не формой ТО.
        """
        allowed = {
            EquipmentStatus.AVAILABLE,
            EquipmentStatus.MAINTENANCE,
            EquipmentStatus.ARCHIVED,
        }
        if value not in allowed:
            raise ValueError("Допустимые статусы: AVAILABLE, MAINTENANCE или ARCHIVED")
        return value


class TimelineBookingEntry(BaseModel):
    """Элемент бронирования машины на временной шкале."""
    order_id: int
    order_number: str
    client_name: str
    start_date: str
    end_date: str
    shifts_count: int
    order_status: str
    site_address: str


class EquipmentTimelineItem(BaseModel):
    """Занятость конкретной машины в шахматке диспетчера."""
    equipment_id: int
    equipment_name: str
    category_name: str
    current_status: str
    bookings: List[TimelineBookingEntry] = []
