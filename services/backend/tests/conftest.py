"""Общие фикстуры: TestClient с изолированной SQLite во временном файле (aiosqlite).

PostgreSQL в unit-тестах не используем (RT-009); lifespan не стартует,
т.к. TestClient создаётся без контекстного менеджера.
"""

import asyncio
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import get_session, register_sqlite_casefold
from app.main import app
from app.routers.dispatch_plan import seed_dispatch_plan
from app.models import Base


@pytest.fixture()
def session_factory(tmp_path) -> Iterator[async_sessionmaker[AsyncSession]]:
    """Чистая SQLite на каждый тест; фабрика сессий — для сидов данных в тестах."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    register_sqlite_casefold(engine)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def create_schema() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with factory() as session:
            await seed_dispatch_plan(session)

    asyncio.run(create_schema())
    try:
        yield factory
    finally:
        asyncio.run(engine.dispose())


@pytest.fixture()
def client(session_factory) -> Iterator[TestClient]:
    """TestClient с подменённой зависимостью get_session на тестовую БД."""

    async def override_session():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
