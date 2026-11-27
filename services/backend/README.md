# Backend — API рабочего места оператора

REST API для обработки исходящей почты: данные отправлений, ёмкости, документы. **FastAPI + SQLAlchemy (async) + PostgreSQL**, управление зависимостями — `uv`.

## Состав

| Модуль | Способность | Эндпоинты |
| --- | --- | --- |
| `app/routers/shipments.py` | Идентификация и проверка | `GET /api/shipments/{barcode}` (данные по ШИ, 404 если не найдено), `GET /api/shipments` (список) |
| `app/routers/containers.py` | Формирование ёмкостей | CRUD ёмкостей, `POST /{id}/items` (вложение с проверкой лимита массы, BR-003), `POST /{id}/close` |
| `app/routers/documents.py` | Документы и вывоз | `GET /api/documents`, `POST /containers/{id}/label` (генерация PDF — заглушка, следующий change) |
| `app/main.py` | — | `GET /health`, подключение роутеров, Swagger |

Остальное: `app/models.py` — таблицы Shipment / Container / ContainerItem; `app/seed.py` — при пустой БД загружает тестовую базу заказчика из CSV (11 422 вымышленных отправления); `app/config.py` — настройки (pydantic-settings).

При старте приложение создаёт таблицы и грузит тестовую БД; отсутствие PostgreSQL **не роняет старт** (каркас работает без БД).

## Конфигурация

Переменные окружения (приоритет) либо файл `services/backend/.env` (в git не входит):

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@db:5432/outbound` | Подключение к PostgreSQL (дефолт рассчитан на docker compose, где БД — хост `db`) |
| `TEST_DB_CSV` | `/data/test-db.csv` | Путь к CSV для заполнения пустой БД. Compose использует `reference/demo-db-outgoing-shipments.csv` и монтирует его как `/data/demo-db.csv`. |

## Локальный запуск

Полностью в Docker поднимается из корня репозитория (`docker compose up`, см. корневой README). Для разработки с горячими правками создайте отдельную пустую демо-БД; старую не сбрасывайте. Пример с настройками Compose по умолчанию:

```bash
# 1. PostgreSQL: либо из корня репозитория, либо любым способом
docker compose up -d db        # из корня репозитория; увидит БД на localhost:5432
docker compose exec db createdb -U postgres outbound_mask25

# 2. Зависимости и запуск
cd services/backend
uv sync
export DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/outbound_mask25"
export TEST_DB_CSV="/абсолютный/путь/до/reference/demo-db-outgoing-shipments.csv"
uv run uvicorn app.main:app --reload
```

- API: http://localhost:8000 , Swagger: http://localhost:8000/docs
- Без доступного `TEST_DB_CSV` сервис заработает, но новые демо-отправления не загрузятся. Полный исходный CSV содержит прежние ШИ и не подходит для проверки новых демо-этикеток.

## Тесты

```bash
cd services/backend
uv run pytest
```

Пока покрытие каркасное (`tests/test_health.py`); тесты не требуют запущенной БД.

Нужно: Python 3.13+ (см. `.python-version`) и [uv](https://docs.astral.sh/uv/).
