"""Поиск документов и история ф.23а (issue #32, SC-006/SC-007).

Все сценарии выведены из openspec/specs/documents/spec.md, Requirement
«Поиск ранее сформированных документов» и «Повторная печать накладной».
"""

import asyncio

from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import ensure_schema_columns
from app.rendering import WATERMARK_TEXT


def create_container(client: TestClient, direction: str) -> dict:
    response = client.post(
        "/api/containers",
        json={
            "container_kind": "ящик",
            "direction": direction,
            "destination_index": direction.split()[-1],
            "delivery_method": "Наземный",
            "content_kind": "С рег. отправлениями",
            "tara_model": "П-II-01",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def set_formed_at(session_factory, table: str, row_id: int, value: datetime) -> None:
    """Дата прошлой печати для проверки фильтров и повторной печати (RT-007)."""
    assert table in {"containers", "outgoing_invoices"}

    async def _update() -> None:
        async with session_factory() as session:
            await session.execute(
                text(f"UPDATE {table} SET formed_at = :formed_at WHERE id = :id")
                if table == "outgoing_invoices"
                else text(
                    "UPDATE containers SET label_formed_at = :formed_at WHERE id = :id"
                ),
                {"formed_at": value, "id": row_id},
            )
            await session.commit()

    asyncio.run(_update())


def invoice_items(client: TestClient, **params: str) -> list[dict]:
    response = client.get("/api/documents", params=params)
    assert response.status_code == 200, response.text
    return [item for item in response.json()["items"] if item["document_type"] == "invoice"]


def test_search_by_barcode_direction_and_inclusive_date(
    client: TestClient, session_factory
) -> None:
    """Scenario: Поиск по реквизитам — ШИ, направление, даты и их комбинация."""
    first = create_container(client, "Москва 101000")
    second = create_container(client, "Казань 420000")
    for container in (first, second):
        response = client.post(f"/api/documents/containers/{container['id']}/label")
        assert response.status_code == 200, response.text
    set_formed_at(session_factory, "containers", first["id"], datetime(2026, 11, 1, 10, 30))
    set_formed_at(session_factory, "containers", second["id"], datetime(2026, 11, 3, 12, 0))

    by_barcode = client.get("/api/documents", params={"q": first["barcode"]})
    assert by_barcode.status_code == 200, by_barcode.text
    assert by_barcode.json()["total"] == 1
    item = by_barcode.json()["items"][0]
    assert item["document_type"] == "label"
    assert item["container_id"] == first["id"]
    assert item["barcode"] == first["barcode"]
    assert item["container_kind"] == "ящик"
    assert item["direction"] == "Москва 101000"
    assert item["formed_at"].startswith("2026-11-01T10:30")
    assert item["label_printed"] is True

    by_direction = client.get("/api/documents", params={"direction": "москва"})
    assert [item["container_id"] for item in by_direction.json()["items"]] == [first["id"]]

    # Обе границы включают весь указанный день, а не только полночь.
    by_date = client.get(
        "/api/documents",
        params={"date_from": "2026-11-01", "date_to": "2026-11-01"},
    )
    assert [item["container_id"] for item in by_date.json()["items"]] == [first["id"]]

    combined = client.get(
        "/api/documents",
        params={
            "q": first["barcode"],
            "direction": "Москва",
            "date_from": "2026-11-01",
            "date_to": "2026-11-03",
        },
    )
    assert combined.json()["total"] == 1
    mismatch = client.get(
        "/api/documents",
        params={"q": first["barcode"], "direction": "Казань"},
    )
    assert mismatch.json() == {"total": 0, "items": []}


def test_search_sorts_by_formation_date_and_keeps_unprinted_last(
    client: TestClient, session_factory
) -> None:
    """Scenario: Поиск по реквизитам — выдача сортируется по дате формирования."""
    older = create_container(client, "Москва 101000")
    newer = create_container(client, "Казань 420000")
    unprinted = create_container(client, "Казань 420000")
    for container in (older, newer):
        client.post(f"/api/documents/containers/{container['id']}/label")
    set_formed_at(session_factory, "containers", older["id"], datetime(2026, 11, 1, 9, 0))
    set_formed_at(session_factory, "containers", newer["id"], datetime(2026, 11, 2, 9, 0))

    items = client.get("/api/documents").json()["items"]

    assert [item["container_id"] for item in items] == [newer["id"], older["id"], unprinted["id"]]
    assert items[-1]["formed_at"] is None
    assert items[-1]["label_printed"] is False


def test_search_empty_result_and_invalid_dates(client: TestClient) -> None:
    """Scenario: Документ не найден — 200 и пустой список; мусорный вход — 422."""
    missing = client.get("/api/documents", params={"q": "  НЕ-СУЩЕСТВУЕТ  "})
    assert missing.status_code == 200, missing.text
    assert missing.json() == {"total": 0, "items": []}

    reversed_range = client.get(
        "/api/documents",
        params={"date_from": "2026-11-03", "date_to": "2026-11-01"},
    )
    assert reversed_range.status_code == 422
    invalid_date = client.get("/api/documents", params={"date_from": "не-датой"})
    assert invalid_date.status_code == 422


def test_rpo_group_is_searchable_as_f16(client: TestClient) -> None:
    """Scenario: Поиск по реквизитам — накладная ф.16 доступна из результата."""
    response = client.post(
        "/api/containers/rpo-group",
        json={
            "destination_index": "101000",
            "delivery_method": "Наземный",
            "direction": "Москва 101000",
        },
    )
    assert response.status_code == 200, response.text
    group = response.json()

    result = client.get("/api/documents", params={"q": group["barcode"]})

    assert result.status_code == 200, result.text
    assert result.json()["total"] == 1
    assert result.json()["items"][0]["document_type"] == "f16"
    assert result.json()["items"][0]["container_id"] == group["id"]


def test_invoice_print_is_persistent_idempotent_and_keeps_old_versions(
    client: TestClient, session_factory
) -> None:
    """Scenario: Изменение состава после печати накладной + повторная печать.

    POST фиксирует первичную печать. Повтор без изменения состава возвращает ту же
    накладную; изменённый состав создаёт новую версию, а старая остаётся доступной.
    """
    # Live-preview остаётся совместимым и сам по себе историю не создаёт.
    assert client.get("/api/documents/outgoing-invoice").status_code == 200
    assert invoice_items(client) == []

    first = client.post("/api/documents/outgoing-invoice")
    assert first.status_code == 200, first.text
    assert WATERMARK_TEXT not in first.text
    invoices = invoice_items(client)
    assert len(invoices) == 1
    first_item = invoices[0]
    assert first_item["invoice_id"] is not None
    assert len(first_item["number"]) == 16 and first_item["number"].isdigit()
    assert first_item["formed_at"] is not None
    assert first_item["direction"]
    assert first_item["number"] in first.text

    repeated = client.post("/api/documents/outgoing-invoice")
    assert repeated.status_code == 200, repeated.text
    assert repeated.text == first.text
    assert len(invoice_items(client)) == 1

    by_number = invoice_items(client, q=first_item["number"])
    assert [item["invoice_id"] for item in by_number] == [first_item["invoice_id"]]
    by_trip_direction = invoice_items(client, direction="Демонстрационный")
    assert [item["invoice_id"] for item in by_trip_direction] == [first_item["invoice_id"]]

    container = create_container(client, "Москва 101000")
    assert client.post(f"/api/documents/containers/{container['id']}/label").status_code == 200
    changed = client.post("/api/documents/outgoing-invoice")
    assert changed.status_code == 200, changed.text
    assert '<td data-col="Всего ёмкостей">1</td>' in changed.text
    invoices = invoice_items(client)
    assert len(invoices) == 2
    second_item = next(item for item in invoices if item["invoice_id"] != first_item["invoice_id"])
    assert second_item["number"] != first_item["number"]

    old_formed_at = datetime(2026, 10, 15, 14, 45)
    set_formed_at(session_factory, "outgoing_invoices", first_item["invoice_id"], old_formed_at)
    by_old_date = invoice_items(
        client, date_from="2026-10-15", date_to="2026-10-15"
    )
    assert [item["invoice_id"] for item in by_old_date] == [first_item["invoice_id"]]

    old_copy = client.get(f"/api/documents/outgoing-invoice/{first_item['invoice_id']}")
    assert old_copy.status_code == 200, old_copy.text
    assert WATERMARK_TEXT in old_copy.text
    assert "15.10.2026 14:45" in old_copy.text
    assert first_item["number"] in old_copy.text
    assert '<td data-col="Всего ёмкостей">0</td>' in old_copy.text
    assert '<td data-col="Всего ёмкостей">1</td>' not in old_copy.text
    assert client.get(
        f"/api/documents/outgoing-invoice/{first_item['invoice_id']}"
    ).text == old_copy.text

    new_copy = client.get(f"/api/documents/outgoing-invoice/{second_item['invoice_id']}")
    assert new_copy.status_code == 200, new_copy.text
    assert '<td data-col="Всего ёмкостей">1</td>' in new_copy.text
    assert client.get("/api/documents/outgoing-invoice/999999").status_code == 404


def test_migration_creates_empty_invoice_history_on_old_database(tmp_path) -> None:
    """Issue #32: миграция создаёт таблицу, не выдумывая прошлые печати."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'old.db'}")

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE TABLE containers (id INTEGER PRIMARY KEY)"))
            await conn.execute(text("INSERT INTO containers (id) VALUES (1)"))

    asyncio.run(_setup())
    asyncio.run(ensure_schema_columns(engine))
    asyncio.run(ensure_schema_columns(engine))

    async def _check() -> None:
        async with engine.begin() as conn:
            def _table_names(sync_conn) -> list[str]:
                return inspect(sync_conn).get_table_names()

            assert "outgoing_invoices" in await conn.run_sync(_table_names)
            count = await conn.scalar(text("SELECT COUNT(*) FROM outgoing_invoices"))
            assert count == 0
            containers = await conn.scalar(text("SELECT COUNT(*) FROM containers"))
            assert containers == 1

    asyncio.run(_check())
    asyncio.run(engine.dispose())


def test_f16_print_is_searchable_by_barcode_and_formation_date(client: TestClient) -> None:
    """Scenario: Поиск по реквизитам — печать ф.16 фиксирует её дату (RS-018)."""
    group = client.post(
        "/api/containers/rpo-group",
        json={
            "destination_index": "101000",
            "delivery_method": "Наземный",
            "direction": "Москва 101000",
        },
    ).json()

    printed = client.post(f"/api/documents/containers/{group['id']}/f16")
    assert printed.status_code == 200, printed.text

    by_barcode = client.get("/api/documents", params={"q": group["barcode"]})
    assert by_barcode.status_code == 200, by_barcode.text
    assert by_barcode.json()["total"] == 1
    formed_at = by_barcode.json()["items"][0]["formed_at"]
    assert formed_at is not None
    formed_text = datetime.fromisoformat(formed_at).strftime("%d.%m.%Y %H:%M")
    assert formed_text in printed.text

    by_date = client.get(
        "/api/documents",
        params={"date_from": "2000-01-01", "date_to": "2100-12-31"},
    )
    assert [item["container_id"] for item in by_date.json()["items"]] == [group["id"]]

    # Повторная первичная печать не перезаписывает дату ни в БД, ни в самой форме.
    repeated_print = client.post(f"/api/documents/containers/{group['id']}/f16")
    assert repeated_print.status_code == 200
    assert repeated_print.text == printed.text
    repeated = client.get("/api/documents", params={"q": group["barcode"]})
    assert repeated.json()["items"][0]["formed_at"] == formed_at
    reprint = client.get(f"/api/documents/containers/{group['id']}/f16")
    assert formed_text in reprint.text
    assert WATERMARK_TEXT in reprint.text


def test_invoice_return_to_previous_composition_creates_new_version(
    client: TestClient, session_factory
) -> None:
    """Scenario: Изменение состава — история A → B → A хранит три версии."""
    first_response = client.post("/api/documents/outgoing-invoice")
    assert first_response.status_code == 200, first_response.text
    first = invoice_items(client)[0]

    container = create_container(client, "Москва 101000")
    assert client.post(f"/api/documents/containers/{container['id']}/label").status_code == 200
    assert client.post("/api/documents/outgoing-invoice").status_code == 200
    versions = invoice_items(client)
    assert len(versions) == 2
    second = next(item for item in versions if item["invoice_id"] != first["invoice_id"])

    async def _remove_container_from_invoice() -> None:
        async with session_factory() as session:
            await session.execute(
                text("UPDATE containers SET label_printed = FALSE WHERE id = :id"),
                {"id": container["id"]},
            )
            await session.commit()

    asyncio.run(_remove_container_from_invoice())
    third_response = client.post("/api/documents/outgoing-invoice")
    assert third_response.status_code == 200, third_response.text

    versions = invoice_items(client)
    assert len(versions) == 3
    third = next(
        item for item in versions
        if item["invoice_id"] not in {first["invoice_id"], second["invoice_id"]}
    )
    assert third["number"] != first["number"]
    assert third["number"] in third_response.text
    assert '<td data-col="Всего ёмкостей">0</td>' in third_response.text

    # Только повтор актуальной последней версии идемпотентен.
    assert client.post("/api/documents/outgoing-invoice").text == third_response.text
    assert len(invoice_items(client)) == 3


def test_invoice_same_totals_from_another_container_creates_new_version(
    client: TestClient, session_factory
) -> None:
    """Scenario: Изменение состава — идентичность ёмкости входит в снимок."""
    first_container = create_container(client, "Москва 101000")
    second_container = create_container(client, "Москва 101000")
    assert client.post(
        f"/api/documents/containers/{first_container['id']}/label"
    ).status_code == 200
    assert client.post("/api/documents/outgoing-invoice").status_code == 200
    first = invoice_items(client)[0]

    async def _replace_container_in_invoice() -> None:
        async with session_factory() as session:
            await session.execute(
                text("UPDATE containers SET label_printed = FALSE WHERE id = :id"),
                {"id": first_container["id"]},
            )
            await session.commit()

    asyncio.run(_replace_container_in_invoice())
    assert client.post(
        f"/api/documents/containers/{second_container['id']}/label"
    ).status_code == 200
    response = client.post("/api/documents/outgoing-invoice")

    assert response.status_code == 200, response.text
    versions = invoice_items(client)
    assert len(versions) == 2
    second = next(item for item in versions if item["invoice_id"] != first["invoice_id"])
    assert second["number"] in response.text


def test_search_paginates_stable_order_without_changing_total(client: TestClient) -> None:
    """Scenario: Поиск по реквизитам — страницы сохраняют общий total и порядок."""
    containers = [create_container(client, "Москва 101000") for _ in range(3)]

    first_page = client.get("/api/documents", params={"limit": 2, "offset": 0})
    second_page = client.get("/api/documents", params={"limit": 2, "offset": 2})

    assert first_page.status_code == 200, first_page.text
    assert second_page.status_code == 200, second_page.text
    assert first_page.json()["total"] == second_page.json()["total"] == 3
    assert [item["container_id"] for item in first_page.json()["items"]] == [
        containers[2]["id"], containers[1]["id"]
    ]
    assert [item["container_id"] for item in second_page.json()["items"]] == [
        containers[0]["id"]
    ]
    assert client.get("/api/documents", params={"limit": 0}).status_code == 422
    assert client.get("/api/documents", params={"offset": -1}).status_code == 422


def test_search_treats_like_wildcards_literally(
    client: TestClient, session_factory
) -> None:
    """Scenario: Поиск по реквизитам — %, _ и \\ не становятся LIKE-маской."""
    percent = create_container(client, "Москва 101000")
    underscore = create_container(client, "Москва 101000")
    backslash = create_container(client, "Москва 101000")

    async def _set_special_directions() -> None:
        async with session_factory() as session:
            await session.execute(
                text("UPDATE containers SET direction = :direction WHERE id = :id"),
                [
                    {"id": percent["id"], "direction": "Москва % 101000"},
                    {"id": underscore["id"], "direction": "Казань _ 420000"},
                    {"id": backslash["id"], "direction": "Самара \\ 443000"},
                ],
            )
            await session.commit()

    asyncio.run(_set_special_directions())
    by_percent = client.get("/api/documents", params={"direction": "%"})
    by_underscore = client.get("/api/documents", params={"direction": "_"})
    by_backslash = client.get("/api/documents", params={"direction": "\\"})

    assert [item["container_id"] for item in by_percent.json()["items"]] == [percent["id"]]
    assert [item["container_id"] for item in by_underscore.json()["items"]] == [underscore["id"]]
    assert [item["container_id"] for item in by_backslash.json()["items"]] == [backslash["id"]]
