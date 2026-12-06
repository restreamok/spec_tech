"""Простой in-memory rate limiter для защиты эндпоинтов аутентификации (P0-4).

Реализация не требует внешних зависимостей (Redis и т.п. в проекте не используются).
Ограничение действует в рамках одного процесса приложения; для одного инстанса
Uvicorn этого достаточно. При горизонтальном масштабировании потребуется
распределённое хранилище (например, Redis).
"""
import math
import time
from collections import deque
from typing import Deque, Dict

from fastapi import HTTPException, Request, status

from app.core.config import settings


class SlidingWindowRateLimiter:
    """Скользящее окно: не более `max_requests` запросов за `window_seconds` с одного IP."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = {}

    @staticmethod
    def _client_key(request: Request) -> str:
        # X-Forwarded-For учитывается только при явно включённом доверии прокси,
        # иначе клиент мог бы подделать IP и обойти лимит.
        if settings.RATE_LIMIT_TRUST_PROXY:
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                first = forwarded.split(",")[0].strip()
                if first:
                    return first
        if request.client and request.client.host:
            return request.client.host
        return "unknown"

    def reset(self) -> None:
        """Сбросить накопленную статистику (используется в тестах)."""
        self._hits.clear()

    def _prune(self, now: float) -> None:
        """Удаляет пустые/устаревшие записи, чтобы словарь не рос бесконечно."""
        window_start = now - self.window_seconds
        stale_keys = []
        for key, hits in self._hits.items():
            while hits and hits[0] <= window_start:
                hits.popleft()
            if not hits:
                stale_keys.append(key)
        for key in stale_keys:
            self._hits.pop(key, None)

    async def __call__(self, request: Request) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return

        key = self._client_key(request)
        now = time.monotonic()
        window_start = now - self.window_seconds

        # Периодическая очистка словаря от «остывших» IP
        if len(self._hits) > 1024:
            self._prune(now)

        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= window_start:
            hits.popleft()

        if len(hits) >= self.max_requests:
            retry_after = max(1, math.ceil(self.window_seconds - (now - hits[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Слишком много запросов. Повторите попытку через {retry_after} сек."
                ),
                headers={"Retry-After": str(retry_after)},
            )

        hits.append(now)


# Отдельные «вёдра» для каждого эндпоинта (ключ — IP клиента)
login_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60)
register_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)
refresh_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)
sms_send_limiter = SlidingWindowRateLimiter(
    max_requests=settings.SMS_MAX_PER_IP_PER_HOUR,
    window_seconds=3600,
)
sms_verify_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=3600)
email_send_limiter = SlidingWindowRateLimiter(
    max_requests=settings.EMAIL_MAX_PER_IP_PER_HOUR,
    window_seconds=3600,
)
email_verify_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=3600)

ALL_LIMITERS = (
    login_limiter,
    register_limiter,
    refresh_limiter,
    sms_send_limiter,
    sms_verify_limiter,
    email_send_limiter,
    email_verify_limiter,
)


def reset_all_limiters() -> None:
    """Сброс всех лимитеров (для тестов)."""
    for limiter in ALL_LIMITERS:
        limiter.reset()
