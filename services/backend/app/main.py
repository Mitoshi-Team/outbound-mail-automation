import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.db import engine, ensure_schema_columns, schema_state, session_factory
from app.models import Base
from app.routers import containers, dispatch_plan, documents, shipments
from app.seed import load_demo_containers_if_empty, load_test_db_if_empty

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Каркас должен подниматься и без PostgreSQL (pytest, фронтенд-dev) — поэтому ошибки БД не роняют старт
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        migration = await ensure_schema_columns(engine)
        if migration.added_columns:
            logger.info("Миграция: добавлены колонки %s", ", ".join(migration.added_columns))
        if migration.merged_rpo_duplicates:
            # Ревью PR #19: дубли групп РПО в старой БД разбираются миграцией
            logger.warning(
                "Миграция: разобрано дублей открытых групп РПО: %d (вложения перенесены)",
                migration.merged_rpo_duplicates,
            )
        async with session_factory() as session:
            await dispatch_plan.seed_dispatch_plan(session)
            loaded = await load_test_db_if_empty(session, get_settings().test_db_csv)
            if loaded:
                logger.info("Тестовая БД загружена: %d отправлений", loaded)
            # Демо-ёмкости — тот же автоматический сид свежей БД (issue #12, DoD):
            # стенд открывается с готовыми открытыми целями для вложения
            demo_containers = await load_demo_containers_if_empty(session)
            if demo_containers:
                logger.info("Демо-ёмкостей создано: %d", demo_containers)
    except Exception as exc:  # noqa: BLE001 — каркас живёт без БД, её отсутствие не ошибка запуска
        # Ревью PR #19: сбой миграции больше не молчаливый — схема помечается
        # неготовой, /health сигналит (schema=not_ready)
        schema_state["state"] = "not_ready"
        schema_state["error"] = str(exc)
        logger.error("Миграция схемы не выполнена — схема не готова: %s", exc)
    yield


app = FastAPI(
    title="Outbound Mail Automation API",
    description=(
        "API рабочего места оператора исходящей почты. "
        + get_settings().synthetic_data_notice
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(dispatch_plan.router)
app.include_router(shipments.router)
app.include_router(containers.router)
app.include_router(documents.router)


@app.get("/health")
@app.get("/api/health")
async def health() -> dict:
    # Сигнал неготовности схемы (ревью PR #19): сервис жив, но миграция не
    # прошла — эксплуатация видит это без копания в логах.
    # /api/health — тот же сигнал через прокси фронта (nginx /api → backend,
    # issue #12): ошибка на стыке модулей → баннер с причиной, а не белый экран
    return {
        "status": "ok",
        "service": "backend",
        "schema": schema_state["state"],  # unknown / ready / not_ready
    }
