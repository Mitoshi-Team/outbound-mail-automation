"""Документы: ярлык ёмкости (BR-009, BR-015, BR-016) и накладная ф.23а (BR-010).

Спека: openspec/specs/documents/spec.md — Requirements «Печать ярлыка на каждую
ёмкость», «Повторная печать ярлыка» (SC-006), «Накладная ф.23а», «Обработка
ошибок принтера» (SC-008 — сценарий печати на фронте, vitest).
"""

import asyncio
import re

from fastapi.testclient import TestClient

from app.marks import container_marks
from app.models import Shipment
from app.rendering import WATERMARK_TEXT
from app.routers.documents import outgoing_invoice_counts


WATERMARK_DIV = re.compile(r'<div class="watermark">.*?</div>', re.DOTALL)

FIRST_BARCODE = "IN261116000001"


def create_container(
    client: TestClient,
    direction: str | None = None,
    kind: str = "ящик",
) -> int:
    # Реквизиты заданы сразу: закрытие требует полные обязательные реквизиты
    # (спека containers, change #10); категорию вычисляет BR-024.
    direction = direction or "Москва 101000"
    res = client.post(
        "/api/containers",
        json={
            "container_kind": kind,
            "direction": direction,
            "destination_index": direction.split()[-1],
            "delivery_method": "Наземный",
            "content_kind": "С рег. отправлениями",
            "tara_model": "П-II-01",
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


def add_item(client: TestClient, container_id: int, barcode: str, weight_g: int) -> None:
    res = client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": barcode, "weight_g": weight_g},
    )
    assert res.status_code == 200, res.text


def close_container(client: TestClient, container_id: int) -> None:
    res = client.post(f"/api/containers/{container_id}/close")
    assert res.status_code == 200, res.text


def seed_shipments(session_factory, kinds_by_barcode: dict[str, str]) -> None:
    """Отправления в тестовую БД: вид отправления — источник отметок (BR-009)."""

    async def _seed() -> None:
        async with session_factory() as session:
            for barcode, kind in kinds_by_barcode.items():
                session.add(
                    Shipment(
                        barcode=barcode,
                        mail_kind=kind,
                        category="Заказное",
                        weight_g=100,
                    )
                )
            await session.commit()

    asyncio.run(_seed())


def test_create_container_generates_barcode_and_direction(client: TestClient) -> None:
    """ШИ ёмкости — 16 цифр (BR-007), направление сохраняется (BR-002)."""
    res = client.post(
        "/api/containers",
        json={"container_kind": "ящик", "destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["direction"] == "Москва 101000"
    assert len(body["barcode"]) == 16
    assert body["barcode"].isdigit()
    # Направление не задано — nullable, ярлык покажет «не указано»
    res = client.post(
        "/api/containers", json={"container_kind": "ящик"}
    )
    assert res.status_code == 200, res.text
    assert res.json()["direction"] is None


def test_label_contains_all_required_fields(client: TestClient, session_factory) -> None:
    """Scenario: Первичная печать ярлыка + «Отметки по составу» (BR-009, BR-015).

    Ярлык содержит: направление, вес брутто, вид вложения, отметки, ШИ ёмкости.
    """
    seed_shipments(
        session_factory,
        {FIRST_BARCODE: "Письмо 1 класса", "IN261116000002": "Письмо"},
    )
    container_id = create_container(client, direction="Москва 101000")
    add_item(client, container_id, FIRST_BARCODE, 4_000)
    add_item(client, container_id, "IN261116000002", 3_000)
    close_container(client, container_id)
    container_barcode = client.get(f"/api/containers/{container_id}").json()["barcode"]

    res = client.post(f"/api/documents/containers/{container_id}/label")
    assert res.status_code == 200, res.text
    html = res.text
    assert container_barcode in html  # ШИ ёмкости
    # Имя файла при «Сохранить как PDF» предлагается из <title> (issue #12)
    assert f"<title>Ярлык ёмкости {container_barcode}</title>" in html
    assert "Москва 101000" in html  # направление
    assert "7000" in html  # вес брутто (тара + вложения)
    assert "С рег. отправлениями" in html  # вид вложения — реквизит ёмкости (BR-015)
    assert "1-й класс" in html  # отметка по составу (BR-009)
    assert "Данные вымышленные" in html  # BR-014: пометка сохраняется и при записи экрана
    assert "демо" not in html.casefold()
    assert WATERMARK_TEXT not in html  # первичная печать — без водяного знака


def test_label_marks_in_reference_order() -> None:
    """BR-009: отметки на ярлыке в фиксированном порядке справочника."""
    # Глобальный порядок проверяем чистой функцией: после уточнения BR-005
    # «1-й класс» и EMS нельзя физически вложить в одну ёмкость.
    marks = container_marks("ящик", ["Письмо 1 класса", "EMS РТ"])

    assert marks == ["1-й класс", "EMS оптимальное", "РТ"], "порядок отметок нарушен (BR-009)"


def test_label_without_marks_says_no_marks(client: TestClient, session_factory) -> None:
    """BR-009: ни одна отметка не определилась — «Без отметки», чужих отметок нет."""
    seed_shipments(session_factory, {FIRST_BARCODE: "Письмо"})
    container_id = create_container(client)
    add_item(client, container_id, FIRST_BARCODE, 1_000)

    html = client.post(f"/api/documents/containers/{container_id}/label").text
    assert "Без отметки" in html
    for absent_mark in ("1-й класс", "EMS оптимальное", "РТ", "БК", "Мешок М"):
        assert absent_mark not in html


def test_label_of_empty_container_with_zero_weight(client: TestClient) -> None:
    """Граничный случай (RT-008): пустая ёмкость — вес 0, отметка «Без отметки»."""
    container_id = create_container(client, direction="Казань 420000")

    html = client.post(f"/api/documents/containers/{container_id}/label").text
    assert "<td>0</td>" in html  # вес брутто пустой ёмкости
    assert "Без отметки" in html
    assert "Казань 420000" in html


def test_first_and_repeated_print_identical_with_watermark_on_reprint(
    client: TestClient, session_factory
) -> None:
    """DoD: повторная печать даёт идентичный ярлык; повторная — с водяным знаком (BR-016)."""
    seed_shipments(session_factory, {FIRST_BARCODE: "Письмо"})
    container_id = create_container(client)
    add_item(client, container_id, FIRST_BARCODE, 2_000)

    first = client.post(f"/api/documents/containers/{container_id}/label").text
    reprint = client.get(f"/api/documents/containers/{container_id}/label").text

    assert WATERMARK_TEXT in reprint  # BR-016
    assert WATERMARK_TEXT not in first
    # Идентичность состава: убираем блок водяного знака — разметка совпадает
    assert WATERMARK_DIV.sub("", reprint) == first

    third = client.get(f"/api/documents/containers/{container_id}/label").text
    assert third == reprint  # данные не меняются — перепечатка стабильна (SC-006)


def test_print_sets_printed_flag_idempotently(client: TestClient) -> None:
    """Спека «Первичная печать ярлыка»: отметка «ярлык напечатан»; RS-012: повтор POST не удваивает."""
    container_id = create_container(client)

    assert client.post(f"/api/documents/containers/{container_id}/label").status_code == 200
    assert client.get(f"/api/containers/{container_id}").json()["label_printed"] is True

    # Повторная первичная печать — не ошибка и не меняет флаг (RS-012)
    assert client.post(f"/api/documents/containers/{container_id}/label").status_code == 200
    assert client.get(f"/api/containers/{container_id}").json()["label_printed"] is True

    # Повторная печать (GET) флаг не трогает; списком — тоже True
    client.get(f"/api/documents/containers/{container_id}/label")
    docs = client.get("/api/documents").json()
    assert docs["items"][0]["label_printed"] is True


def test_print_missing_container_returns_404(client: TestClient) -> None:
    """Граничный случай (RT-008): печать несуществующей ёмкости — 404, не 500."""
    assert client.post("/api/documents/containers/999999/label").status_code == 404
    assert client.get("/api/documents/containers/999999/label").status_code == 404


def test_invoice_shows_only_quantities(client: TestClient, session_factory) -> None:
    """DoD: ф.23а показывает только количества, а не перечень РПО (BR-010)."""
    seed_shipments(
        session_factory,
        {
            FIRST_BARCODE: "Письмо",
            "IN261116000002": "Письмо",
            "IN261116000003": "Посылка",
            "IN261116000004": "Письмо",
        },
    )
    box1 = create_container(client, direction="Москва 101000", kind="ящик")
    box2 = create_container(client, direction="Москва 101000", kind="ящик")
    bag = create_container(client, direction="Москва 101000", kind="мешок")
    add_item(client, box1, FIRST_BARCODE, 1_000)
    add_item(client, box1, "IN261116000002", 1_000)
    add_item(client, box2, "IN261116000004", 1_000)
    add_item(client, bag, "IN261116000003", 1_000)
    close_container(client, box1)
    close_container(client, box2)
    close_container(client, bag)
    # BR-029: закрытие само по себе не включает ёмкость в ф.23а — печатаем ярлыки.
    for container_id in (box1, box2, bag):
        printed = client.post(f"/api/documents/containers/{container_id}/label")
        assert printed.status_code == 200, printed.text
    container_barcodes = {
        c["barcode"] for c in client.get("/api/containers").json()["containers"]
    }

    res = client.get("/api/documents/outgoing-invoice")
    assert res.status_code == 200, res.text
    html = res.text
    # Титул — как в руководстве СИП, без посторонних кодов форм (замечание ревью PR #15)
    assert "Накладная ф.23а" in html
    assert "0-3а-п" not in html
    # Количества по видам ёмкостей и отправлений
    assert "<td>ящик</td><td>2</td>" in html
    assert "<td>мешок</td><td>1</td>" in html
    assert "<td>Письмо</td><td>3</td>" in html
    assert "<td>Посылка</td><td>1</td>" in html
    # Без перечня РПО: ни ШИ отправлений, ни ШИ ёмкостей в накладной нет (BR-010)
    for absent in (
        FIRST_BARCODE,
        "IN261116000002",
        "IN261116000003",
        "IN261116000004",
        *container_barcodes,
    ):
        assert absent not in html


def test_invoice_counts_edge_cases() -> None:
    """Граничные случаи (RT-008) чистой функции количеств: пустая почта, вид не определён, группа РПО."""
    # Пустая исходящая почта — нулевые количества, без ошибок
    assert outgoing_invoice_counts([], []) == ([], [])
    # Группа РПО учитывается как «открыто идущие РПО» (исключение BR-010)
    container_rows, shipment_rows = outgoing_invoice_counts(
        ["группа РПО", "группа РПО", "ящик"],
        [("IN261116000001", "Письмо"), ("IN261116000002", None)],
    )
    assert container_rows == [("открыто идущие РПО", 2), ("ящик", 1)]
    # Вложение без отправления в БД — счёт не теряется, вид помечен
    assert shipment_rows == [("Письмо", 1), ("вид не определён", 1)]


def test_invoice_of_empty_outgoing_renders_zero_totals(client: TestClient) -> None:
    """Граничный случай (RT-008): нет ёмкостей — накладная формируется с нулями."""
    html = client.get("/api/documents/outgoing-invoice").text
    assert "нет" in html
    assert "<th>0</th>" in html
