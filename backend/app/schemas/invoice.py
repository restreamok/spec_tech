from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.invoice import InvoiceStatus


class InvoiceResponse(BaseModel):
    """Схема детального ответа по счёту на оплату."""
    id: int
    invoice_number: str
    order_id: int
    amount: float = Field(..., description="Сумма счёта с НДС 20%, BYN")
    vat_amount: float = Field(..., description="Сумма НДС (20%), BYN")
    amount_without_vat: float = Field(..., description="Сумма без НДС, BYN")
    status: InvoiceStatus = Field(..., description="Статус счёта: ISSUED, PAID, CANCELLED")
    payment_method: Optional[str] = Field(None, description="Способ оплаты")
    payment_date: Optional[datetime] = Field(None, description="Дата фактической оплаты")
    pdf_url: Optional[str] = Field(None, description="Ссылка для скачивания PDF счёта")
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class InvoicePaymentRecord(BaseModel):
    """Схема отметки об оплате счёта менеджером."""
    payment_method: str = Field(
        default="Безналичный банковский перевод",
        min_length=2,
        max_length=100,
        description="Способ оплаты (банк, ЕРИП, карта)"
    )
    payment_date: Optional[datetime] = Field(None, description="Дата платежа (по умолчанию текущее время)")
    manager_notes: Optional[str] = Field(None, max_length=500, description="Служебная пометка менеджера (номер платежного поручения и т.д.)")


class InvoiceListResponse(BaseModel):
    """Схема списка счетов с пагинацией."""
    items: List[InvoiceResponse]
    total: int
    page: int
    page_size: int
    pages: int
