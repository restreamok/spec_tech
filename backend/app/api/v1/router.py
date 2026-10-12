from fastapi import APIRouter
from app.api.v1.endpoints import auth

api_router = APIRouter()

# Подключение модуля аутентификации и профилей пользователей
api_router.include_router(auth.router, prefix="/auth", tags=["Аутентификация и безопасность"])
