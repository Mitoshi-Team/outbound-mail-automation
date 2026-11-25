"""Формирование ёмкостей: вложение и лимит массы.

Спека: openspec/specs/containers/spec.md (Requirements «Лимиты ёмкости по массе»,
«Реквизиты ёмкости»), сценарий SC-005, правило BR-003.
"""

from fastapi.testclient import TestClient

CONTAINER_KIND_BOX = "ящик"
BOX_MAX_WEIGHT_G = 10_000  # BR-003: ящик/коробка — 10 кг


def create_container(client: TestClient, max_weight_g: int | None = BOX_MAX_WEIGHT_G) -> int:
    res = client.post(
        "/api/containers",
        json={
            "category": "заказная",
            "container_kind": CONTAINER_KIND_BOX,
            "max_weight_g": max_weight_g,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_add_item_within_limit_recalculates_weight(client: TestClient) -> None:
    """Scenario: Лимит не превышен — вложение принято, вес ёмкости пересчитан."""
    container_id = create_container(client)

    res = client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 4_000},
    )
    assert res.status_code == 200, res.text
    assert res.json()["weight_g"] == 4_000

    res = client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000002", "weight_g": 3_000},
    )
    assert res.status_code == 200, res.text

    container = client.get(f"/api/containers/{container_id}").json()
    assert container["weight_g"] == 7_000
    assert [i["barcode"] for i in container["items"]] == [
        "IN261116000001",
        "IN261116000002",
    ]


def test_add_item_over_limit_returns_409_with_reason(client: TestClient) -> None:
    """Scenario: Лимит превышен (SC-005) — 409 с понятной причиной для оператора."""
    container_id = create_container(client)
    client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 9_000},
    )

    res = client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000002", "weight_g": 2_000},
    )

    assert res.status_code == 409
    detail = res.json()["detail"]
    assert "Переполнение" in detail
    assert str(BOX_MAX_WEIGHT_G) in detail  # оператор видит лимит, а не молчаливый отказ

    # Отклонённое вложение не изменило состав и вес (RT-008: состояние не «протекло»)
    container = client.get(f"/api/containers/{container_id}").json()
    assert container["weight_g"] == 9_000
    assert len(container["items"]) == 1


def test_add_item_exactly_at_limit_accepted(client: TestClient) -> None:
    """Граничный случай BR-003 (RT-008): вес ровно на лимите — вложение разрешено."""
    container_id = create_container(client)

    res = client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": BOX_MAX_WEIGHT_G},
    )

    assert res.status_code == 200, res.text
    assert res.json()["weight_g"] == BOX_MAX_WEIGHT_G


def test_add_item_to_closed_container_rejected(client: TestClient) -> None:
    """Закрытая ёмкость не принимает отправления (DoD issue #9): 409 после /close."""
    container_id = create_container(client)
    client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 1_000},
    )

    res = client.post(f"/api/containers/{container_id}/close")
    assert res.status_code == 200, res.text
    assert client.get(f"/api/containers/{container_id}").json()["status"] == "closed"

    res = client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000002", "weight_g": 1_000},
    )
    assert res.status_code == 409
    assert "закрыта" in res.json()["detail"].lower()


def test_add_item_to_missing_container_returns_404(client: TestClient) -> None:
    """Граничный случай (RT-008): вложение в несуществующую ёмкость — 404, не 500."""
    res = client.post(
        "/api/containers/999999/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 100},
    )
    assert res.status_code == 404
