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


ORDER_STATUS_LABELS = {
    "PENDING": "ожидает рассмотрения",
    "UNDER_REVIEW": "на проверке документов",
    "APPROVED": "одобрена, техника забронирована",
    "IN_PROGRESS": "техника на объекте, аренда началась",
    "COMPLETED": "аренда завершена",
    "REJECTED": "отклонена",
    "CANCELLED": "отменена",
}


def build_order_status_subject(order, status_value: str) -> str:
    label = ORDER_STATUS_LABELS.get(status_value, status_value)
    return f"СпецТехАренда: заявка {order.order_number} — {label}"


def build_order_status_message(order, previous_status: str | None, status_value: str) -> str:
    label = ORDER_STATUS_LABELS.get(status_value, status_value)
    user = getattr(order, "user", None)
    greeting_name = getattr(user, "full_name_or_company", None) or "клиент"
    previous_label = ORDER_STATUS_LABELS.get(previous_status or "", previous_status)

    lines = [
        f"Здравствуйте, {greeting_name}!",
        "",
        f"Статус заявки {order.order_number} изменился: {label}.",
    ]
    if previous_status and previous_status != status_value:
        lines.append(f"Предыдущий статус: {previous_label}.")

    lines.extend(
        [
            "",
            f"Объект: {order.site_address}",
            f"Подача техники: {order.delivery_datetime}",
            "",
            "Состав заявки:",
        ]
    )
    for item in getattr(order, "items", []) or []:
        equipment = getattr(item, "equipment", None)
        name = getattr(equipment, "name", None) or f"Техника #{item.equipment_id}"
        quantity = max(1, int(getattr(item, "quantity", 1) or 1))
        lines.append(
            f"- {name} × {quantity} ед., {item.start_date} — {item.end_date}"
        )

    if status_value == "REJECTED" and getattr(order, "manager_notes", None):
        lines.extend(["", f"Причина отклонения: {order.manager_notes}"])

    lines.extend(
        [
            "",
            "Подробности и документы доступны в личном кабинете: /cabinet",
            "",
            "Это автоматическое письмо, отвечать на него не нужно.",
        ]
    )
    return "\n".join(lines)


async def send_order_status_notification(order, previous_status: str | None = None) -> None:
    """Отправляет письмо клиенту о смене статуса заказа.

    Ошибка почты не должна откатывать изменение статуса: пишем предупреждение
    в лог и продолжаем. Провайдер выбирается настройкой EMAIL_PROVIDER
    (console для демо, smtp для реальной отправки).
    """
    user = getattr(order, "user", None)
    email = getattr(user, "email", None)
    if not email:
        return
    status_value = order.status.value if hasattr(order.status, "value") else str(order.status)
    try:
        await get_email_provider().send(
            email,
            build_order_status_subject(order, status_value),
            build_order_status_message(order, previous_status, status_value),
        )
    except Exception:
        logger.exception(
            "Не удалось отправить письмо о статусе заказа %s на %s",
            getattr(order, "order_number", order.id),
            email,
        )
