"""Поиск отправления по ШИ (спека: openspec/specs/identification, Requirement 1).

Регрессионный тест (RT-004): ранее GET /api/shipments/{barcode} падал с 500 —
ShipmentOut.model_validate(ORM-объект) без поля status.
"""

import asyncio

from fastapi.testclient import TestClient

from app.models import Shipment


def test_get_shipment_found_returns_data_and_status(client: TestClient, session_factory) -> None:
    """Scenario: Отправление найдено в источнике — данные + статус «найдено»."""

    async def seed() -> None:
        async with session_factory() as session:
            session.add(
                Shipment(
                    barcode="IN261116000001",
                    mail_kind="Письмо",
                    weight_g=19,
                    short_name="П/Ц",
                    category="С объявленной ценностью",
                    delivery_method="Наземный",
                    origin_flag="Возврат",
                )
            )
            await session.commit()

    asyncio.run(seed())

    res = client.get("/api/shipments/IN261116000001")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["barcode"] == "IN261116000001"
    assert body["mail_kind"] == "Письмо"
    assert body["weight_g"] == 19
    assert body["status"] == "найдено"


def test_get_shipment_not_found_returns_404(client: TestClient) -> None:
    """Scenario: Отправление не найдено — понятная 404, отправление не теряется в ёмкости."""
    res = client.get("/api/shipments/NO_SUCH_BARCODE")
    assert res.status_code == 404
    assert "не найдено" in res.json()["detail"]
