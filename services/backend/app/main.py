import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.db import engine, ensure_schema_columns, session_factory
from app.models import Base
from app.routers import containers, documents, shipments
from app.seed import load_test_db_if_empty

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Каркас должен подниматься и без PostgreSQL (pytest, фронтенд-dev) — поэтому ошибки БД не роняют старт
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await ensure_schema_columns(engine)
        async with session_factory() as session:
            loaded = await load_test_db_if_empty(session, get_settings().test_db_csv)
            if loaded:
                logger.info("Тестовая БД загружена: %d отправлений", loaded)
    except Exception as exc:  # noqa: BLE001 — каркас живёт без БД, её отсутствие не ошибка запуска
        logger.warning("БД недоступна при старте: %s", exc)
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

app.include_router(shipments.router)
app.include_router(containers.router)
app.include_router(documents.router)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "backend"}
