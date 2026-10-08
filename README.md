# Автоматизированная веб-система «СпецТехАренда»

Веб-приложение для аренды строительной и специальной техники в Республике Беларусь.

## 🏗 Архитектура и стек технологий

Проект организован по схеме монорепозитория, разделенного на серверную и клиентскую части:

* **Backend:** Python 3.10+, FastAPI (async), SQLAlchemy 2.0 (async), Alembic, Pydantic v2, PostgreSQL 16.
* **Frontend:** Next.js (App Router), React, TailwindCSS, Axios (планируется к реализации на этапе разработки фронтенда).
* **Инфраструктура:** Docker / Docker Compose (PostgreSQL 16), Nginx (reverse proxy для продакшн).

---

## 📁 Структура репозитория

```text
Project/
├── backend/            # Серверное приложение на FastAPI
│   ├── app/            # Исходный код бэкенда
│   │   ├── api/        # Маршрутизаторы эндпоинтов (v1, health)
│   │   ├── core/       # Настройки приложения и безопасность
│   │   ├── db/         # Подключение к БД и базовые декларативные классы
│   │   ├── models/     # Декларативные модели SQLAlchemy
│   │   ├── schemas/    # Pydantic-схемы валидации данных
│   │   └── main.py     # Точка входа ASGI-приложения
│   ├── alembic/        # Миграции структуры базы данных
│   ├── .env.example    # Пример переменных окружения
│   └── requirements.txt# Зависимости Python
├── frontend/           # Клиентская часть на Next.js
│   └── README.md       # Описание структуры фронтенда
├── docker-compose.yml  # Декларативное управление локальной БД PostgreSQL
├── .gitignore          # Исключения версионирования Git
└── README.md           # Главное описание проекта
```

---

## 🚀 Быстрый старт (Backend)

### 1. Запуск базы данных
```bash
docker compose up -d
```

### 2. Подготовка окружения бэкенда
```bash
cd backend
uv venv .venv
.\.venv\Scripts\Activate.ps1
uv pip install -r requirements.txt
```

### 3. Настройка переменных окружения
Скопируйте файл `.env.example` в `.env` и при необходимости скорректируйте параметры:
```bash
cp .env.example .env
```

### 4. Применение миграций базы данных
```bash
alembic upgrade head
```

### 5. Запуск сервера разработки
```bash
uvicorn app.main:app --reload --port 8000
```

Сервер будет доступен по адресам:
* API Root: [http://localhost:8000/](http://localhost:8000/)
* Health Check: [http://localhost:8000/api/health](http://localhost:8000/api/health)
* Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
