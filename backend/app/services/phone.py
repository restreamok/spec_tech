"""Нормализация и проверка телефонных номеров (Беларусь, +375)."""
import re

_PHONE_DIGITS_RE = re.compile(r"\D+")


class InvalidPhoneError(ValueError):
    """Номер не похож на белорусский мобильный/городской номер."""


def normalize_phone(raw: str) -> str:
    """Приводит номер к формату +375XXXXXXXXX.

    Принимает +375..., 375..., 80..., а также номер из 9 цифр без кода
    страны: 29 111 22 33 → +375291112233.
    """
    if raw is None:
        raise InvalidPhoneError("Укажите номер телефона")

    digits = _PHONE_DIGITS_RE.sub("", str(raw)).strip()
    if digits.startswith("80") and len(digits) == 11:
        digits = digits[2:]
    elif len(digits) == 9:
        digits = "375" + digits
    elif digits.startswith("375"):
        pass
    else:
        raise InvalidPhoneError("Телефон должен быть в формате +375XXXXXXXXX")

    if len(digits) != 12 or not digits.startswith("375"):
        raise InvalidPhoneError("Телефон должен быть в формате +375XXXXXXXXX")

    return "+" + digits


def mask_phone(phone: str) -> str:
    """Маскирует номер для логов и интерфейса: +37529***2233."""
    if len(phone) < 8:
        return phone
    return f"{phone[:5]}***{phone[-4:]}"
