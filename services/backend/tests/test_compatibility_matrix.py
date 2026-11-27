"""Матрица BR-005/BR-006 и автоматическая категория BR-024 (issue #22).

Спека: openspec/specs/containers/spec.md — Scenarios «Запрещённое вложение»,
«Мешок М», «Категория предзаполнена», «Категория несовместима с формой ёмкости».
"""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.models import Shipment
from app.reference import derive_container_category

REGISTERED = "С рег. отправлениями"


def seed_shipment(
    session_factory,
    barcode: str,
    *,
    mail_kind: str = "Письмо",
    category: str | None = "Заказное",
    weight_g: int = 100,
) -> None:
    async def _seed() -> None:
        async with session_factory() as session:
            await session.merge(
                Shipment(
                    barcode=barcode,
                    mail_kind=mail_kind,
                    category=category,
                    weight_g=weight_g,
                )
            )
            await session.commit()

    asyncio.run(_seed())


def create_container(
    client: TestClient,
    *,
    kind: str = "ящик",
    content_kind: str | None = REGISTERED,
) -> dict:
    res = client.post(
        "/api/containers",
        json={"container_kind": kind, "content_kind": content_kind},
    )
    assert res.status_code == 200, res.text
    return res.json()


def add_item(client: TestClient, container_id: int, barcode: str, weight_g: int = 100):
    return client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": barcode, "weight_g": weight_g},
    )


def test_empty_registered_container_waits_for_composition(client: TestClient) -> None:
    """Scenario: Категория предзаполнена — пустой all() не считается «только EMS»."""
    body = create_container(client)
    assert body["category"] is None
    assert body["items"] == []


def test_manual_category_at_creation_rejected_with_explanation(client: TestClient) -> None:
    """BR-024: старый клиент получает понятную 422 вместо молчаливого игнорирования."""
    res = client.post(
        "/api/containers",
        json={"container_kind": "ящик", "category": "заказная"},
    )
    assert res.status_code == 422
    assert "определяется автоматически" in res.json()["detail"]
    assert client.get("/api/containers").json()["total"] == 0


@pytest.mark.parametrize(
    ("content_kind", "kind", "expected"),
    [
        ("Простая ёмкость", "мешок М", "простая"),
        ("С ТМЦ", "ящик", "с ТМЦ"),
        ("С порожней тарой", "паллета", "с порожней тарой"),
        ("С печатью", "газетная пачка", "с печатью"),
        ("Со счетами и ДМ", "коробка", "со счетами и ДМ"),
    ],
)
def test_simple_content_kind_sets_category_immediately(
    client: TestClient, content_kind: str, kind: str, expected: str
) -> None:
    """Scenario: Категория предзаполнена — простой вид на UI задаёт категорию."""
    assert create_container(client, kind=kind, content_kind=content_kind)["category"] == expected


def test_simple_content_kind_incompatible_with_form_rejected(client: TestClient) -> None:
    """Scenario: Категория несовместима с формой ёмкости — создание блокируется."""
    res = client.post(
        "/api/containers",
        json={"container_kind": "ящик", "content_kind": "С печатью"},
    )
    assert res.status_code == 409
    assert "несовместима" in res.json()["detail"]


@pytest.mark.parametrize(
    ("rows", "kind", "expected"),
    [
        ([("Отправление EMS", "С объявленной ценностью")], "ящик", "EMS"),
        ([("Посылка 1-го класса", "Заказное")], "ящик", "страховая"),
        ([("ВГПО 1 кл", "Заказное")], "ящик", "страховая"),
        ([("Письмо", "Обыкновенное")], "ящик", "страховая"),
        (
            [("Письмо", "Заказное"), ("Письмо", "Простое")],
            "мешок М",
            "заказная",
        ),
        (
            [("Письмо", "Заказное"), ("Письмо", "С объявленной ценностью")],
            "ящик",
            "сборная",
        ),
        ([], "ящик", None),
        ([("Письмо", "Заказное"), ("Письмо", "С объявленной ценностью")], "паллета", None),
    ],
)
def test_br024_order_aliases_and_form_boundaries(rows, kind: str, expected: str | None) -> None:
    """BR-024: приоритет, алиасы тестовой БД, смешанный состав и форма (RT-008)."""
    shipments = [SimpleNamespace(mail_kind=mail_kind, category=category) for mail_kind, category in rows]
    assert derive_container_category(REGISTERED, kind, shipments) == expected


def test_ems_only_and_non_ems_rejected_without_state_change(
    client: TestClient, session_factory
) -> None:
    """Scenario: Запрещённое вложение — после EMS нельзя вложить обычное отправление."""
    seed_shipment(
        session_factory,
        "IN261116000010",
        mail_kind="Отправление EMS",
        category="С объявленной ценностью",
    )
    seed_shipment(session_factory, "IN261116000011", category="Заказное")
    container = create_container(client)

    accepted = add_item(client, container["id"], "IN261116000010")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["category"] == "EMS"

    rejected = add_item(client, container["id"], "IN261116000011", 200)
    assert rejected.status_code == 409
    assert "только отправления EMS" in rejected.json()["detail"]
    body = client.get(f"/api/containers/{container['id']}").json()
    assert body["category"] == "EMS"
    assert body["weight_g"] == 100
    assert [item["barcode"] for item in body["items"]] == ["IN261116000010"]


def test_ems_cannot_join_existing_non_ems_without_state_change(
    client: TestClient, session_factory
) -> None:
    """Scenario: Запрещённое вложение — EMS несовместим с обычным отправлением."""
    seed_shipment(session_factory, "IN261116000070", category="Заказное")
    seed_shipment(
        session_factory,
        "ED8503401893RU",
        mail_kind="Отправление EMS",
        category="Обыкновенное",
        weight_g=20,
    )
    container = create_container(client)
    assert add_item(client, container["id"], "IN261116000070").status_code == 200

    rejected = add_item(client, container["id"], "ED8503401893RU", 20)

    assert rejected.status_code == 409
    assert "только отправления EMS" in rejected.json()["detail"]
    body = client.get(f"/api/containers/{container['id']}").json()
    assert body["category"] == "заказная"
    assert body["weight_g"] == 100
    assert [item["barcode"] for item in body["items"]] == ["IN261116000070"]


def test_ems_cannot_join_mixed_container_without_state_change(
    client: TestClient, session_factory
) -> None:
    """Scenario: Запрещённое вложение — EMS в сборную отклоняется."""
    seed_shipment(session_factory, "IN261116000071", category="Заказное")
    seed_shipment(
        session_factory,
        "IN261116000072",
        category="С объявленной ценностью",
    )
    seed_shipment(
        session_factory,
        "ED8503401893RU",
        mail_kind="Отправление EMS",
        category="Обыкновенное",
        weight_g=20,
    )
    container = create_container(client)
    assert add_item(client, container["id"], "IN261116000071").status_code == 200
    mixed = add_item(client, container["id"], "IN261116000072")
    assert mixed.status_code == 200
    assert mixed.json()["category"] == "сборная"

    rejected = add_item(client, container["id"], "ED8503401893RU", 20)

    assert rejected.status_code == 409
    assert "только отправления EMS" in rejected.json()["detail"]
    body = client.get(f"/api/containers/{container['id']}").json()
    assert body["category"] == "сборная"
    assert body["weight_g"] == 200
    assert [item["barcode"] for item in body["items"]] == [
        "IN261116000071",
        "IN261116000072",
    ]


def test_meshok_m_requires_matching_kind_and_exactly_one_item(
    client: TestClient, session_factory
) -> None:
    """Scenario: Мешок М — только вид «Мешок М» и ровно одно отправление."""
    seed_shipment(session_factory, "IN261116000020", category="Заказное")
    # Написание ровно как в CSV заказчика: кавычки и категория «Простое».
    seed_shipment(
        session_factory,
        "CL5631579115RU",
        mail_kind="Мешок «М»",
        category="Простое",
        weight_g=630,
    )
    seed_shipment(
        session_factory,
        "IN261116000021",
        mail_kind="Мешок М",
        category="Простое",
    )
    container = create_container(client, kind="мешок М")

    wrong = add_item(client, container["id"], "IN261116000020")
    assert wrong.status_code == 409
    assert "только отправление вида" in wrong.json()["detail"]

    accepted = add_item(client, container["id"], "CL5631579115RU", 630)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["category"] == "заказная"

    second = add_item(client, container["id"], "IN261116000021")
    assert second.status_code == 409
    assert "ровно одно" in second.json()["detail"]
    body = client.get(f"/api/containers/{container['id']}").json()
    assert len(body["items"]) == 1
    assert body["weight_g"] == 630


@pytest.mark.parametrize(
    ("content_kind", "kind"),
    [("С ТМЦ", "ящик"), ("С печатью", "газетная пачка"), ("С порожней тарой", "паллета")],
)
def test_forbidden_content_kinds_reject_items(
    client: TestClient, session_factory, content_kind: str, kind: str
) -> None:
    """Scenario: Запрещённое вложение — ТМЦ/печать/порожняя тара не принимают ШИ."""
    seed_shipment(session_factory, "IN261116000030")
    container = create_container(client, kind=kind, content_kind=content_kind)

    res = add_item(client, container["id"], "IN261116000030")
    assert res.status_code == 409
    assert content_kind in res.json()["detail"]
    assert "запрещены" in res.json()["detail"]
    body = client.get(f"/api/containers/{container['id']}").json()
    assert body["items"] == []
    assert body["weight_g"] == 0


def test_mixed_composition_recalculates_category_and_remove_recalculates_back(
    client: TestClient, session_factory
) -> None:
    """BR-024: Заказная → Сборная → Заказная → None после изменений состава."""
    seed_shipment(session_factory, "IN261116000040", category="Заказное")
    seed_shipment(
        session_factory,
        "IN261116000041",
        category="С объявленной ценностью",
    )
    container = create_container(client)

    assert add_item(client, container["id"], "IN261116000040").json()["category"] == "заказная"
    assert add_item(client, container["id"], "IN261116000041").json()["category"] == "сборная"

    assert client.delete(
        f"/api/containers/{container['id']}/items/IN261116000041"
    ).status_code == 200
    assert client.get(f"/api/containers/{container['id']}").json()["category"] == "заказная"
    assert client.delete(
        f"/api/containers/{container['id']}/items/IN261116000040"
    ).status_code == 200
    body = client.get(f"/api/containers/{container['id']}").json()
    assert body["category"] is None
    assert body["items"] == []
    assert body["weight_g"] == 0


def test_incompatible_new_composition_rejected_on_pallet(
    client: TestClient, session_factory
) -> None:
    """Scenario: Запрещённое вложение — Сборная на паллете запрещена BR-024."""
    seed_shipment(session_factory, "IN261116000050", category="Заказное")
    seed_shipment(
        session_factory,
        "IN261116000051",
        category="С объявленной ценностью",
    )
    container = create_container(client, kind="паллета")
    assert add_item(client, container["id"], "IN261116000050").status_code == 200

    rejected = add_item(client, container["id"], "IN261116000051", 200)
    assert rejected.status_code == 409
    assert "BR-024" in rejected.json()["detail"]
    body = client.get(f"/api/containers/{container['id']}").json()
    assert body["category"] == "заказная"
    assert body["weight_g"] == 100
    assert len(body["items"]) == 1


def test_details_allow_compatible_override_but_reject_incompatible_form(
    client: TestClient,
) -> None:
    """Scenario: Категория несовместима с формой ёмкости; override разрешён спекой."""
    container = create_container(client)

    incompatible = client.put(
        f"/api/containers/{container['id']}/details", json={"category": "с печатью"}
    )
    assert incompatible.status_code == 409
    assert "несовместима" in incompatible.json()["detail"]

    compatible = client.put(
        f"/api/containers/{container['id']}/details", json={"category": "сборная"}
    )
    assert compatible.status_code == 200, compatible.text
    assert compatible.json()["category"] == "сборная"


def test_details_auto_value_and_next_attachment_recalculate_override(
    client: TestClient, session_factory
) -> None:
    """BR-024: «авто» в реквизитах и следующий состав пересчитывают override."""
    seed_shipment(session_factory, "IN261116000060", category="Заказное")
    container = create_container(client)
    assert add_item(client, container["id"], "IN261116000060").status_code == 200

    override = client.put(
        f"/api/containers/{container['id']}/details", json={"category": "сборная"}
    )
    assert override.status_code == 200
    assert override.json()["category"] == "сборная"

    automatic = client.put(
        f"/api/containers/{container['id']}/details", json={"category": None}
    )
    assert automatic.status_code == 200, automatic.text
    assert automatic.json()["category"] == "заказная"


def test_unknown_shipment_cannot_be_attached(client: TestClient) -> None:
    """Граница RT-008: нет данных для BR-024 — 404, мусорное вложение не создаётся."""
    container = create_container(client)
    res = add_item(client, container["id"], "IN261116009999")
    assert res.status_code == 404
    assert "не найдено" in res.json()["detail"]
    assert client.get(f"/api/containers/{container['id']}").json()["items"] == []
