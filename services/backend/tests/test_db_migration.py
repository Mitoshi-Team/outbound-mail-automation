"""Миграция колонок change #11 (ensure_schema_columns) — идемпотентность.

create_all не добавляет колонки к существующим таблицам: при подъёме на БД
старой схемы (docker volume) ярлыки/накладная падали бы с missing column.
"""

import asyncio

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db import ensure_schema_columns


def test_migration_adds_missing_columns_to_old_schema(tmp_path) -> None:
    """Старая БД (таблица без колонок change #11) → колонки добавлены, ШИ бэкфиллит, данные целы.

    Бэкфилл ШИ — замечание ревью PR #15: колонка barcode добавлена, у старых
    строк она была NULL → их ярлык печатался бы с «—» вместо ШИ.
    """
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'old.db'}")

    async def _setup() -> None:
        async with engine.begin() as conn:
            # Схема ДО change #11: без barcode/direction/label_printed
            await conn.execute(
                text(
                    "CREATE TABLE containers (id INTEGER PRIMARY KEY, category VARCHAR(50), "
                    "container_kind VARCHAR(50), weight_g BIGINT, status VARCHAR(30))"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO containers (category, container_kind, weight_g, status) "
                    "VALUES ('заказная', 'ящик', 1000, 'open')"
                )
            )

    asyncio.run(_setup())
    asyncio.run(ensure_schema_columns(engine))

    async def _check() -> None:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            row = (
                await session.execute(
                    text("SELECT barcode, direction, label_printed FROM containers")
                )
            ).first()
            assert row is not None
            barcode, direction, label_printed = row
            # ШИ бэкфиллит детерминированно по PK: «82» + id=1 с ведущими нулями
            assert barcode == "8200000000000001" and direction is None
            assert bool(label_printed) is False
            count = (
                await session.execute(text("SELECT COUNT(*) FROM containers"))
            ).scalar()
            assert count == 1  # существующие данные не потеряны

        # RS-012 (ревью PR #19): инвариант одной открытой группы РПО достроен
        async with engine.begin() as conn:
            def _indexes(sync_conn) -> list[tuple[str, bool]]:
                return [
                    (i["name"], i["unique"])
                    for i in inspect(sync_conn).get_indexes("containers")
                ]

            indexes = await conn.run_sync(_indexes)
        assert ("uq_one_open_rpo_group", True) in indexes, indexes

    asyncio.run(_check())
    asyncio.run(engine.dispose())


def test_migration_is_idempotent(tmp_path) -> None:
    """Повторный запуск миграции — без ошибок; дублирующихся колонок не появляется."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'idem.db'}")

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE containers (id INTEGER PRIMARY KEY)"))

    asyncio.run(_setup())
    asyncio.run(ensure_schema_columns(engine))
    asyncio.run(ensure_schema_columns(engine))  # второй прогон — колонки уже есть

    async def _columns() -> list[str]:
        async with engine.begin() as conn:
            def _names(sync_conn) -> list[str]:
                return [c["name"] for c in inspect(sync_conn).get_columns("containers")]

            return await conn.run_sync(_names)

    names = asyncio.run(_columns())
    assert len(names) == len(set(names)), f"дубли колонок: {names}"
    asyncio.run(engine.dispose())
