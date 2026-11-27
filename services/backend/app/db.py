from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings

engine = create_async_engine(get_settings().database_url, echo=False)
session_factory = async_sessionmaker(engine, expire_on_commit=False)

# create_all не добавляет колонки к уже существующим таблицам; alembic для
# прототипа избыточен (RS-003) — колонки change #11 добавляем идемпотентно.
# Формат: (таблица, колонка, DDL-тип). SQL пишем только из этих констант —
# без интерполяции пользовательского ввода (RSec-004).
_COLUMNS_TO_ADD: list[tuple[str, str, str]] = [
    ("containers", "barcode", "VARCHAR(16)"),
    ("containers", "direction", "VARCHAR(255)"),
    ("containers", "label_printed", "BOOLEAN NOT NULL DEFAULT FALSE"),
    # Реквизиты ёмкости change #10 (спека containers, «Реквизиты ёмкости»)
    ("containers", "content_kind", "VARCHAR(50)"),
    ("containers", "tara_weight_g", "BIGINT NOT NULL DEFAULT 0"),
]


async def ensure_schema_columns(target_engine: AsyncEngine) -> None:
    """Идемпотентная добавка новых колонок к существующим таблицам + бэкфилл ШИ ёмкостей."""
    from app.routers.containers import generate_container_barcode

    async with target_engine.begin() as conn:

        def _existing(sync_conn) -> dict[str, set[str]]:
            inspector = inspect(sync_conn)
            return {
                table: {c["name"] for c in inspector.get_columns(table)}
                for table, _, _ in _COLUMNS_TO_ADD
                if table in inspector.get_table_names()
            }

        existing = await conn.run_sync(_existing)
        for table, column, ddl in _COLUMNS_TO_ADD:
            if column not in existing.get(table, set()):
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))

        # Бэкфилл ШИ существующих ёмкостей: у строк до миграции barcode IS NULL —
        # их ярлык печатался бы с «—» вместо ШИ (замечание ревью PR #15). ШИ
        # детерминирован по PK, поэтому бэкфилл идемпотентен (RS-012): повторный
        # прогон не меняет уже заполненные значения (WHERE barcode IS NULL).
        # Ленивый импорт: routers импортируют этот модуль (get_session) —
        # импорт на уровне модуля дал бы цикл db -> routers -> db.
        if "containers" in existing:
            ids = (
                await conn.execute(text("SELECT id FROM containers WHERE barcode IS NULL"))
            ).scalars().all()
            for container_id in ids:
                await conn.execute(
                    text("UPDATE containers SET barcode = :bc WHERE id = :id"),
                    {"bc": generate_container_barcode(container_id), "id": container_id},
                )

            # RS-012: инвариант «открытая группа РПО одна» — достраиваем индекс
            # для БД, поднятых до change #10 (create_all индексы не достраивает).
            # Колонки предиката есть в любой реальной схеме; вырожденные тестовые
            # схемы пропускаем. SQL из констант, без пользовательского ввода (RSec-004).
            if {"container_kind", "status"} <= existing.get("containers", set()):
                await conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS uq_one_open_rpo_group "
                        "ON containers (container_kind) "
                        "WHERE container_kind = 'группа РПО' AND status = 'open'"
                    )
                )


async def get_session() -> AsyncSession:
    """FastAPI-зависимость: сессия БД на время запроса."""
    async with session_factory() as session:
        yield session
