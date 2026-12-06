"""Правила пересечения бронирований для сменного и почасового режимов.

Смена занимает весь день (день начала — день окончания включительно).
Почасовая аренда занимает интервал времени внутри одного дня. Смена
конфликтует с любой почасовой арендой в пределах своих дат, а две
почасовые позиции конфликтуют только при пересечении времени.
"""
from dataclasses import dataclass
from datetime import date, time
from typing import Optional

from app.models.order import RentalMode
from app.services.pricing import time_to_minutes


@dataclass(frozen=True)
class BookingSlot:
    rental_mode: RentalMode
    start_date: date
    end_date: date
    start_time: Optional[time] = None
    hours_count: Optional[int] = None


def slot_from_item(item) -> BookingSlot:
    """Строит слот из ORM-модели OrderItem или схемы OrderItemCreate."""
    return BookingSlot(
        rental_mode=item.rental_mode,
        start_date=item.start_date,
        end_date=item.end_date,
        start_time=getattr(item, "start_time", None),
        hours_count=getattr(item, "hours_count", None),
    )


def _is_shift(slot: BookingSlot) -> bool:
    return slot.rental_mode == RentalMode.SHIFT


def _hourly_interval(slot: BookingSlot) -> tuple[int, int]:
    start = time_to_minutes(slot.start_time)  # type: ignore[arg-type]
    hours = int(slot.hours_count)  # type: ignore[arg-type]
    return start, start + hours * 60


def slots_conflict(first: BookingSlot, second: BookingSlot) -> bool:
    """Пересекаются ли два бронирования одной и той же машины."""
    first_is_shift = _is_shift(first)
    second_is_shift = _is_shift(second)

    if first_is_shift and second_is_shift:
        return first.start_date <= second.end_date and second.start_date <= first.end_date

    if first_is_shift:
        return second.start_date <= first.end_date and second.start_date >= first.start_date

    if second_is_shift:
        return first.start_date <= second.end_date and first.start_date >= second.start_date

    if first.start_date != second.start_date:
        return False

    first_start, first_end = _hourly_interval(first)
    second_start, second_end = _hourly_interval(second)
    return first_start < second_end and second_start < first_end


def find_overlapping_equipment_id(items) -> int | None:
    """Ищет конфликт между позициями одного заказа на одну машину."""
    grouped: dict[int, list] = {}
    for item in items:
        grouped.setdefault(item.equipment_id, []).append(item)

    for equipment_id, group in grouped.items():
        slots = [slot_from_item(item) for item in group]
        for index, first in enumerate(slots):
            for second in slots[index + 1:]:
                if slots_conflict(first, second):
                    return equipment_id
    return None
