"""Change #24. Подбор, защита ручного ввода, сохранение направления в документах."""
import asyncio

import pytest
from sqlalchemy import func, select

from app.models import DispatchPlan, Shipment
from app.routers.dispatch_plan import DEMO_INDICES, DEMO_ROWS, seed_dispatch_plan


@pytest.mark.parametrize(("index", "method", "names"), [
    ("101000", "Наземный", ["Москва 101000", "Подольск 140960"]),
    ("190000", "Наземный", ["Санкт-Петербург 190000"]),
    ("199999", "Наземный", ["Санкт-Петербург 190000"]),
    ("198261", "Авиа", ["Пулково 196140"]),
    ("200000", "Наземный", []), ("198261", "Комбинированный", []),
])
def test_direction_lookup(client, index, method, names):
    """Scenario: Направление подобрано по индексу / Направление отсутствует в плане."""
    response = client.get("/api/dispatch-plan", params={"index": index, "method": method})
    assert response.status_code == 200
    assert [row["direction"] for row in response.json()] == names
    assert all(row["synthetic"] for row in response.json())


def test_no_manual_direction_and_printed_forms(client):
    """Scenario: Ручной ввод направления запрещён / Направление отсутствует в плане / В рейсе есть ёмкости с разными направлениями (documents)."""
    route = {"destination_index": "198261", "delivery_method": "Авиа", "direction": "Пулково 196140"}
    details = {"container_kind": "ящик", "content_kind": "С рег. отправлениями", "tara_model": "Я-1"}
    assert client.post("/api/containers", json={**details, **route, "direction": "Вручную"}).status_code == 409
    cid = client.post("/api/containers", json=details).json()["id"]
    path = f"/api/containers/{cid}"
    assert "техподдержку" in client.post(path + "/close").json()["detail"]
    assert client.put(path + "/details", json={**route, "destination_index": "690001"}).status_code == 409
    assert client.get(path).json()["direction"] is None
    assert client.put(path + "/details", json=route).status_code == 200
    assert client.get(path).json()["direction"] == route["direction"]
    assert client.post(path + "/close").status_code == 200
    assert route["direction"] in client.post(f"/api/documents/containers/{cid}/label").text
    other_route = {"destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000"}
    other = client.post("/api/containers", json=details | other_route).json()["id"]
    assert other_route["direction"] in client.post(f"/api/documents/containers/{other}/label").text
    invoice = client.get("/api/documents/outgoing-invoice").text
    assert "В адрес</strong> 108970 Демонстрационный сортировочный центр" in invoice
    assert route["direction"] not in invoice
    assert other_route["direction"] not in invoice
    assert '<td data-col="Всего ёмкостей">2</td>' in invoice

@pytest.mark.parametrize("index", ["10100", "1010000", "abcdef", "١٠١٠٠٠"])
def test_invalid_index_rejected_before_lookup(client, index):
    """Scenario: Некорректный индекс назначения."""
    assert client.get("/api/dispatch-plan", params={"index": index}).status_code == 422


def test_route_change_invalidates_previous_selection(client):
    """Scenario: Способ пересылки изменён."""
    route = {"destination_index": "198261", "delivery_method": "Авиа", "direction": "Пулково 196140"}
    response = client.post("/api/containers", json={
        "container_kind": "ящик", "content_kind": "С рег. отправлениями",
        "tara_model": "Я-24", **route,
    })
    assert response.status_code == 200
    path = f"/api/containers/{response.json()['id']}"
    assert client.put(path + "/details", json={"delivery_method": "Наземный"}).status_code == 200
    assert client.get(path).json()["direction"] is None
    assert client.post(path + "/close").status_code == 409
    assert client.put(path + "/details", json=route | {"delivery_method": "Наземный"}).status_code == 409
    assert client.get(path).json()["direction"] is None


def test_plan_seed_is_idempotent_and_keeps_existing_data(session_factory):
    """Scenario: Повторный запуск с существующим планом."""

    async def run():
        async with session_factory() as session:
            session.add(DispatchPlan(index_start="001001", index_end="001009",
                method="Наземный", direction="Новый маршрут", synthetic=False))
            await session.commit()
            await seed_dispatch_plan(session)
            await seed_dispatch_plan(session)
            assert await session.scalar(select(func.count()).select_from(DispatchPlan)) == len(DEMO_ROWS) + 1
            assert await session.scalar(select(DispatchPlan.direction).where(DispatchPlan.synthetic.is_(False))) == "Новый маршрут"

    asyncio.run(run())


def test_indices_include_imports_and_demo_without_duplicates(client, session_factory):
    """Scenario: Направление подобрано по индексу — список индексов формы."""
    async def seed():
        async with session_factory() as session:
            session.add_all([
                Shipment(barcode="1", mail_kind="Письмо", weight_g=19, destination_index="001001"),
                Shipment(barcode="2", mail_kind="Письмо", weight_g=19, destination_index=DEMO_INDICES[0]),
                Shipment(barcode="3", mail_kind="Письмо", weight_g=19),
            ])
            await session.commit()

    asyncio.run(seed())
    response = client.get("/api/dispatch-plan/indices")
    assert response.status_code == 200
    assert response.json() == sorted({*DEMO_INDICES, "001001"})


def test_group_cannot_be_converted_to_physical_container(client):
    """Scenario: Группы РПО разделяются по направлению."""
    group = client.post("/api/containers/rpo-group").json()
    path = f"/api/containers/{group['id']}"
    response = client.put(path + "/details", json={"container_kind": " ящик "})
    assert response.status_code == 409
    assert client.get(path).json() == group


def test_changing_direction_invalidates_label_and_invoice_entry(client):
    """Scenario: Направление изменилось после печати."""
    route = {"destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000"}
    created = client.post("/api/containers", json={"container_kind": "ящик", **route})
    assert created.status_code == 200
    cid = created.json()["id"]
    path = f"/api/containers/{cid}"
    label = f"/api/documents/containers/{cid}/label"
    invoice = "/api/documents/outgoing-invoice"
    assert route["direction"] in client.post(label).text
    assert client.put(path + "/details", json=route).json()["label_printed"] is True
    assert '<td data-col="Всего ёмкостей">1</td>' in client.get(invoice).text

    new_direction = "Подольск 140960"
    updated = client.put(path + "/details", json=route | {"direction": new_direction})
    assert updated.status_code == 200
    assert updated.json()["label_printed"] is False
    assert '<td data-col="Всего ёмкостей">0</td>' in client.get(invoice).text
    assert new_direction in client.post(label).text
    assert '<td data-col="Всего ёмкостей">1</td>' in client.get(invoice).text


def test_rpo_groups_share_only_matching_direction(client, session_factory):
    """Scenario: Группы РПО разделяются по направлению."""
    from app.reference import PHYSICAL_MAX_WEIGHT_G

    weight = PHYSICAL_MAX_WEIGHT_G + 1

    async def seed():
        async with session_factory() as session:
            session.add(DispatchPlan(index_start="198261", index_end="198261",
                method="Авиа", direction="Москва 101000", synthetic=True))
            for barcode, index, method in [
                ("1", "101000", "Наземный"), ("2", "198261", "Авиа"), ("3", "198261", "Наземный"),
            ]:
                session.add(Shipment(origin_flag="Возврат", barcode=barcode, mail_kind="Посылка", category="Заказное",
                    weight_g=weight, destination_index=index, delivery_method=method))
            await session.commit()

    asyncio.run(seed())
    groups = "/api/containers/rpo-group"
    first_route = {"destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000"}
    second_route = {"destination_index": "198261", "delivery_method": "Авиа", "direction": "Москва 101000"}
    other_route = {"destination_index": "198261", "delivery_method": "Наземный", "direction": "Санкт-Петербург 190000"}
    draft = client.post(groups).json()["id"]
    draft_path = f"/api/containers/{draft}"
    draft_f16 = f"/api/documents/containers/{draft}/f16"
    assert client.post(draft_path + "/close").status_code == 409
    assert client.post(draft_f16).status_code == 409
    assert client.get(draft_f16).status_code == 409

    first = client.post(groups, json=first_route).json()["id"]
    assert client.post(groups, json=second_route).json()["id"] == first
    other = client.post(groups, json=other_route).json()["id"]
    assert first != other
    path = f"/api/containers/{first}"
    for barcode in ("1", "2"):
        response = client.post(path + "/items", json={"shipment_barcode": barcode, "weight_g": weight})
        assert response.status_code == 200, response.text
    assert client.post(path + "/items", json={"shipment_barcode": "3", "weight_g": weight}).status_code == 409
    assert client.post(f"/api/containers/{other}/items", json={"shipment_barcode": "3", "weight_g": weight}).status_code == 200
    assert client.post(path + "/close").status_code == 200
    assert first_route["direction"] in client.post(f"/api/documents/containers/{first}/f16").text
