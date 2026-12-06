"""Расчёт стоимости аренды для сменного и почасового режимов.

Единственный источник истины для цен: и калькулятор, и создание заказа
вызывают `calculate_item_pricing`, поэтому суммы не расходятся.
"""
from dataclasses import dataclass
from datetime import date, time
from typing import Optional

from app.models.order import RentalMode

# Почасовая аренда: минимум и максимум часов, рабочее окно подачи.
HOURLY_MIN_HOURS = 2
HOURLY_MAX_HOURS = 12
WORKDAY_START = time(8, 0)
WORKDAY_END = time(20, 0)


class RentalTermsError(ValueError):
    """Некорректные условия аренды (часы, время, даты)."""


def time_to_minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def hourly_end_time(start_time: time, hours_count: int) -> time:
    """Возвращает время окончания почасовой аренды с проверкой рабочего окна."""
    if hours_count < HOURLY_MIN_HOURS or hours_count > HOURLY_MAX_HOURS:
        raise RentalTermsError(
            f"Почасовая аренда возможна от {HOURLY_MIN_HOURS} до {HOURLY_MAX_HOURS} часов"
        )
    start_minutes = time_to_minutes(start_time)
    if start_minutes < time_to_minutes(WORKDAY_START):
        raise RentalTermsError(
            f"Время подачи не может быть раньше {WORKDAY_START.strftime('%H:%M')}"
        )
    end_minutes = start_minutes + hours_count * 60
    if end_minutes > time_to_minutes(WORKDAY_END):
        raise RentalTermsError(
            f"Аренда должна завершиться не позже {WORKDAY_END.strftime('%H:%M')}"
        )
    return time(end_minutes // 60, end_minutes % 60)


def validate_hourly_terms(
    start_date: date,
    end_date: Optional[date],
    start_time: Optional[time],
    hours_count: Optional[int],
) -> None:
    """Проверяет обязательные поля почасовой позиции."""
    if start_time is None:
        raise RentalTermsError("Для почасовой аренды укажите время начала работ")
    if hours_count is None:
        raise RentalTermsError("Для почасовой аренды укажите количество часов")
    if end_date is not None and end_date != start_date:
        raise RentalTermsError("Почасовая аренда оформляется в пределах одного дня")
    hourly_end_time(start_time, hours_count)


@dataclass(frozen=True)
class ItemPricing:
    """Результат расчёта одной позиции заказа."""
    rental_mode: RentalMode
    start_date: date
    end_date: date
    start_time: Optional[time]
    hours_count: Optional[int]
    shifts_count: int
    price_per_shift: float
    shifts_cost: float
    price_per_hour: Optional[float]
    hours_cost: float
    work_cost: float
    delivery_price: float
    item_total: float
    shift_cost_for_day: float
    savings_vs_shift: float


def calculate_item_pricing(
    *,
    rental_mode: RentalMode,
    price_per_shift: float,
    price_per_hour: Optional[float],
    delivery_price: float,
    start_date: date,
    end_date: date,
    start_time: Optional[time] = None,
    hours_count: Optional[int] = None,
) -> ItemPricing:
    """Считает стоимость позиции для выбранного режима аренды.

    Смена: цена за смену × количество дней + доставка.
    Час: цена за час × количество часов + доставка (один выезд).
    `savings_vs_shift` показывает, сколько клиент переплатит за почасовой
    вариант по сравнению с одной сменой (0, если смена не выгоднее).
    """
    shift_price = round(float(price_per_shift), 2)
    delivery = round(float(delivery_price), 2)

    if rental_mode == RentalMode.HOURLY:
        validate_hourly_terms(start_date, end_date, start_time, hours_count)
        if price_per_hour is None:
            raise RentalTermsError("Для этой техники не задан почасовой тариф")
        rate = round(float(price_per_hour), 2)
        hours = int(hours_count)  # type: ignore[arg-type]
        hours_cost = round(rate * hours, 2)
        item_total = round(hours_cost + delivery, 2)
        savings = round(max(0.0, hours_cost - shift_price), 2)
        return ItemPricing(
            rental_mode=RentalMode.HOURLY,
            start_date=start_date,
            end_date=start_date,
            start_time=start_time,
            hours_count=hours,
            shifts_count=0,
            price_per_shift=shift_price,
            shifts_cost=0.0,
            price_per_hour=rate,
            hours_cost=hours_cost,
            work_cost=hours_cost,
            delivery_price=delivery,
            item_total=item_total,
            shift_cost_for_day=shift_price,
            savings_vs_shift=savings,
        )

    shifts = (end_date - start_date).days + 1
    shifts_cost = round(shift_price * shifts, 2)
    item_total = round(shifts_cost + delivery, 2)
    return ItemPricing(
        rental_mode=RentalMode.SHIFT,
        start_date=start_date,
        end_date=end_date,
        start_time=None,
        hours_count=None,
        shifts_count=shifts,
        price_per_shift=shift_price,
        shifts_cost=shifts_cost,
        price_per_hour=round(float(price_per_hour), 2) if price_per_hour is not None else None,
        hours_cost=0.0,
        work_cost=shifts_cost,
        delivery_price=delivery,
        item_total=item_total,
        shift_cost_for_day=shift_price,
        savings_vs_shift=0.0,
    )
