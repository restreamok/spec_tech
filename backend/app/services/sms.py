"""Отправка SMS-кодов подтверждения.

Провайдер выбирается настройкой SMS_PROVIDER:
- console — код пишется в лог (разработка и тесты);
- smsby — HTTP-запрос к API SMS.BY (production).

Интерфейс намеренно минимальный: остальные каналы (email, Telegram)
можно добавить отдельным классом, не меняя эндпоинты.
"""
import logging
from typing import Protocol

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class SmsProvider(Protocol):
    async def send(self, phone: str, text: str) -> None: ...


class ConsoleSmsProvider:
    """Пишет сообщение в лог, чтобы разработчик видел код без шлюза."""

    async def send(self, phone: str, text: str) -> None:
        logger.warning("SMS (console provider) to %s: %s", phone, text)


class SmsByProvider:
    """Отправка через API SMS.BY.

    Формат запроса: JSON с токеном, номером и текстом. URL, токен и имя
    отправителя задаются через .env, чтобы не менять код при смене тарифа.
    """

    async def send(self, phone: str, text: str) -> None:
        if not settings.SMS_BY_TOKEN:
            raise RuntimeError("SMS_BY_TOKEN не задан")

        payload = {
            "token": settings.SMS_BY_TOKEN,
            "phone": phone.lstrip("+"),
            "message": text,
        }
        if settings.SMS_BY_SENDER:
            payload["sender"] = settings.SMS_BY_SENDER

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(settings.SMS_BY_API_URL, json=payload)
            response.raise_for_status()


_provider: SmsProvider | None = None


def get_sms_provider() -> SmsProvider:
    """Возвращает настроенный провайдер (кешируется на процесс)."""
    global _provider
    if _provider is None:
        if settings.SMS_PROVIDER.lower() == "smsby":
            _provider = SmsByProvider()
        else:
            _provider = ConsoleSmsProvider()
    return _provider


def reset_sms_provider() -> None:
    """Сбрасывает кеш провайдера (используется в тестах)."""
    global _provider
    _provider = None


def build_verification_message(code: str) -> str:
    return (
        f"СпецТехАренда: код подтверждения {code}. "
        "Никому не сообщайте. Действует 10 минут."
    )


async def send_verification_code(phone: str, code: str) -> None:
    await get_sms_provider().send(phone, build_verification_message(code))
