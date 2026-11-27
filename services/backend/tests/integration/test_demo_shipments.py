import re
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import Shipment
from app.routers.shipments import get_shipment
from app.seed import load_test_db_if_empty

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
        assert oversize.oversize is True
