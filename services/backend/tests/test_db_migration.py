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
            # Схема ДО change #11: без barcode/direction/label_printed;
            # вложения (container_items) существовали с change #9
            await conn.execute(
                text(
                    "CREATE TABLE containers (id INTEGER PRIMARY KEY, category VARCHAR(50), "
                    "container_kind VARCHAR(50), weight_g BIGINT, status VARCHAR(30))"
                )
            )
            await conn.execute(
                text(
                    "CREATE TABLE container_items (id INTEGER PRIMARY KEY, "
                    "container_id BIGINT, shipment_barcode VARCHAR(14), weight_g BIGINT)"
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
                    text("SELECT barcode, direction, label_printed, dispatched_at FROM containers")
                )
            ).first()
            assert row is not None
            barcode, direction, label_printed, dispatched_at = row
            # ШИ бэкфиллит детерминированно по PK: «82» + id=1 с ведущими нулями
            assert barcode == "8200000000000001" and direction is None
            assert bool(label_printed) is False
            # change #31: старые строки НЕ помечаем вывезенными — факта вывоза нет (RS-013)
            assert dispatched_at is None
            count = (
                await session.execute(text("SELECT COUNT(*) FROM containers"))
            ).scalar()
            assert count == 1  # существующие данные не потеряны

        # RS-013: колонка даты формирования ярлыка добавлена миграцией
        async with engine.begin() as conn:
            def _names(sync_conn) -> list[str]:
                return [c["name"] for c in inspect(sync_conn).get_columns("containers")]

            column_names = await conn.run_sync(_names)
        assert "label_formed_at" in column_names
        assert "dispatched_at" in column_names

        async with engine.connect() as conn:
            definition = await conn.scalar(text(
                "SELECT sql FROM sqlite_master WHERE name = 'uq_open_rpo_group_per_direction'"
            ))
        assert "CREATE UNIQUE INDEX" in definition and "COALESCE(direction" in definition

    asyncio.run(_check())
    asyncio.run(engine.dispose())


def test_migration_backfills_label_formed_at_for_printed(tmp_path) -> None:
    """RS-013 (ревью PR #29, P2): у уже напечатанных ярлыков дата формирования
    бэкфиллится (консервативно — момент миграции); непечатанные остаются NULL."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'formed.db'}")

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "CREATE TABLE containers (id INTEGER PRIMARY KEY, "
                    "label_printed BOOLEAN NOT NULL DEFAULT FALSE)"
                )
            )
            await conn.execute(
                text("INSERT INTO containers (id, label_printed) VALUES (1, TRUE), (2, FALSE)")
            )

    asyncio.run(_setup())
    asyncio.run(ensure_schema_columns(engine))

    async def _check() -> None:
        async with engine.begin() as conn:
            rows = (
                await conn.execute(
                    text("SELECT id, label_formed_at FROM containers ORDER BY id")
                )
            ).all()
        printed_formed_at, empty_formed_at = (row[1] for row in rows)
        assert printed_formed_at is not None  # у напечатанного ярлыка дата есть
        assert empty_formed_at is None  # непечатанная ёмкость — дата появится при печати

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


def test_migration_merges_duplicate_open_rpo_groups(tmp_path) -> None:
    """Ревью PR #19 (п.2): старая БД с двумя открытыми группами РПО — раньше
    миграция падала на CREATE UNIQUE INDEX и откатывалась целиком. Теперь
    дубли разбираются без потери данных: вложения переносятся в старшую группу,
    вес пересчитывается, опустевшие дубли удаляются, индекс достраивается."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'dups.db'}")

    async def _setup() -> None:
        async with engine.begin() as conn:
            # Схема ДО change #10: без content_kind/tara_weight_g; две открытые
            # группы РПО (гонка параллельного создания до индекса)
            await conn.execute(
                text(
                    "CREATE TABLE containers (id INTEGER PRIMARY KEY, category VARCHAR(50), "
                    "container_kind VARCHAR(50), tara_model VARCHAR(100), weight_g BIGINT, "
                    "max_weight_g BIGINT, status VARCHAR(30))"
                )
            )
            await conn.execute(
                text(
                    "CREATE TABLE container_items (id INTEGER PRIMARY KEY, "
                    "container_id BIGINT, shipment_barcode VARCHAR(14), weight_g BIGINT)"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO containers (id, category, container_kind, tara_model, weight_g, "
                    "max_weight_g, status) VALUES "
                    "(1, 'сборная', 'группа РПО', 'Без тары', 1000, NULL, 'open'), "
                    "(2, 'сборная', 'группа РПО', 'Без тары', 2000, NULL, 'open')"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO container_items (container_id, shipment_barcode, weight_g) "
                    "VALUES (1, 'IN261116000001', 1000), (2, 'IN261116000002', 2000)"
                )
            )

    asyncio.run(_setup())
    result = asyncio.run(ensure_schema_columns(engine))

    assert result.merged_rpo_duplicates == 1
    assert result.index_ready is True

    async def _check() -> None:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            containers = (
                await session.execute(
                    text("SELECT id, weight_g FROM containers ORDER BY id")
                )
            ).all()
            # Дубль удалён; старшая группа — хранитель, обе вложения у неё (RT-008)
            assert containers == [(1, 3000)]  # 0 тара + 1000 + 2000 перенесённых
            items = (
                await session.execute(
                    text("SELECT container_id, shipment_barcode FROM container_items")
                )
            ).all()
            assert items == [(1, "IN261116000001"), (1, "IN261116000002")]

    asyncio.run(_check())
    asyncio.run(ensure_schema_columns(engine))  # повторный прогон — идемпотентен
    asyncio.run(engine.dispose())



def test_migration_allows_null_category_and_preserves_rows(tmp_path) -> None:
    """BR-024: старая NOT NULL категория становится nullable без потери данных."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'nullable.db'}")

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "CREATE TABLE containers ("
                    "id INTEGER PRIMARY KEY, category VARCHAR(50) NOT NULL)"
                )
            )
            await conn.execute(
                text("INSERT INTO containers (id, category) VALUES (1, 'заказная')")
            )

    asyncio.run(_setup())
    asyncio.run(ensure_schema_columns(engine))
    asyncio.run(ensure_schema_columns(engine))  # повторный запуск не перестраивает таблицу

    async def _check() -> None:
        async with engine.begin() as conn:
            def _category_nullable(sync_conn) -> bool:
                columns = inspect(sync_conn).get_columns("containers")
                return next(c["nullable"] for c in columns if c["name"] == "category")

            assert await conn.run_sync(_category_nullable) is True
            await conn.execute(
                text("INSERT INTO containers (id, category) VALUES (2, NULL)")
            )
            rows = (
                await conn.execute(text("SELECT id, category FROM containers ORDER BY id"))
            ).all()
            assert rows == [(1, "заказная"), (2, None)]

    asyncio.run(_check())
    asyncio.run(engine.dispose())
