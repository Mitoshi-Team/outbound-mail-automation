"""Интеграционные тесты (RT-010): реальный PostgreSQL, отдельный маркер и шаг прогона.

Запуск: `uv run pytest -m integration` — БД берётся из INTEGRATION_DATABASE_URL
(по умолчанию docker compose db на localhost:5432). Недоступен PostgreSQL —
тесты честно пропускаются (RP-002), unit-набор от них не зависит.
"""

import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import Base

TEST_DB_NAME = "outbound_integration_test"


@pytest.fixture()
async def pg_session_factory():
    """Изолированная БД в PostgreSQL стенда: создаётся на тест, удаляется после.

    Стендовые данные не затрагиваются — тесты работают в своей базе
    (ревью PR #19: воспроизведение гонки возможно только на PostgreSQL,
    SQLite не блокирует чтение). Один event loop на весь тест (pytest-asyncio):
    пул соединений привязан к циклу и не переезжает между asyncio.run.
    """
    admin_url = os.environ.get(
        "INTEGRATION_DATABASE_URL",
        "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres",
    )
    test_url = admin_url.rsplit("/", 1)[0] + f"/{TEST_DB_NAME}"
    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")

    async def _reset() -> None:
        async with admin_engine.begin() as conn:
            await conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB_NAME} WITH (FORCE)"))
            await conn.execute(text(f"CREATE DATABASE {TEST_DB_NAME}"))

    try:
        await _reset()
    except Exception:  # noqa: BLE001 — PostgreSQL не поднят, прогоняли только unit-набор
        await admin_engine.dispose()
        pytest.skip("PostgreSQL недоступен — интеграционные тесты пропущены")

    test_engine = create_async_engine(test_url)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        yield async_sessionmaker(test_engine, expire_on_commit=False)
    finally:
        await test_engine.dispose()
        async with admin_engine.begin() as conn:
            await conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB_NAME} WITH (FORCE)"))
        await admin_engine.dispose()
