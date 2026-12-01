"""Сид демо-данных свежей БД (issue #12, DoD): отправления + ёмкости.

RT-009: SQLite в памяти, без внешних сервисов. Идемпотентность — RS-012:
повторный сид не удваивает данные.
"""

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import Base, Container, ContainerItem, Shipment
from app.reference import KIND_MAX_WEIGHT_G
from app.routers.containers import generate_container_barcode
from app.seed import DEMO_CONTAINERS, load_demo_containers_if_empty, load_test_db_if_empty

# Демо-CSV лежит в корне репозитория (pytest запускается из services/backend)
DEMO_CSV = str(Path(__file__).parents[3] / "reference" / "demo-db-outgoing-shipments.csv")


@pytest.fixture()
async def session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        await engine.dispose()


async def test_demo_containers_seeded_in_empty_db(session_factory) -> None:
    """Пустая БД → созданы демо-ёмкости: открытые, с ШИ и справочным лимитом."""
    async with session_factory() as session:
        created = await load_demo_containers_if_empty(session)

    assert created == len(DEMO_CONTAINERS)
    async with session_factory() as session:
        containers = (await session.scalars(select(Container).order_by(Container.id))).all()

    assert len(containers) == len(DEMO_CONTAINERS)
    for container, spec in zip(containers, DEMO_CONTAINERS, strict=True):
        assert container.status == "open"
        assert container.container_kind == spec["container_kind"]
        assert container.direction == spec["direction"]
        assert container.barcode == generate_container_barcode(container.id)
        assert container.max_weight_g == KIND_MAX_WEIGHT_G[spec["container_kind"]]
        # Все реквизиты заполнены (правка инженера: нет пустых «модель и прочее»)
        assert container.content_kind == spec["content_kind"]
        assert container.tara_model == spec["tara_model"]
        assert container.tara_number == spec["tara_number"]
        assert container.seal_number == spec["seal_number"]
        assert container.tara_weight_g == spec["tara_weight_g"]
        # Вложения в сид не входят: оператор вкладывает сам (SC-001)
        items = await session.scalar(select(func.count()).select_from(ContainerItem))
        assert items == 0


async def test_demo_containers_seed_is_idempotent(session_factory) -> None:
    """Повторный сид (рестарт бэкенда) не создаёт дубли (RS-012)."""
    async with session_factory() as session:
        assert await load_demo_containers_if_empty(session) == len(DEMO_CONTAINERS)

    async with session_factory() as session:
        assert await load_demo_containers_if_empty(session) == 0

    async with session_factory() as session:
        total = await session.scalar(select(func.count()).select_from(Container))
    assert total == len(DEMO_CONTAINERS)


async def test_shipment_seed_unchanged_with_demo_containers(session_factory) -> None:
    """Отправления и ёмкости сеются независимо; повторный вызов обоих — без дублей."""
    async with session_factory() as session:
        await load_test_db_if_empty(session, DEMO_CSV)
        await load_demo_containers_if_empty(session)

        await load_test_db_if_empty(session, DEMO_CSV)
        await load_demo_containers_if_empty(session)

        shipments = await session.scalar(select(func.count()).select_from(Shipment))
        containers = await session.scalar(select(func.count()).select_from(Container))

    assert shipments == 10
    assert containers == len(DEMO_CONTAINERS)
