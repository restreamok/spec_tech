# Автоматизированная веб-система «СпецТехАренда»

Веб-приложение для аренды строительной и специальной техники в Республике Беларусь: проектирование каталога с классификатором логистики (трал / своим ходом), модуль онлайн-бронирования с защитой от пересечения дат (double-booking), валидация квалификационных удостоверений машинистов, юридический документооборот (PDF: Договор, Счёт-фактура, Акты приёма-передачи), финансовый учёт платежей в ЗАО «Альфа-Банк», автоматизированное рабочее место диспетчера (Fleet KPI, интерактивная шахматка занятости парка, управление ТО) и личный кабинет заказчика в концепции High-Density Marketplace.

---

## 🏗 Архитектура и стек технологий

* **Backend:** Python 3.10+, FastAPI (async ASGI), SQLAlchemy 2.0 (async ORM), Alembic (миграции), Pydantic v2 (валидация), ReportLab (PDF-генератор документов по нормам ГК РБ и СТБ 6.38-2016), Jinja2 (серверный рендеринг веб-интерфейса).
* **СУБД:** PostgreSQL 16 (реляционные связи, ENUM-типы, индексы доступности).
* **Безопасность:** OAuth2 Password Bearer, криптографическое хеширование паролей (bcrypt), JWT-токены (Access 60 минут, Refresh 7 дней), ролевой контроль доступа (RBAC: `admin`, `manager`, `customer`).
* **Интерфейс (UI):** High-Density Marketplace (высокая информационная плотность в духе профессиональных классифайдов Kufar / Avito / Авто.ру), Tailwind CSS, динамический hover-scrubbing галерей, фасетная фильтрация, таймлайн-шахматка, отсутствие пустого «AI-slop».
* **Инфраструктура:** Docker / Docker Compose (контейнер СУБД PostgreSQL).

---

## 📁 Структура репозитория

```text
Project/
├── backend/                  # Серверная часть и веб-интерфейс
│   ├── app/
│   │   ├── api/              # Маршрутизаторы REST API
│   │   │   ├── deps.py       # Внедрение зависимостей (JWT, RBAC, гибкая авторизация)
│   │   │   └── v1/           # Эндпоинты v1: auth, catalog, orders, invoices, admin
│   │   ├── core/             # Конфигурация (.env) и криптография (security.py)
│   │   ├── db/               # Async Engine, AsyncSession, Declarative Base
│   │   ├── models/           # Модели: User, Category, Equipment, Order, OrderItem, Invoice
│   │   ├── schemas/          # Pydantic-схемы валидации запросов и ответов
│   │   ├── services/         # Сервис генерации PDF ReportLab (document_generator.py)
│   │   ├── web/              # Веб-роутер и Jinja2 HTML-шаблоны
│   │   │   └── templates/    # base.html, catalog.html, cabinet.html, dispatcher.html, login.html
│   │   └── main.py           # Точка входа приложения FastAPI
│   ├── alembic/              # Миграции структуры базы данных PostgreSQL
│   ├── static/               # Статические файлы: фото техники, загруженные права, PDF-документы
│   ├── seed_users.py         # Скрипт начального посева пользователей и ролей
│   ├── seed_equipment.py     # Скрипт наполнения парка техники и категорий
│   ├── test_auth_flow.py     # Тест-сьют аутентификации и RBAC (9 тестов)
│   ├── test_equipment_flow.py# Тест-сьют каталога, фильтрации и логистики (18 тестов)
│   ├── test_orders_flow.py   # Тест-сьют бронирования и проверки прав (15 тестов)
│   ├── test_documents_and_invoices_flow.py # Тест-сьют PDF и счетов Альфа-Банка (11 тестов)
│   ├── test_dispatcher_and_cabinet_flow.py # Тест-сьют Fleet, шахматки и ТО (11 тестов)
│   ├── requirements.txt      # Зависимости Python
│   └── alembic.ini           # Конфигурация миграций Alembic
├── docker-compose.yml        # Контейнер базы данных PostgreSQL 16
├── .gitignore                # Исключения версионирования
├── КАК_УСТРОЕН_ПРОЕКТ.md     # Подробное руководство по устройству проекта простыми словами
└── README.md                 # Документация проекта и инструкция по запуску
```

---

## 🚀 Пошаговое руководство по запуску проекта

### Шаг 1. Запуск базы данных PostgreSQL

Убедитесь, что Docker Desktop запущен, и выполните в корне проекта `Project/`:

```bash
docker compose up -d
```

*Контейнер `spetsteh_postgres` будет запущен на стандартном порту `5432` с базой данных `spetsteh_db`.*

---

### Шаг 2. Подготовка виртуального окружения Python

Перейдите в каталог `backend/`:

```bash
cd backend
```

Создайте и активируйте виртуальное окружение:

**PowerShell (Windows):**
```powershell
uv venv .venv
.\.venv\Scripts\Activate.ps1
```

**Bash / Linux / macOS:**
```bash
uv venv .venv
source .venv/bin/activate
```

Установите все зависимости проекта:
```bash
uv pip install -r requirements.txt
```

Для запуска тестов установите dev-зависимости (pytest, httpx, aiosqlite):
```bash
uv pip install -r requirements-dev.txt
```

---

### Шаг 3. Настройка переменных окружения

В папке `backend/` проверьте наличие файла `.env`. При первом запуске скопируйте его из шаблона `.env.example`:

```bash
cp .env.example .env
```

Содержимое `.env` (пример):
```env
PROJECT_NAME="СпецТехАренда"
API_V1_STR="/api/v1"
# Обязательно! Сгенерируйте ключ:
# python -c "import secrets; print(secrets.token_urlsafe(64))"
SECRET_KEY="<ваш-сгенерированный-ключ-минимум-32-символа>"
ACCESS_TOKEN_EXPIRE_MINUTES=60
REFRESH_TOKEN_EXPIRE_DAYS=7
DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/spetsteh_db"
RATE_LIMIT_ENABLED=true
# Доверять X-Forwarded-For только за доверенным reverse-proxy
RATE_LIMIT_TRUST_PROXY=false
```

> ⚠️ `SECRET_KEY` обязателен: без него приложение не запустится. Не коммитьте реальный ключ в git — файл `.env` уже добавлен в `.gitignore`.

---

### Шаг 4. Применение миграций базы данных (Alembic)

Накатите актуальную схему данных (таблицы пользователей, категорий, спецтехники, заказов, позиций, счетов и ENUM-типов):

```bash
alembic upgrade head
```

---

### Шаг 5. Наполнение базы демонстрационными данными (Seeding)

Для быстрой демонстрации работы заполните базу готовыми тестовыми пользователями и парком спецтехники с фотографиями и тарифами:

```bash
# 1. Создание демонстрационных пользователей всех ролей
python seed_users.py

# 2. Создание категорий и наполнение парка техники (экскаваторы, краны, погрузчики, вышки)
python seed_equipment.py
```

---

### Шаг 6. Запуск веб-сервера разработки (FastAPI / Uvicorn)

Запустите сервер приложения:

```bash
uvicorn app.main:app --reload --port 8000
```

Сервер начнет слушать входящие подключения по адресу: **`http://localhost:8000`**

---

## 🌐 Доступные веб-страницы и маршруты

После запуска в браузере доступны следующие интерактивные страницы:

| URL | Назначение | Описание интерфейса |
|---|---|---|
| **[http://localhost:8000/](http://localhost:8000/)** | **Витрина каталога** | High-Density Marketplace: карточки техники, галереи с hover-scrubbing фото, фасетная фильтрация (трал/самоход, цены, экипаж), модальное окно расчёта сметы и оформления бронирования |
| **[http://localhost:8000/catalog](http://localhost:8000/catalog)** | **Каталог спецтехники** | Прямая ссылка на каталог техники |
| **[http://localhost:8000/login](http://localhost:8000/login)** | **Вход в систему** | Страница авторизации с кнопками быстрого демо-входа за Администратора, Диспетчера и Клиентов |
| **[http://localhost:8000/cabinet](http://localhost:8000/cabinet)** | **Личный кабинет заказчика** | Управление заказами, скачивание пакета PDF (Договор, Счёт, Акт), загрузка удостоверения машиниста, самостоятельная отмена заявки ($\ge 24$ч), реквизиты оплаты в ЗАО «Альфа-Банк» |
| **[http://localhost:8000/admin](http://localhost:8000/admin)** | **Диспетчерская парка (Fleet)** | Автоматизированное рабочее место: сводные KPI (загрузка парка, выручка Альфа-Банка, долг, очередь документов), 10-дневная шахматка занятости (Schedule Timeline), модерация удостоверений, перевод техники на ТО и обратно |
| **[http://localhost:8000/docs](http://localhost:8000/docs)** | **Swagger UI** | Интерактивная документация REST API с поддержкой авторизации через кнопку *Authorize* |
| **[http://localhost:8000/redoc](http://localhost:8000/redoc)** | **ReDoc** | Альтернативная графическая спецификация OpenAPI v3 |
| **[http://localhost:8000/api/health](http://localhost:8000/api/health)** | **Health Check** | Проверка статуса сервера и подключения к СУБД PostgreSQL |

---

## 👥 Демонстрационные учётные записи

Для удобства проверки системы скриптом `seed_users.py` созданы следующие пользователи:

| Роль | Email (Логин) | Пароль | Назначение |
|---|---|---|---|
| **Диспетчер парка (Manager)** | `manager@spetsteh.by` | `Manager123!` | Доступ к рабочему месту `/admin`: шахматка занятости, модерация документов машинистов, перевод машин на ТО, управление заказами |
| **Главный Администратор (Admin)** | `admin@spetsteh.by` | `Admin123!` | Полные права доступа ко всей системе, управление каталогом, пользователями и финансовой аналитикой |
| **Заказчик (Физлицо)** | `client@spetsteh.by` | `Client123!` | Личный кабинет `/cabinet`: создание броней, аренда техники, скачивание документов, отмена заказов |
| **Заказчик (Юрлицо)** | `company@spetsteh.by` | `Client123!` | ООО «МинскПромСтрой» (УНП: 193645821): безналичные договоры, счета-фактуры с НДС 20% в ЗАО «Альфа-Банк» |

*(На странице `/login` присутствуют кнопки быстрой подстановки этих данных в один клик)*

---

## 🧪 Запуск автоматизированного тестирования

### Pytest-набор (рекомендуется)

В каталоге `backend/`:

```bash
pytest
```

Набор включает 140+ проверок: happy-path (только корректные данные), негативные сценарии (только некорректные данные) и регрессии P0 (rate limiting, статус-машина, отмена ≥24 ч, конфликты 409, безопасное скачивание PDF).

По умолчанию тесты используют SQLite in-memory. Для проверки конкурентности на PostgreSQL:

```bash
# PowerShell
$env:TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/spetsteh_test"; pytest
```

### Сценарные сьюты (исторические)

В проекте также сохранены 5 независимых интеграционных наборов (**64 автоматических теста**), покрывающих критические бизнес-процессы.

Для запуска тестов выполните в директории `backend/`:

```powershell
# 1. Тестирование подсистемы аутентификации, JWT-токенов и RBAC (9 тестов)
python test_auth_flow.py

# 2. Тестирование каталога спецтехники, фильтров, логистики и фото (18 тестов)
python test_equipment_flow.py

# 3. Тестирование модуля бронирования, калькулятора сметы и дат (15 тестов)
python test_orders_flow.py

# 4. Тестирование юридического документооборота PDF и счетов Альфа-Банка (11 тестов)
python test_documents_and_invoices_flow.py

# 5. Тестирование диспетчерской Fleet, шахматки занятости, кабинета и ТО (11 тестов)
python test_dispatcher_and_cabinet_flow.py
```

### Запуск всех 64 тестов одной командой:

**PowerShell (Windows):**
```powershell
python test_auth_flow.py; python test_equipment_flow.py; python test_orders_flow.py; python test_documents_and_invoices_flow.py; python test_dispatcher_and_cabinet_flow.py
```

**Bash / Linux:**
```bash
python test_auth_flow.py && python test_equipment_flow.py && python test_orders_flow.py && python test_documents_and_invoices_flow.py && python test_dispatcher_and_cabinet_flow.py
```

*Критерий успешности: завершение всех сьютов с кодом `0` (100% тестов пройдены без ошибок).*
