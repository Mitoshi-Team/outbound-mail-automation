from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import Date, MetaData, Table, bindparam, event, inspect, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.sendability import ACCEPTED_ORIGIN, DEMO_RECENT_ACCEPTANCE_BARCODE, demo_received_on

engine = create_async_engine(get_settings().database_url, echo=False)
session_factory = async_sessionmaker(engine, expire_on_commit=False)


def register_sqlite_casefold(target_engine: AsyncEngine) -> None:
    """Unicode casefold для SQL-поиска в SQLite; PostgreSQL использует lower().

    Встроенный SQLite lower() меняет только ASCII, поэтому без этой функции
    регрессия поиска «москва» → «Москва» не проверяла бы реальное поведение.
    """
    if target_engine.dialect.name != "sqlite":
        return

    def _casefold(value: str | None) -> str | None:
        return value.casefold() if value is not None else None

    @event.listens_for(target_engine.sync_engine, "connect")
    def _connect(dbapi_connection, _connection_record) -> None:
        dbapi_connection.create_function("casefold", 1, _casefold, deterministic=True)


register_sqlite_casefold(engine)

# Состояние схемы БД — сигнал для эксплуатации (ревью PR #19: миграция молча
# падала на дублях, /health продолжал отвечать ok, схема оставалась старой).
# unknown — миграция ещё не выполнялась (модуль импортирован без старта);
# ready — миграция прошла; not_ready — миграция не удалась, сервис работает,
# но схему нельзя считать актуальной.
schema_state: dict[str, str | None] = {"state": "unknown", "error": None}


@dataclass
class SchemaMigrationResult:
    """Итог миграции: добавленные колонки, разобранные дубли, состояние индекса."""

    added_columns: list[str] = field(default_factory=list)
    merged_rpo_duplicates: int = 0
    index_ready: bool = False


# create_all не добавляет колонки к уже существующим таблицам; alembic для
# прототипа избыточен (RS-003) — колонки change #11/#10 добавляем идемпотентно.
# Формат: (таблица, колонка, DDL-тип). SQL пишем только из этих констант —
# без интерполяции пользовательского ввода (RSec-004).
_COLUMNS_TO_ADD: list[tuple[str, str, str]] = [
    ("containers", "barcode", "VARCHAR(16)"),
    ("containers", "destination_index", "VARCHAR(6)"),
    ("containers", "delivery_method", "VARCHAR(50)"),
    ("shipments", "destination_index", "VARCHAR(6)"),
    ("shipments", "received_on", "DATE"),
    ("containers", "direction", "VARCHAR(255)"),
    ("containers", "label_printed", "BOOLEAN NOT NULL DEFAULT FALSE"),
    # Реквизиты ёмкости change #10 (спека containers, «Реквизиты ёмкости»)
    ("containers", "content_kind", "VARCHAR(50)"),
    ("containers", "tara_weight_g", "BIGINT NOT NULL DEFAULT 0"),
    # Дата формирования ярлыка (ревью PR #29, P2): фиксируется первой печатью
    ("containers", "label_formed_at", "TIMESTAMP"),
    # Дата ф.16 отдельна от ярлыка. Бэкфилла нет: прошлые печати ф.16 не фиксировались.
    ("containers", "f16_formed_at", "TIMESTAMP"),
    ("containers", "dispatched_at", "TIMESTAMP"),
    ("outgoing_invoices", "dispatched_at", "TIMESTAMP"),
]


async def ensure_schema_columns(target_engine: AsyncEngine) -> SchemaMigrationResult:
    """Идемпотентная миграция: новые колонки, бэкфилл ШИ, разбор дублей групп
    РПО и уникальный индекс инварианта (RS-012)."""
    from app.models import OutgoingInvoice
    from app.routers.containers import generate_container_barcode
    from app.routers.dispatch_plan import demo_index

    result = SchemaMigrationResult()
    async with target_engine.begin() as conn:

        def _existing(sync_conn) -> tuple[dict[str, set[str]], set[str]]:
            inspector = inspect(sync_conn)
            tables = set(inspector.get_table_names())
            columns = {
                table: {c["name"] for c in inspector.get_columns(table)}
                for table, _, _ in _COLUMNS_TO_ADD
                if table in tables
            }
            return columns, tables

        existing, all_tables = await conn.run_sync(_existing)

        # Issue #32: накладные раньше не сохранялись, поэтому история создаётся
        # пустой. Снимки прошлых печатей восстановить невозможно — бэкфилл был бы
        # фиктивным; существующие ёмкости и вложения не изменяются.
        if "outgoing_invoices" not in all_tables:
            def _create_invoice_history(sync_conn) -> None:
                OutgoingInvoice.__table__.create(sync_conn, checkfirst=True)

            await conn.run_sync(_create_invoice_history)
            all_tables.add("outgoing_invoices")

        for table, column, ddl in _COLUMNS_TO_ADD:
            # Миграция патчит только существующие таблицы — новые создаёт create_all
            if table in existing and column not in existing[table]:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                result.added_columns.append(f"{table}.{column}")

        if "shipments" in existing:
            barcodes = (await conn.execute(text(
                "SELECT barcode FROM shipments WHERE destination_index IS NULL"
            ))).scalars().all()
            if barcodes:
                await conn.execute(text(
                    "UPDATE shipments SET destination_index = :destination "
                    "WHERE barcode = :barcode AND destination_index IS NULL"
                ), [{"barcode": barcode, "destination": demo_index(barcode)} for barcode in barcodes])

        # Бэкфилл только при добавлении колонки. Поздние записи без даты остаются заблокированными.
        if "shipments.received_on" in result.added_columns and "origin_flag" in existing["shipments"]:
            today = date.today()
            await conn.execute(text(
                "UPDATE shipments SET received_on = CASE WHEN barcode = :recent THEN :today ELSE :expired END "
                "WHERE origin_flag = :origin AND received_on IS NULL"
            ).bindparams(bindparam("today", type_=Date()), bindparam("expired", type_=Date())), {
                "recent": DEMO_RECENT_ACCEPTANCE_BARCODE,
                "today": today,
                "expired": demo_received_on("", today),
                "origin": ACCEPTED_ORIGIN,
            })

        # Прежнее направление ёмкости не определяет исходный индекс и способ
        # однозначно. Эти поля остаются NULL до подтверждения маршрута оператором.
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

            # RS-013: колонка дат формирования ярлыка без бэкфилла оставляла бы
            # уже напечатанные ёмкости с NULL — их повторная печать показала бы
            # не дату формирования, а момент перепечатки (ревью PR #29, P2).
            # Точное время формирования неизвестно — консервативная оценка
            # «момент миграции»; идемпотентно (WHERE label_formed_at IS NULL).
            await conn.execute(
                text(
                    "UPDATE containers SET label_formed_at = CURRENT_TIMESTAMP "
                    "WHERE label_formed_at IS NULL AND label_printed"
                )
            )

            # BR-024: пустая регистрируемая ёмкость хранит category=NULL.
            # create_all не снимает NOT NULL в уже существующих таблицах.
            def _category_is_not_nullable(sync_conn) -> bool:
                columns = inspect(sync_conn).get_columns("containers")
                return any(c["name"] == "category" and not c["nullable"] for c in columns)

            if await conn.run_sync(_category_is_not_nullable):
                if target_engine.dialect.name == "postgresql":
                    await conn.execute(
                        text("ALTER TABLE containers ALTER COLUMN category DROP NOT NULL")
                    )
                elif target_engine.dialect.name == "sqlite":
                    def _rebuild_sqlite_containers(sync_conn) -> None:
                        source = Table("containers", MetaData(), autoload_with=sync_conn)
                        target = source.to_metadata(
                            MetaData(), name="containers__br024_category_nullable"
                        )
                        target.c.category.nullable = True
                        target.create(sync_conn)
                        # Имена колонок получены из отражённой схемы, не из ввода (RSec-004).
                        columns = ", ".join(source.columns.keys())
                        sync_conn.execute(
                            text(
                                f"INSERT INTO containers__br024_category_nullable ({columns}) "
                                f"SELECT {columns} FROM containers"
                            )
                        )
                        sync_conn.execute(text("DROP TABLE containers"))
                        sync_conn.execute(
                            text(
                                "ALTER TABLE containers__br024_category_nullable "
                                "RENAME TO containers"
                            )
                        )

                    await conn.run_sync(_rebuild_sqlite_containers)
                else:
                    raise RuntimeError(
                        "Миграция category=NULL поддерживается только для PostgreSQL и SQLite"
                    )

            containers_columns = existing.get("containers", set())
            if {"container_kind", "status"} <= containers_columns and "container_items" in all_tables:
                # Старый индекс разрешал лишь одну открытую группу на все маршруты.
                await conn.execute(text("DROP INDEX IF EXISTS uq_one_open_rpo_group"))
                open_rows = (await conn.execute(text(
                    "SELECT id, COALESCE(direction, '') FROM containers "
                    "WHERE container_kind = 'группа РПО' AND status = 'open' ORDER BY id"
                ))).all()
                groups: dict[str, list[int]] = {}
                for group_id, direction in open_rows:
                    groups.setdefault(direction, []).append(group_id)
                for duplicate_rows in groups.values():
                    if len(duplicate_rows) < 2:
                        continue
                    keeper_id, *extra_ids = duplicate_rows
                    placeholders = ", ".join(f":id{i}" for i in range(len(extra_ids)))
                    params = {f"id{i}": value for i, value in enumerate(extra_ids)}
                    await conn.execute(
                        text(
                            f"UPDATE container_items SET container_id = :keeper "
                            f"WHERE container_id IN ({placeholders})"
                        ),
                        {"keeper": keeper_id, **params},
                    )
                    await conn.execute(
                        text(f"DELETE FROM containers WHERE id IN ({placeholders})"),
                        params,
                    )
                    await conn.execute(
                        text(
                            "UPDATE containers SET weight_g = "
                            "(SELECT COALESCE(SUM(weight_g), 0) FROM container_items "
                            "WHERE container_id = :keeper) + tara_weight_g "
                            "WHERE id = :keeper"
                        ),
                        {"keeper": keeper_id},
                    )
                    result.merged_rpo_duplicates += len(extra_ids)

                await conn.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS uq_open_rpo_group_per_direction "
                        "ON containers ((COALESCE(direction, ''))) "
                        "WHERE container_kind = 'группа РПО' AND status = 'open'"
                    )
                )
                result.index_ready = True

    schema_state["state"] = "ready"
    schema_state["error"] = None
    return result


async def get_session() -> AsyncSession:
    """FastAPI-зависимость: сессия БД на время запроса."""
    async with session_factory() as session:
        yield session
