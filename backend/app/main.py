import logging
import os
import posixpath
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
import uvicorn

from app.core.config import settings
from app.api.v1.router import api_router
from app.api.v1.endpoints.health import router as health_router
from app.web.router import web_router

logger = logging.getLogger("spetsteh")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


app = FastAPI(
    title=f"{settings.PROJECT_NAME} — Backend API",
    description=(
        "Автоматизированная веб-система аренды строительной и специальной техники «СпецТехАренда». "
        "Серверная часть построена на асинхронном стеке FastAPI, SQLAlchemy 2.0 (asyncpg) и PostgreSQL."
    ),
    version=settings.VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)

# Настройка CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_headers=["*"],
    allow_methods=["*"]
)


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """P1-11: базовые защитные HTTP-заголовки для всех ответов."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response


class PrivateStaticGuardMiddleware(BaseHTTPMiddleware):
    """H-5: закрывает прямую раздачу приватных файлов через /static.

    Сгенерированные PDF и удостоверения машинистов отдаются только через
    авторизованные API-эндпоинты. Публичными остаются лишь фото техники.
    """

    PRIVATE_PATHS = (
        "/static/uploads/documents",
        "/static/uploads/generated_docs",
    )

    async def dispatch(self, request: Request, call_next):
        # normpath закрывает варианты вида /static//uploads/documents/… и
        # /static/uploads/documents/../documents/…, которые иначе обошли бы
        # проверку префикса, но были бы развёрнуты StaticFiles.
        normalized_path = posixpath.normpath(request.url.path)
        if any(
            normalized_path == path or normalized_path.startswith(path + "/")
            for path in self.PRIVATE_PATHS
        ):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        return await call_next(request)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """P1-6: request-id, время обработки и логирование запросов."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request_id=%s method=%s path=%s status=%s duration_ms=%.1f",
            request_id, request.method, request.url.path, response.status_code, elapsed_ms,
        )
        return response


app.add_middleware(PrivateStaticGuardMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestContextMiddleware)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Единый формат ошибок валидации (P1-6)."""
    return JSONResponse(
        status_code=422,
        content={
            "detail": jsonable_encoder(exc.errors()),
            "message": "Ошибка валидации входных данных",
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Единый формат внутренних ошибок без утечки деталей стека (P1-6)."""
    request_id = getattr(request.state, "request_id", None)
    logger.exception(
        "Unhandled exception request_id=%s %s %s",
        request_id, request.method, request.url.path,
    )
    headers = dict(SECURITY_HEADERS)
    if request_id:
        headers["X-Request-ID"] = request_id
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Внутренняя ошибка сервера",
            "request_id": request_id,
        },
        headers=headers,
    )

# Настройка раздачи статических файлов (изображения спецтехники, документы)
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
os.makedirs(os.path.join(STATIC_DIR, "uploads", "equipment"), exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "uploads", "documents"), exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "uploads", "generated_docs"), exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Подключение служебного эндпоинта проверки здоровья системы (/api/health)
app.include_router(health_router, prefix="/api", tags=["Диагностика и мониторинг"])

# Подключение API версии 1 (/api/v1/...) для будущих модулей
app.include_router(api_router, prefix=settings.API_V1_STR)

# Подключение интерактивного пользовательского веб-интерфейса (Jinja2 + Tailwind)
app.include_router(web_router)


@app.get("/api", tags=["Системные"])
async def root():
    """Корневой информационный эндпоинт со статусом системы и ссылками."""
    return {
        "project": settings.PROJECT_NAME,
        "status": "online",
        "version": settings.VERSION,
        "docs": "/docs",
        "health_check": "/api/health",
        "web_catalog": "/",
        "web_cabinet": "/cabinet",
        "web_admin": "/admin"
    }



if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
