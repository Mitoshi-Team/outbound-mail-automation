import pytest
from sqlalchemy import text

from app.db import ensure_schema_columns
from app.routers.dispatch_plan import demo_index


@pytest.mark.integration
@pytest.mark.asyncio
async def test_backfill_survives_repeated_postgresql_migration(pg_session_factory):
    engine = pg_session_factory.kw["bind"]
    async with engine.begin() as conn:
        await conn.execute(text("ALTER TABLE shipments DROP COLUMN destination_index"))
        await conn.execute(text(
            "INSERT INTO shipments (barcode, mail_kind, weight_g) VALUES "
            "('99000011000017', 'Письмо', 19), ('99000011000024', 'Письмо', 15)"
        ))
        await conn.execute(text(
            "INSERT INTO containers (container_kind, direction, weight_g, tara_weight_g, status, label_printed) "
            "VALUES ('ящик', 'Прежний маршрут', 19, 0, 'open', false)"
        ))
    migration = await ensure_schema_columns(engine)
    assert "shipments.destination_index" in migration.added_columns
    async with engine.begin() as conn:
        await conn.execute(text(
            "UPDATE shipments SET destination_index = '001234' WHERE barcode = '99000011000024'"
        ))
    assert (await ensure_schema_columns(engine)).added_columns == []
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT barcode, destination_index FROM shipments"))).all()
        assert dict(rows) == {"99000011000017": demo_index("99000011000017"), "99000011000024": "001234"}
        row = (await conn.execute(text(
            "SELECT direction, destination_index, delivery_method FROM containers"
        ))).one()
        assert tuple(row) == ("Прежний маршрут", None, None)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_postgresql_replaces_legacy_group_index(pg_session_factory):
    from sqlalchemy.exc import IntegrityError

    engine = pg_session_factory.kw["bind"]
    async with engine.begin() as conn:
        await conn.execute(text("DROP INDEX uq_open_rpo_group_per_direction"))
        await conn.execute(text(
            "CREATE UNIQUE INDEX uq_one_open_rpo_group ON containers (container_kind) "
            "WHERE container_kind = 'группа РПО' AND status = 'open'"
        ))
    insert_group = text(
        "INSERT INTO containers (container_kind, direction, weight_g, tara_weight_g, status, label_printed) "
        "VALUES ('группа РПО', :direction, 0, 0, 'open', false)"
    )
    async with engine.begin() as conn:
        await conn.execute(insert_group, {"direction": "Москва 101000"})
    await ensure_schema_columns(engine)
    async with engine.begin() as conn:
        await conn.execute(insert_group, {"direction": "Санкт-Петербург 190000"})
    with pytest.raises(IntegrityError):
        async with engine.begin() as conn:
            await conn.execute(insert_group, {"direction": "Москва 101000"})
    await ensure_schema_columns(engine)
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM containers")) == 2
