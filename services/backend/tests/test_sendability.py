"""Scenario: отбор отправлений, подлежащих отправке (identification, SC-009)."""
import asyncio
from datetime import date, timedelta

import pytest

from app.models import Shipment
from app.sendability import DEMO_WAREHOUSE_DENIED_BARCODE, RETENTION_DAYS, check_sendability


@pytest.mark.parametrize(
    ("origin", "days_since_receipt", "expected"),
    [
        pytest.param("Досылка почты", None, True, id="forwarded"),
        pytest.param("Возврат", None, True, id="returned"),
        pytest.param("Приём", RETENTION_DAYS - 1, False, id="storage-active"),
        pytest.param("Приём", RETENTION_DAYS, True, id="storage-end-date"),
        pytest.param("Приём", RETENTION_DAYS + 1, True, id="storage-expired"),
        pytest.param("Приём", None, False, id="unknown-received-date"),
        pytest.param(None, None, False, id="unknown-origin"),
    ],
)
def test_sendability_policy(origin, days_since_receipt, expected):
    """Scenario: досылаемое/возвращаемое и принятое до и после истечения срока."""
    today = date(2026, 11, 30)
    received_on = today - timedelta(days=days_since_receipt) if days_since_receipt is not None else None
    result = check_sendability("99000011000017", origin, received_on, today=today)

    assert result.sendable is expected
    if days_since_receipt == RETENTION_DAYS - 1:
        assert result.reason == "Срок хранения ещё не истёк."
        assert result.available_from == today + timedelta(days=1)


@pytest.mark.parametrize("refusal", ["retention", "warehouse"])
def test_refusal_preserves_container(client, session_factory, refusal):
    """Scenario: Отказ кладовой / Принятое с неистёкшим сроком хранения."""
    today = date.today()
    barcode = "99000011002196" if refusal == "retention" else DEMO_WAREHOUSE_DENIED_BARCODE

    async def seed():
        async with session_factory() as session:
            session.add(Shipment(
                barcode=barcode, mail_kind="Письмо", weight_g=19, category="Заказное",
                origin_flag="Приём" if refusal == "retention" else "Возврат",
                received_on=today if refusal == "retention" else None,
            ))
            await session.commit()

    asyncio.run(seed())
    response = client.get(f"/api/shipments/{barcode}")
    assert response.status_code == 200
    shipment = response.json()
    assert shipment["data_source"] == "Тестовая БД (демо)"
    assert shipment["sendable"] is False
    expected_date = (today + timedelta(days=RETENTION_DAYS)).isoformat() if refusal == "retention" else None
    assert shipment["available_from"] == expected_date
    assert ("Срок хранения" if refusal == "retention" else "Кладовая отказала") in shipment["sendability_reason"]

    created = client.post("/api/containers", json={
        "container_kind": "ящик", "content_kind": "С рег. отправлениями",
    })
    assert created.status_code == 200
    path = f"/api/containers/{created.json()['id']}"
    before = client.get(path).json()
    result = client.post(path + "/items", json={"shipment_barcode": barcode, "weight_g": 19})
    assert result.status_code == 409
    assert result.json()["detail"] == shipment["sendability_reason"]
    assert client.get(path).json() == before
