from fastapi import APIRouter
from app.api.v1.endpoints import auth, categories, equipment, invoices, orders

api_router = APIRouter()

# Подключение модуля аутентификации и профилей пользователей
api_router.include_router(auth.router, prefix="/auth", tags=["Аутентификация и безопасность"])

# Подключение каталога спецтехники и категорий
api_router.include_router(categories.router, prefix="/categories", tags=["Категории спецтехники"])
api_router.include_router(equipment.router, prefix="/equipment", tags=["Каталог спецтехники"])

# Подключение модуля заказов и бронирования спецтехники
api_router.include_router(orders.router, prefix="/orders", tags=["Заказы и бронирование"])

# Подключение счетов на оплату и финансовых документов
api_router.include_router(invoices.router, prefix="/invoices", tags=["Счета и финансы"])

