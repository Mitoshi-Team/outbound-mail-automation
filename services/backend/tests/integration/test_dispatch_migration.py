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
