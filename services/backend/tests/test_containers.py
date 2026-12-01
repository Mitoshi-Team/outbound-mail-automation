"""Формирование ёмкостей: вложение и лимит массы.

Спека: openspec/specs/containers/spec.md (Requirements «Лимиты ёмкости по массе»,
«Реквизиты ёмкости»), сценарий SC-005, правило BR-003.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.models import Shipment

CONTAINER_KIND_BOX = "ящик"
BOX_MAX_WEIGHT_G = 10_000  # BR-003: ящик/коробка — 10 кг


@pytest.fixture(autouse=True)
def seed_default_shipments(session_factory) -> None:
    """BR-024 вычисляет категорию по реальному составу, а не по строке из запроса."""
    async def _seed() -> None:
        async with session_factory() as session:
            session.add_all(
                [
                    Shipment(
                        origin_flag="Возврат",
                        barcode=f"IN26111600000{number}",
                        mail_kind="Письмо",
                        category="Заказное",
                        weight_g=1_000,
                    )
                    for number in (1, 2)
                ]
            )
            await session.commit()

    asyncio.run(_seed())


def create_container(client: TestClient, max_weight_g: int | None = BOX_MAX_WEIGHT_G) -> int:
    # Реквизиты заданы сразу: спека containers требует полные обязательные
    # реквизиты на закрытии (change #10) — тесты закрытия идут через них
    res = client.post(
        "/api/containers",
        json={
            "destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000",
            "container_kind": CONTAINER_KIND_BOX,
            "content_kind": "С рег. отправлениями",
            "tara_model": "П-II-01",
            "max_weight_g": max_weight_g,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


def close_container(client: TestClient, container_id: int) -> None:
    """Закрыть ёмкость (реквизиты полные — create_container их задаёт)."""
    res = client.post(f"/api/containers/{container_id}/close")
    assert res.status_code == 200, res.text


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


def test_add_same_item_twice_rejected_once_counted(client: TestClient) -> None:
    """Регрессия (RT-004, ревью PR #13): повторное вложение того же ШИ отклоняется,
    отправление учтено один раз — одна строка и исходный вес.

    Scenario: Повторное вложение отправления (спека identification, «Контроль
    дубликатов и противоречий»). Гонку одновременных запросов дополнительно ловит
    UniqueConstraint uq_container_item в БД.
    """
    container_id = create_container(client)
    payload = {"shipment_barcode": "IN261116000001", "weight_g": 4_000}

    first = client.post(f"/api/containers/{container_id}/items", json=payload)
    assert first.status_code == 200, first.text

    second = client.post(f"/api/containers/{container_id}/items", json=payload)
    assert second.status_code == 409
    assert "уже вложено" in second.json()["detail"]

    container = client.get(f"/api/containers/{container_id}").json()
    assert len(container["items"]) == 1
    assert container["weight_g"] == 4_000


def test_add_same_item_to_another_container_rejected(client: TestClient) -> None:
    """Регрессия (RT-004, правка инженера issue #12): одно отправление нельзя
    вложить в ДВЕ ёмкости — физически оно в одной. Решение: вложение отклоняется
    с указанием ёмкости, «перемещение» не реализуем (см. llm-wiki/decisions.md).
    """
    first_id = create_container(client)
    second_id = create_container(client)
    payload = {"shipment_barcode": "IN261116000001", "weight_g": 4_000}

    first = client.post(f"/api/containers/{first_id}/items", json=payload)
    assert first.status_code == 200, first.text

    second = client.post(f"/api/containers/{second_id}/items", json=payload)
    assert second.status_code == 409
    assert f"уже вложено в ёмкость №{first_id}" in second.json()["detail"]

    # Вторая ёмкость не изменилась
    second_container = client.get(f"/api/containers/{second_id}").json()
    assert second_container["items"] == []
    assert second_container["weight_g"] == 0


def test_remove_item_from_open_container(client: TestClient) -> None:
    """Кнопка «Вернуть из ёмкости» (issue #12): удаление из открытой ёмкости
    возвращает вес и состав (спека containers, «Изменение состава»)."""
    container_id = create_container(client)
    payload = {"shipment_barcode": "IN261116000001", "weight_g": 4_000}
    client.post(f"/api/containers/{container_id}/items", json=payload)

    res = client.delete(f"/api/containers/{container_id}/items/IN261116000001")
    assert res.status_code == 200, res.text
    assert res.json() == {
        "status": "убрано",
        "container_id": container_id,
        "weight_g": 0,
        "label_reprint_required": False,
    }

    container = client.get(f"/api/containers/{container_id}").json()
    assert container["items"] == []
    assert container["weight_g"] == 0

    # Отправление снова можно вложить (учёт был снят)
    again = client.post(f"/api/containers/{container_id}/items", json=payload)
    assert again.status_code == 200, again.text


def test_remove_item_from_closed_container_requires_reprint(client: TestClient) -> None:
    """Сценарий «Изменение состава закрытой ёмкости»: вес пересчитан, ярлык
    сброшен в «не напечатан» — до вывоза требуется повторная печать (спека)."""
    container_id = create_container(client)
    client.post(f"/api/containers/{container_id}/items", json={
        "shipment_barcode": "IN261116000001", "weight_g": 4_000,
    })
    client.post(f"/api/documents/containers/{container_id}/label")
    close_container(client, container_id)
    assert client.get(f"/api/containers/{container_id}").json()["label_printed"] is True

    res = client.delete(f"/api/containers/{container_id}/items/IN261116000001")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["weight_g"] == 0
    assert body["label_reprint_required"] is True

    container = client.get(f"/api/containers/{container_id}").json()
    assert container["status"] == "closed"
    assert container["items"] == []
    assert container["weight_g"] == 0
    # Напоминание о перепечати: флаг сброшен, панель документов снова
    # предлагает «Печать ярлыка» до вывоза (сценарий спеки)
    assert container["label_printed"] is False


def test_remove_missing_item_not_found(client: TestClient) -> None:
    """Удаление не вложенного отправления — 404 с понятным текстом (RT-008)."""
    container_id = create_container(client)

    res = client.delete(f"/api/containers/{container_id}/items/IN261116000001")
    assert res.status_code == 404
    assert "не найдено" in res.json()["detail"]


def test_create_container_without_limit_gets_reference_limit(client: TestClient) -> None:
    """BR-003: лимит не задан — подставляется справочный по виду тары,
    ёмкость «без лимита» для физической тары не создаётся."""
    expected = {
        "ящик": 10_000,
        "коробка": 10_000,
        "газетная пачка": 10_000,
        "мешок": 10_000,  # консервативно, см. llm-wiki/decisions.md (2026-11-26)
        "мешок М": 14_500,
        "контейнер": 500_000,
        "паллета": 500_000,
    }
    for kind, limit in expected.items():
        res = client.post(
            "/api/containers",
            json={"container_kind": kind, "max_weight_g": None},
        )
        assert res.status_code == 200, res.text
        assert res.json()["max_weight_g"] == limit, kind


def test_create_container_explicit_limit_wins_over_reference(client: TestClient) -> None:
    """Оператор может задать лимит явно — справочное значение не подставляется."""
    res = client.post(
        "/api/containers",
        json={"container_kind": "ящик", "max_weight_g": 5_000},
    )
    assert res.status_code == 200, res.text
    assert res.json()["max_weight_g"] == 5_000


def test_create_container_unknown_kind_without_limit_rejected(client: TestClient) -> None:
    """Граничный случай (RT-008): вид тары вне справочника и лимит не задан —
    понятная 422, а не ёмкость без лимита."""
    res = client.post(
        "/api/containers",
        json={"container_kind": "рюкзак", "max_weight_g": None},
    )
    assert res.status_code == 422
    assert "рюкзак" in res.json()["detail"]

    res = client.post(
        "/api/containers",
        json={"container_kind": "рюкзак", "max_weight_g": 3_000},
    )
    assert res.status_code == 200, res.text
    assert res.json()["max_weight_g"] == 3_000


# Issue #31: после вывоза состав и реквизиты менять нельзя (BR-028)
def _dispatched_container(client: TestClient) -> int:
    """Сформированная ёмкость, переданная водителю (печать ярлыка → dispatch)."""
    container_id = create_container(client)
    assert client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 1_000},
    ).status_code == 200
    close_container(client, container_id)
    assert client.post(f"/api/documents/containers/{container_id}/label").status_code == 200
    assert client.post("/api/documents/dispatch").status_code == 200
    return container_id


def test_adding_item_to_dispatched_container_rejected(client: TestClient) -> None:
    """WHEN состав ёмкости меняется после вывоза THEN 409 с причиной (BR-028)."""
    container_id = _dispatched_container(client)
    before = next(
        c for c in client.get("/api/containers").json()["containers"] if c["id"] == container_id
    )
    res = client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000002", "weight_g": 1_000},
    )
    assert res.status_code == 409, res.text
    assert "передана водителю" in res.json()["detail"]
    after = next(
        c for c in client.get("/api/containers").json()["containers"] if c["id"] == container_id
    )
    assert after == before


def test_removing_item_from_dispatched_container_rejected(client: TestClient) -> None:
    """Выдать отправление можно только до вывоза (SC-005 шаг 2, BR-028)."""
    container_id = _dispatched_container(client)
    before = next(
        c for c in client.get("/api/containers").json()["containers"] if c["id"] == container_id
    )
    res = client.delete(f"/api/containers/{container_id}/items/IN261116000001")
    assert res.status_code == 409, res.text
    assert "BR-028" in res.json()["detail"]
    after = next(
        c for c in client.get("/api/containers").json()["containers"] if c["id"] == container_id
    )
    assert after == before


def test_details_of_dispatched_container_rejected(client: TestClient) -> None:
    """Смена реквизитов после вывоза тоже запрещена (tasks.md #31)."""
    container_id = _dispatched_container(client)
    res = client.put(
        f"/api/containers/{container_id}/details",
        json={"tara_model": "П-II-02"},
    )
    assert res.status_code == 409, res.text
    assert "BR-028" in res.json()["detail"]


def test_closing_dispatched_container_has_clear_reason(client: TestClient) -> None:
    """Повторное закрытие после вывоза объясняет причину, а не «уже закрыта» (RS-012)."""
    container_id = _dispatched_container(client)
    res = client.post(f"/api/containers/{container_id}/close")
    assert res.status_code == 409, res.text
    assert "BR-028" in res.json()["detail"]
