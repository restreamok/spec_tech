"""Отправка кодов подтверждения email.

Провайдер выбирается настройкой EMAIL_PROVIDER:
- console — код пишется в лог (разработка, тесты и локальное демо);
- smtp — реальная отправка через стандартный smtplib (без новых зависимостей).

Отправка синхронная, поэтому в async-коде вызывается через run_in_threadpool.
Интерфейс намеренно минимальный: остальные каналы можно добавить отдельным
классом, не меняя эндпоинты.
"""
import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

from starlette.concurrency import run_in_threadpool

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailProvider(Protocol):
    async def send(self, email: str, subject: str, text: str) -> None: ...


class ConsoleEmailProvider:
    """Пишет письмо в лог, чтобы разработчик видел код без SMTP."""

    async def send(self, email: str, subject: str, text: str) -> None:
        logger.warning(
            "EMAIL (console provider) to %s | %s | %s", email, subject, text
        )


class SmtpEmailProvider:
    """Отправка через SMTP-сервер (Gmail, Mail.ru, Resend и т.п.)."""

    async def send(self, email: str, subject: str, text: str) -> None:
        if not settings.SMTP_HOST:
            raise RuntimeError("SMTP_HOST не задан")
        await run_in_threadpool(self._send_sync, email, subject, text)

    @staticmethod
    def _send_sync(email: str, subject: str, text: str) -> None:
        sender = settings.SMTP_FROM or settings.SMTP_USER
        if not sender:
            raise RuntimeError("SMTP_FROM или SMTP_USER не задан")

        message = EmailMessage()
        message["From"] = sender
        message["To"] = email
        message["Subject"] = subject
        message.set_content(text)

        if settings.SMTP_PORT == 465:
            with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                if settings.SMTP_USER:
                    server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.send_message(message)
            return

        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
            if settings.SMTP_USE_TLS:
                server.starttls()
            if settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(message)


_provider: EmailProvider | None = None


def get_email_provider() -> EmailProvider:
    """Возвращает настроенный провайдер (кешируется на процесс)."""
    global _provider
    if _provider is None:
        if settings.EMAIL_PROVIDER.lower() == "smtp":
            _provider = SmtpEmailProvider()
        else:
            _provider = ConsoleEmailProvider()
    return _provider


def reset_email_provider() -> None:
    """Сбрасывает кеш провайдера (используется в тестах)."""
    global _provider
    _provider = None


def build_verification_subject() -> str:
    return "СпецТехАренда: подтверждение email"


def build_verification_message(code: str) -> str:
    ttl_minutes = max(1, settings.EMAIL_CODE_TTL_SECONDS // 60)
    return (
        f"Здравствуйте!\n\n"
        f"Код подтверждения email для аккаунта СпецТехАренда: {code}\n\n"
        f"Код действует {ttl_minutes} минут. Никому не сообщайте его.\n\n"
        f"Если вы не запрашивали код, просто проигнорируйте это письмо."
    )


async def send_verification_code(email: str, code: str) -> None:
    await get_email_provider().send(
        email,
        build_verification_subject(),
        build_verification_message(code),
    )
