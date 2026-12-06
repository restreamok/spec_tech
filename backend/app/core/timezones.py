"""Единые правила работы с датой/временем в приложении.

Проект работает по времени Минска (Беларусь, UTC+3, без перехода на летнее
время). Если клиент присылает `delivery_datetime` без смещения (naive), оно
трактуется как местное время Минска; при сохранении значение нормализуется
в UTC. Это исключает сдвиг правила отмены «≥ 24 часов» на 3 часа.
"""
from datetime import datetime, timedelta, timezone

# Беларусь: постоянный UTC+3 с 2011 года (перехода на летнее время нет).
MINSK_TZ = timezone(timedelta(hours=3), name="Europe/Minsk")


def as_minsk(value: datetime) -> datetime:
    """Возвращает timezone-aware datetime в часовом поясе Минска.

    Naive-значения считаются локальным временем Минска.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=MINSK_TZ)
    return value.astimezone(MINSK_TZ)


def to_utc(value: datetime) -> datetime:
    """Нормализует datetime в timezone-aware UTC (naive = время Минска)."""
    return as_minsk(value).astimezone(timezone.utc)
