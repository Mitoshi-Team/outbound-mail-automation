"""Документы: ярлык ёмкости (BR-009, BR-015, BR-016) и накладная ф.23а (BR-010).

Спека: openspec/specs/documents/spec.md — Requirements «Печать ярлыка на каждую
ёмкость», «Повторная печать ярлыка» (SC-006), «Накладная ф.23а», «Обработка
ошибок принтера» (SC-008 — сценарий печати на фронте, vitest).
"""

import asyncio
import re

from datetime import datetime

from fastapi.testclient import TestClient

from app.marks import container_marks
from app.models import Container, Shipment
from app.rendering import (
    WATERMARK_TEXT,
    format_invoice_weight_g,
    format_label_weight_g,
    linear_barcode_svg,
)
from app.routers.documents import (
    INVOICE_GRID_TITLES,
    InvoiceContainerData,
    outgoing_invoice_columns,
)
from app.rendering import render_invoice_html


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
                        origin_flag="Возврат",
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
    """Scenario: Первичная печать ярлыка + «Состав ярлыка по официальному бланку» (BR-009, BR-026).

    Ярлык содержит поля бланка (`reference/Ярлык_бланк.png`): категория,
    отметка, «Куда», масса брутто «кг + г», пломба/тара, ШИ, дата и место
    формирования.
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
    assert "Куда:" in html
    assert "Москва 101000" in html  # направление
    assert "7 кг 000 г" in html  # масса брутто «кг + г» (BR-026, образец «4 кг 032 г»)
    assert "СТРАХОВАЯ" in html  # категория ёмкости (BR-024: письмо 1 класса → страховая)
    assert "1-й класс" in html  # отметка по составу (BR-009)
    assert "Пломба №" in html  # опциональные поля бланка (BR-015)
    assert "Тара №" in html
    assert "дата и место формирования" in html
    assert "Данные вымышленные" in html  # BR-014: пометка сохраняется и при записи экрана
    assert "демо" not in html.casefold()
    assert WATERMARK_TEXT not in html  # первичная печать — без водяного знака


def test_label_weight_in_kg_plus_grams_format() -> None:
    """BR-026: масса брутто ярлыка в формате «кг + г», граммы добиваются до 3 цифр."""
    assert format_label_weight_g(4_032) == "4 кг 032 г"
    assert format_label_weight_g(7_000) == "7 кг 000 г"
    assert format_label_weight_g(0) == "0 кг 000 г"
    assert format_label_weight_g(14_005) == "14 кг 005 г"


# --- Линейный штрихкод Code 128 (ревью PR #29, P1): считывается сканером ---

_BARCODE_RECT = re.compile(
    r'<rect x="([\d.]+)mm" y="[\d.]+mm" width="([\d.]+)mm" height="[\d.]+mm" style="fill:black;"'
)
_MODULE_MM = 0.32


def _decode_code128_svg(svg: str) -> str:
    """Декодер Code 128 для SVG бэкенда: bars → модули → символы → цифры ШИ.

    Проверяет, что штрихкод в печатной форме кодирует ровно тот ШИ, который
    напечатан цифрами (ревью PR #29, P1). Таблицы паттернов — из python-barcode
    (кодируем и декодируем им); независимость проверки — в парсинге SVG и
    восстановлении данных из бар-паттерна.
    """
    import barcode.charsets.code128 as tables

    bars = [(float(x), float(w)) for x, w in _BARCODE_RECT.findall(svg)]
    assert bars, "в SVG нет штрихов штрихкода"
    modules = ""
    previous_end = 0.0
    for index, (x, width) in enumerate(bars):
        if index > 0:
            modules += "0" * round((x - previous_end) / _MODULE_MM)
        modules += "1" * round(width / _MODULE_MM)
        previous_end = x + width
    symbols = (len(modules) - 13) // 11
    assert len(modules) == symbols * 11 + 13, f"неожиданная длина паттерна: {len(modules)}"
    # Символ Stop = 11 модулей таблицы + финальная двойная черта (13 суммарно) —
    # штрихкод не обрезан
    assert modules[-13:] == tables.STOP + "11", modules[-13:]
    values = [tables.CODES.index(modules[i * 11:(i + 1) * 11]) for i in range(symbols)]
    assert values[0] == 105  # Start C: 16 цифр ШИ кодируются парами
    # Контрольная сумма Code 128 — дополнительная защита от порчи паттерна
    checksum = values[-1]
    assert checksum == (105 + sum(i * v for i, v in enumerate(values[:-1]))) % 103
    return "".join(str(v).zfill(2) for v in values[1:-1])


def test_linear_barcode_svg_encodes_same_barcode() -> None:
    """[P1 ревью]: Code 128 SVG декодируется ровно в напечатанный ШИ."""
    assert _decode_code128_svg(linear_barcode_svg("8200000000000007")) == "8200000000000007"


def test_label_prints_linear_barcode_of_container_barcode(client: TestClient) -> None:
    """[P1 ревью]: на ярлыке линейный штрихкод, кодирующий ШИ цифр под ним."""
    container_id = create_container(client)
    container_barcode = client.get(f"/api/containers/{container_id}").json()["barcode"]

    html = client.post(f"/api/documents/containers/{container_id}/label").text

    assert f'<div class="barcode-text">{container_barcode}</div>' in html
    svg = re.search(r"<svg[\s\S]*?</svg>", html)
    assert svg is not None, "на ярлыке нет линейного штрихкода"
    assert _decode_code128_svg(svg.group(0)) == container_barcode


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
    assert "0 кг 000 г" in html  # вес брутто пустой ёмкости — формат «кг + г»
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


def _set_label_formed_at(container_id: int, formed_at: datetime, session_factory) -> None:
    """Прямая запись даты формирования — имитация «печать была раньше» (RT-007)."""

    async def _seed() -> None:
        from sqlalchemy import select

        async with session_factory() as session:
            container = (
                (await session.execute(select(Container).where(Container.id == container_id)))
                .scalars()
                .one()
            )
            container.label_formed_at = formed_at
            await session.commit()

    asyncio.run(_seed())


def test_label_reprint_keeps_formation_date(
    client: TestClient, session_factory
) -> None:
    """[P2 ревью]: перепечатка (в другой день) не меняет дату формирования ярлыка.

    Дата фиксируется первой печатью: повторный POST и GET-перепечатка выводят
    сохранённое значение, а не текущий момент рендера.
    """
    container_id = create_container(client)
    assert client.post(f"/api/documents/containers/{container_id}/label").status_code == 200

    formed_at = datetime(2026, 11, 1, 12, 30, 0)
    _set_label_formed_at(container_id, formed_at, session_factory)

    reprint = client.get(f"/api/documents/containers/{container_id}/label").text
    assert "01.11.2026г. 12:30:00" in reprint

    # Повторная первичная печать дату тоже не перетирает (дата уже зафиксирована)
    reprinted = client.post(f"/api/documents/containers/{container_id}/label").text
    assert "01.11.2026г. 12:30:00" in reprinted


def test_print_missing_container_returns_404(client: TestClient) -> None:
    """Граничный случай (RT-008): печать несуществующей ёмкости — 404, не 500."""
    assert client.post("/api/documents/containers/999999/label").status_code == 404
    assert client.get("/api/documents/containers/999999/label").status_code == 404


def test_invoice_shows_official_columns(client: TestClient, session_factory) -> None:
    """DoD: ф.23а — официальные графы макета, без перечня РПО и ШИ (BR-010, BR-022).

    Три ёмкости с заказным составом → графа «С заказной корр.»; вес графы —
    в кг с тремя знаками (BR-026); пустая графа открытых РПО → «пусто».
    """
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
    # Официальные графы макета в порядке полей 9–20 (BR-022)
    for column in (
        "С отпр. 1 кл.",
        "EMS",
        "Правительственные",
        "Международные",
        "Страховые",
        "С заказной корр.",
        "С простой корр.",
        "С печатью",
        "Порожняя тара",
        "Группа РПО",
        "Всего ёмкостей",
        "Всего РПО, пересылаемых открыто",
    ):
        assert column in html
    # Заказной состав трёх ёмкостей → «С заказной корр.», суммарный вес 4 кг (BR-026)
    assert '<td data-col="С заказной корр.">3</td>' in html
    assert '<td data-col="С заказной корр.">4.000</td>' in html
    assert '<td data-col="Всего ёмкостей">3</td>' in html
    assert ">пусто<" in html  # нулевой вес выводится «пусто» (BR-026)
    # Без перечня РПО: ни ШИ отправлений, ни ШИ ёмкостей в накладной нет (BR-010)
    for absent in (
        FIRST_BARCODE,
        "IN261116000002",
        "IN261116000003",
        "IN261116000004",
        *container_barcodes,
    ):
        assert absent not in html


def test_invoice_rpo_group_with_ems_goes_to_ems_column(
    client: TestClient, session_factory
) -> None:
    """Scenario: Распределение ёмкостей по графам — группа РПО с EMS → «EMS» (BR-022, RT-012).

    Регрессия на главный критерий приёмки: группа РПО с вложенными EMS
    учитывается в графе «EMS», а НЕ в «Гр. РПО»; открыто идущие EMS — только
    в «Всего РПО, пересылаемых открыто». В прототипе группа РПО собирает
    негабарит (BR-004), поэтому EMS-отправление синтетически негабаритное.
    """

    route = {
        "destination_index": "101000",
        "delivery_method": "Наземный",
        "direction": "Москва 101000",
    }

    async def _seed() -> None:
        async with session_factory() as session:
            session.add(
                Shipment(
                    origin_flag="Возврат",
                    barcode=FIRST_BARCODE,
                    mail_kind="Отправление EMS",
                    category="Заказное",
                    weight_g=501_000,
                    destination_index=route["destination_index"],
                    delivery_method=route["delivery_method"],
                )
            )
            await session.commit()

    asyncio.run(_seed())
    group = client.post("/api/containers/rpo-group", json=route)
    assert group.status_code == 200, group.text
    added = client.post(
        f"/api/containers/{group.json()['id']}/items",
        json={"shipment_barcode": FIRST_BARCODE, "weight_g": 501_000},
    )
    assert added.status_code == 200, added.text

    html = client.get("/api/documents/outgoing-invoice").text

    # Проверка по конкретным графам, а не по числу вхождений подстроки
    # (ревью PR #29): EMS-группа — в «EMS», в «Гр. РПО» её нет, оба итога её видят
    assert '<td data-col="EMS">1</td>' in html
    assert '<td data-col="EMS">501.000</td>' in html
    assert '<td data-col="Группа РПО">0</td>' in html
    assert '<td data-col="Группа РПО">пусто</td>' in html
    assert '<td data-col="Всего ёмкостей">1</td>' in html
    assert '<td data-col="Всего ёмкостей">501.000</td>' in html
    assert '<td data-col="Всего РПО, пересылаемых открыто">1</td>' in html
    assert '<td data-col="Всего РПО, пересылаемых открыто">501.000</td>' in html
    assert ">пусто<" in html  # нулевые веса остальных граф — «пусто» (BR-026)
    assert FIRST_BARCODE not in html  # только количества (BR-010)


def test_invoice_columns_distribution() -> None:
    """BR-022: распределение ёмкостей по графам (чистая функция, RT-008).

    Сценарий спеки «Распределение ёмкостей по графам» + все ветки правил
    полей 9–18 официального макета.
    """
    columns = {
        c.title: c
        for c in outgoing_invoice_columns(
            [
                InvoiceContainerData("группа РПО", None, ["Без отметки"], 500, True),
                InvoiceContainerData("группа РПО", None, ["Без отметки"], 700, False),
                InvoiceContainerData("ящик", "EMS", [], 1_000, True),
                InvoiceContainerData("мешок", "сборная", ["Без отметки"], 2_000, False),
                InvoiceContainerData("паллета", "сборная", ["1-й класс"], 3_000, False),
                InvoiceContainerData("ящик", "сборная", ["Правительственная"], 4_000, False),
                InvoiceContainerData("коробка", "сборная", ["Международная"], 5_000, False),
                InvoiceContainerData("контейнер", "с ТМЦ", [], 6_000, False),
                InvoiceContainerData("мешок", "заказная", ["Без отметки"], 7_000, False),
                InvoiceContainerData("коробка", "простая", ["Без отметки"], 8_000, False),
                InvoiceContainerData("мешок", "со счетами и ДМ", [], 9_000, False),
                InvoiceContainerData("паллета", "с порожней тарой", [], 10_000, False),
                InvoiceContainerData("газетная пачка", "с печатью", [], 11_000, False),
                InvoiceContainerData("коробка", "страховая", ["Без отметки"], 12_000, False),
                InvoiceContainerData("ящик", None, ["Без отметки"], 13_000, False),
            ],
            [("Отправление EMS", 500), ("Письмо", 700), ("Письмо", 0)],
        )
    }

    assert columns["EMS"].count == 2  # группа РПО с EMS + ёмкость категории EMS
    assert columns["EMS"].weight_g == 1_500
    assert columns["Группа РПО"].count == 1  # группа без EMS
    assert columns["С отпр. 1 кл."].count == 1  # сборная с отметкой «1-й класс»
    assert columns["Правительственные"].count == 1
    assert columns["Международные"].count == 1
    # Сборная без отметок + ТМЦ + страховая + категория не определена
    assert columns["Страховые"].count == 4
    assert columns["С заказной корр."].count == 1
    assert columns["С простой корр."].count == 2  # простая + со счетами и ДМ
    assert columns["Порожняя тара"].count == 1
    assert columns["С печатью"].count == 1
    # Итоговые графы — по всем ёмкостям и открытым отправлениям (в т.ч. EMS открыто)
    assert columns["Всего ёмкостей"].count == 15
    assert columns["Всего ёмкостей"].weight_g == 92_200
    assert columns["Всего РПО, пересылаемых открыто"].count == 3
    assert columns["Всего РПО, пересылаемых открыто"].weight_g == 1_200


def test_invoice_columns_empty_outgoing() -> None:
    """Граничный случай (RT-008): пустая исходящая почта — нулевые графы без ошибок."""
    columns = outgoing_invoice_columns([], [])
    assert [c.count for c in columns] == [0] * 12
    assert [c.weight_g for c in columns] == [0] * 12


def test_invoice_weight_format_is_kg_with_three_decimals() -> None:
    """BR-026: вес в ф.23а — кг с тремя знаками; нулевой выводится «пусто»."""
    assert format_invoice_weight_g(4_000) == "4.000"
    assert format_invoice_weight_g(200) == "0.200"
    assert format_invoice_weight_g(0) == "пусто"
    assert format_invoice_weight_g(500_001) == "500.001"


def test_invoice_of_empty_outgoing_renders_zero_totals(client: TestClient) -> None:
    """Граничный случай (RT-008): нет ёмкостей — накладная формируется с нулями."""
    html = client.get("/api/documents/outgoing-invoice").text
    assert "Накладная ф.23а" in html
    assert "Всего ёмкостей" in html
    assert '<td data-col="Всего ёмкостей">0</td>' in html
    assert '>пусто<' in html  # веса граф — «пусто» (BR-026)


def test_invoice_grid_fits_print_page() -> None:
    """[P1 ревью]: 12 граф ф.23а не выталкиваются за печатную область A4/Letter.

    Автоширина таблицы выталкивала итоговые графы за лист в PDF (Edge, A4/Letter).
    Гарантия вёрстки: фиксированная раскладка + перенос длинных заголовков в
    любую точку — колонки не превышают печатную область. Сверку реального PDF
    («все 12 граф видны в диалоге печати») выполняет человек на ревью.
    """
    columns = outgoing_invoice_columns(
        [InvoiceContainerData("ящик", "заказная", ["Без отметки"], 4_000, False)], []
    )
    html = render_invoice_html(columns=columns, trip_destination="108970 Тестовый пункт")
    assert "table-layout: fixed" in html
    assert "overflow-wrap: anywhere" in html
    for title in (*INVOICE_GRID_TITLES, "Всего ёмкостей", "Всего РПО, пересылаемых открыто"):
        assert title in html


# Issue #31: подтверждение вывоза (спека documents, «Подтверждение вывоза», BR-012)
def _printed_container(client: TestClient, session_factory, barcode: str = FIRST_BARCODE) -> int:
    """Сформированная ёмкость: ярлык напечатан — почта попадает в ф.23а (BR-029)."""
    seed_shipments(session_factory, {barcode: "Письмо"})
    container_id = create_container(client)
    add_item(client, container_id, barcode, 1_000)
    close_container(client, container_id)
    assert client.post(f"/api/documents/containers/{container_id}/label").status_code == 200
    return container_id


def test_dispatch_marks_only_formed_containers(client: TestClient, session_factory) -> None:
    """WHEN оператор подтверждает передачу THEN сформированные ёмкости — «вывезены».
    Черновик (без ярлыка) не трогается (RT-001, BR-029)."""
    printed = _printed_container(client, session_factory)
    draft = create_container(client)

    res = client.post("/api/documents/dispatch")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["containers_count"] == 1
    assert body["already_dispatched"] is False
    assert body["dispatched_at"] is not None

    by_id = {c["id"]: c for c in client.get("/api/containers").json()["containers"]}
    assert by_id[printed]["status"] == "dispatched"
    assert by_id[printed]["dispatched_at"] == body["dispatched_at"]
    assert by_id[draft]["status"] == "open"
    assert by_id[draft]["dispatched_at"] is None


def test_repeated_dispatch_is_idempotent(client: TestClient, session_factory) -> None:
    """Повтор подтверждения не меняет состояние и дату рейса (RS-012)."""
    _printed_container(client, session_factory)
    first = client.post("/api/documents/dispatch")
    assert first.status_code == 200, first.text
    state_before = client.get("/api/containers").json()["containers"]

    second = client.post("/api/documents/dispatch")
    assert second.status_code == 200, second.text
    assert second.json()["already_dispatched"] is True
    assert second.json()["dispatched_at"] == first.json()["dispatched_at"]
    assert client.get("/api/containers").json()["containers"] == state_before


def test_dispatch_of_new_trip_does_not_rewrite_previous_date(client: TestClient, session_factory) -> None:
    """Ёмкости, сформированные после первого рейса, вывозятся следующим; дата
    первого рейса не перезаписывается (RS-018 — дата фиксируется первой операцией)."""
    first_container = _printed_container(client, session_factory, FIRST_BARCODE)
    first = client.post("/api/documents/dispatch").json()
    second_container = _printed_container(client, session_factory, "IN261116000002")

    next_trip = client.post("/api/documents/dispatch")
    assert next_trip.status_code == 200, next_trip.text
    assert next_trip.json()["containers_count"] == 1
    assert next_trip.json()["already_dispatched"] is False

    by_id = {c["id"]: c for c in client.get("/api/containers").json()["containers"]}
    assert by_id[first_container]["dispatched_at"] == first["dispatched_at"]
    assert by_id[second_container]["dispatched_at"] == next_trip.json()["dispatched_at"]


def test_reprint_after_dispatch_is_allowed(client: TestClient, session_factory) -> None:
    """После вывоза перепечатка ярлыка/накладной разрешена (tasks.md #31)."""
    container_id = _printed_container(client, session_factory)
    assert client.post("/api/documents/dispatch").status_code == 200

    assert client.get(f"/api/documents/containers/{container_id}/label").status_code == 200
    assert client.get("/api/documents/outgoing-invoice").status_code == 200


def test_dispatch_includes_open_rpo_group(client: TestClient, session_factory) -> None:
    """Открытая группа РПО не имеет ярлыка, но учитывается в ф.23а (BR-029) и вывозе."""
    route = {
        "destination_index": "101000",
        "delivery_method": "Наземный",
        "direction": "Москва 101000",
    }
    group = client.post("/api/containers/rpo-group", json=route)
    assert group.status_code == 200, group.text

    res = client.post("/api/documents/dispatch")
    assert res.status_code == 200, res.text
    assert res.json()["containers_count"] == 1
    document = next(
        item for item in client.get("/api/documents").json()["items"]
        if item["container_id"] == group.json()["id"]
    )
    assert document["status"] == "dispatched"
    assert document["dispatched_at"] == res.json()["dispatched_at"]

def test_dispatch_and_invoice_exclude_unrouted_rpo_and_preserve_history(client, session_factory):
    printed = _printed_container(client, session_factory)
    draft = client.post("/api/containers/rpo-group")
    assert draft.status_code == 200, draft.text
    draft_id = draft.json()["id"]

    invoice = client.post("/api/documents/outgoing-invoice")
    assert '<td data-col="Всего ёмкостей">1</td>' in invoice.text
    saved = next(item for item in client.get("/api/documents").json()["items"]
                 if item["document_type"] == "invoice")
    result = client.post("/api/documents/dispatch").json()
    assert result["container_ids"] == [printed]
    assert result["containers_count"] == 1
    assert client.get(f"/api/containers/{draft_id}").json()["dispatched_at"] is None
    history = [item for item in client.get("/api/documents").json()["items"]
               if item["document_type"] == "invoice"]
    assert len(history) == 1
    assert history[0]["number"] == saved["number"]
    assert history[0]["status"] == "dispatched"
    assert history[0]["dispatched_at"] == result["dispatched_at"]
    copy = client.get(f"/api/documents/outgoing-invoice/{saved['invoice_id']}")
    assert saved["number"] in copy.text
    assert '<td data-col="Всего ёмкостей">1</td>' in copy.text
    assert '<td data-col="Всего ёмкостей">0</td>' in client.get("/api/documents/outgoing-invoice").text
