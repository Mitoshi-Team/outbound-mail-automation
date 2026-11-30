import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.db import ensure_schema_columns
from app.models import Shipment
from app.routers.shipments import get_shipment
from app.seed import load_test_db_if_empty
from app.sendability import RETENTION_DAYS

DEMO_CSV = Path(__file__).resolve().parents[4] / "reference" / "demo-db-outgoing-shipments.csv"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_demo_shipments_match_new_barcode_formats(pg_session_factory):
    """SC-001, SC-004, SC-010: оба формата находятся, включая негабарит."""

    async with pg_session_factory() as session:
        assert await load_test_db_if_empty(session, str(DEMO_CSV)) == 10
        barcodes = (await session.scalars(select(Shipment.barcode))).all()
        assert all(re.fullmatch(r"[0-9]{14}|[A-Z]{2}[0-9]{9}[A-Z]{2}", barcode) for barcode in barcodes)

        for barcode, flow in [
            ("99000011000017", "Возврат"),
            ("RR123456785RU", "Досылка почты"),
            ("99000011002196", "Приём"),
        ]:
            shipment = await get_shipment(barcode, session)
            assert shipment.origin_flag == flow

        oversize = await get_shipment("99000011009997", session)
        assert oversize.oversize and oversize.sendable
        recent = await get_shipment("99000011002196", session)
        assert not recent.sendable and recent.available_from is not None
        denied = await get_shipment("99000011000055", session)
        assert not denied.sendable and denied.available_from is None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_migration_persists_demo_retention_dates(pg_session_factory):
    """Scenario: дата отправки у принятого с неистёкшим сроком сохраняется после рестарта."""
    engine = pg_session_factory.kw["bind"]
    async with engine.begin() as conn:
        await conn.execute(text("ALTER TABLE shipments DROP COLUMN received_on"))
        await conn.execute(text(
            "INSERT INTO shipments (barcode, mail_kind, weight_g, origin_flag) VALUES "
            "('99000011002196', 'Курьер онлайн', 19, 'Приём'), "
            "('99000011009997', 'Посылка', 502000, 'Приём')"
        ))
    result = await ensure_schema_columns(engine)
    assert "shipments.received_on" in result.added_columns
    async with pg_session_factory() as session:
        recent = await get_shipment("99000011002196", session)
        assert recent.available_from == date.today() + timedelta(days=RETENTION_DAYS)
        assert (await get_shipment("99000011009997", session)).sendable
        row = await session.get(Shipment, "99000011002196")
        row.received_on = date(2026, 1, 1)
        await session.commit()
    await ensure_schema_columns(engine)
    async with pg_session_factory() as session:
        assert (await session.get(Shipment, "99000011002196")).received_on == date(2026, 1, 1)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_restart_keeps_new_shipment_with_unknown_receipt_blocked(pg_session_factory):
    """Scenario: Дата приёма неизвестна, в том числе после перезапуска."""
    engine = pg_session_factory.kw["bind"]
    await ensure_schema_columns(engine)
    barcode = "99000011002189"
    async with pg_session_factory() as session:
        session.add(Shipment(barcode=barcode, mail_kind="Письмо", weight_g=19, origin_flag="Приём"))
        await session.commit()
        before = await get_shipment(barcode, session)
        assert not before.sendable
        assert before.sendability_reason == "Дата приёма неизвестна. Уточните срок хранения в кладовой."
        assert before.available_from is None

    await ensure_schema_columns(engine)
    async with pg_session_factory() as session:
        row = await session.get(Shipment, barcode)
        assert row.received_on is None
        assert await get_shipment(barcode, session) == before
