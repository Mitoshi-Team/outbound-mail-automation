"""SC-001: найденная ORM-запись преобразуется в полную карточку оператора."""
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.db import get_session
from app.main import app
from app.routers.dispatch_plan import demo_index
from app.models import Shipment


def test_sc001_found_shipment_returns_registration_fields():
    shipment = Shipment(
        barcode="IN261116000001",
        mail_kind="Письмо",
        weight_g=19,
        short_name="П/Ц",
        category="С объявленной ценностью",
        delivery_method="Наземный",
        origin_flag="Возврат",
    )
    session = AsyncMock()
    session.get.return_value = shipment
    app.dependency_overrides[get_session] = lambda: session
    try:
        response = TestClient(app).get(f"/api/shipments/{shipment.barcode}")
    finally:
        app.dependency_overrides.pop(get_session)
    session.get.assert_awaited_once_with(Shipment, shipment.barcode)
    assert response.status_code == 200
    assert response.json() == {
        **{field: getattr(shipment, field) for field in Shipment.__table__.columns.keys() if field != "received_on"},
        # BR-004: флаг негабарита — вычисляется на бэкенде (19 г << 500 кг)
        "destination_index": demo_index(shipment.barcode),
        "oversize": False,
        "status": "найдено",
        "data_source": "Тестовая БД (демо)",
        "sendable": True,
        "sendability_reason": None,
        "available_from": None,
    }
