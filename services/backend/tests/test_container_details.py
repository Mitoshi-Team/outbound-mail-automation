"""Реквизиты ёмкости и негабарит (change #10).

Спека: openspec/specs/containers/spec.md — Requirements «Реквизиты ёмкости»
(сценарии «Закрытие с полными реквизитами», «Неполные реквизиты», «Сохранение
реквизитов»), «Виртуальные ёмкости для негабарита» (SC-010, BR-004); брутто —
BR-015. DoD issue #10: реквизиты видны после перезагрузки, негабарит уходит
в группу РПО с ф.16, закрытая ёмкость не принимает отправления.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.models import Container, Shipment
from app.reference import PHYSICAL_MAX_WEIGHT_G
from app.rendering import WATERMARK_TEXT

FULL_DETAILS = {
    "destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000",
    "content_kind": "С рег. отправлениями",
    "tara_model": "П-II-01",
    "tara_number": "00417731",
    "seal_number": "543210",
    "tara_weight_g": 500,
}


def create_container(client: TestClient, **extra) -> int:
    res = client.post("/api/containers", json={"container_kind": "ящик", **extra})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def seed_shipment(session_factory, barcode: str, weight_g: int) -> None:
    async def _seed() -> None:
        async with session_factory() as session:
            # merge: отдельные сценарии уточняют вес предзаполненного отправления
            await session.merge(
                Shipment(
                    origin_flag="Возврат",
                    barcode=barcode,
                    mail_kind="Посылка",
                    category="Заказное",
                    weight_g=weight_g,
                    destination_index="101000", delivery_method="Наземный",
                )
            )
            await session.commit()

    asyncio.run(_seed())


@pytest.fixture(autouse=True)
def seed_default_shipments(session_factory) -> None:
    seed_shipment(session_factory, "IN261116000001", 1_000)
    seed_shipment(session_factory, "IN261116000002", 1_000)


def test_details_saved_and_visible_after_reload(client: TestClient) -> None:
    """Scenario: Сохранение реквизитов — DoD: видны на ёмкости после перезагрузки."""
    container_id = create_container(client)

    res = client.put(f"/api/containers/{container_id}/details", json=FULL_DETAILS)
    assert res.status_code == 200, res.text

    # Новый запрос = «перезагрузка»: реквизиты приходят из БД, а не из формы
    body = client.get(f"/api/containers/{container_id}").json()
    for field, value in FULL_DETAILS.items():
        assert body[field] == value, field


def test_details_partial_update_keeps_other_fields(client: TestClient) -> None:
    """Частичное обновление: None/не переданные поля не затираются (дозаполнение)."""
    container_id = create_container(client, tara_model="П-II-01")

    res = client.put(
        f"/api/containers/{container_id}/details", json={"content_kind": "С ТМЦ"}
    )
    assert res.status_code == 200, res.text
    body = client.get(f"/api/containers/{container_id}").json()
    assert body["content_kind"] == "С ТМЦ"
    assert body["tara_model"] == "П-II-01"


def test_details_recalculate_gross_weight(client: TestClient) -> None:
    """BR-015: брутто = тара + вложения — смена тары пересчитывает вес корректно."""
    container_id = create_container(client, tara_weight_g=500)
    client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 4_000},
    )

    res = client.put(
        f"/api/containers/{container_id}/details", json={"tara_weight_g": 800}
    )
    assert res.status_code == 200, res.text
    body = client.get(f"/api/containers/{container_id}").json()
    assert body["tara_weight_g"] == 800
    assert body["weight_g"] == 4_800  # 800 тара + 4000 вложения, а не 4500 + ошибка


def test_details_kind_change_applies_reference_limit(client: TestClient) -> None:
    """RS-015 (ревью PR #19): смена вида тары переносит справочный лимит (BR-003) —
    паллета, «переделанная» в ящик, не сохраняет 500-килограммовый лимит."""
    container_id = create_container(client, container_kind="паллета")  # лимит 500 кг

    res = client.put(
        f"/api/containers/{container_id}/details", json={"container_kind": "ящик"}
    )
    assert res.status_code == 200, res.text
    body = client.get(f"/api/containers/{container_id}").json()
    assert body["container_kind"] == "ящик"
    assert body["max_weight_g"] == 10_000  # справочный лимит нового вида


def test_details_kind_change_unknown_kind_rejected(client: TestClient) -> None:
    """RS-015: вид тары вне справочника — та же 422, что при создании (BR-003)."""
    container_id = create_container(client)
    res = client.put(
        f"/api/containers/{container_id}/details", json={"container_kind": "рюкзак"}
    )
    assert res.status_code == 422
    assert "рюкзак" in res.json()["detail"]


def test_details_tara_change_over_limit_rejected(client: TestClient) -> None:
    """RS-015 (ревью PR #19): брутто с новой тарой сверх лимита — 409 до сохранения,
    состояние ёмкости не меняется (RT-008)."""
    container_id = create_container(client)
    client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 9_000},
    )

    res = client.put(
        f"/api/containers/{container_id}/details", json={"tara_weight_g": 2_000}
    )
    assert res.status_code == 409
    assert "Переполнение" in res.json()["detail"]
    body = client.get(f"/api/containers/{container_id}").json()
    assert body["tara_weight_g"] == 0  # изменение не «протекло»
    assert body["weight_g"] == 9_000


def test_details_tara_exactly_at_limit_accepted(client: TestClient) -> None:
    """Граничный случай (RT-008): брутто ровно на лимите — реквизиты принимаются."""
    container_id = create_container(client)
    client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 9_500},
    )

    res = client.put(
        f"/api/containers/{container_id}/details", json={"tara_weight_g": 500}
    )
    assert res.status_code == 200, res.text
    body = client.get(f"/api/containers/{container_id}").json()
    assert body["weight_g"] == 10_000


def test_details_of_closed_container_rejected(client: TestClient) -> None:
    """Сценарий «Реквизиты закрытой ёмкости не изменяются»: 409 после /close."""
    container_id = create_container(client, **FULL_DETAILS)
    assert client.post(f"/api/containers/{container_id}/close").status_code == 200

    res = client.put(
        f"/api/containers/{container_id}/details", json={"tara_model": "другая"}
    )
    assert res.status_code == 409
    assert "закрыта" in res.json()["detail"].lower()


def test_close_blocked_with_missing_fields_listed(client: TestClient) -> None:
    """Сценарий: Неполные реквизиты — 409 с перечнем недостающих полей."""
    container_id = create_container(client)  # без content_kind и модели тары

    res = client.post(f"/api/containers/{container_id}/close")
    assert res.status_code == 409
    detail = res.json()["detail"]
    assert "Неполные реквизиты" in detail
    assert "вид вложения" in detail and "модель тары" in detail

    # Ёмкость осталась открытой — запрет, а не молчаливое закрытие (RT-008)
    assert client.get(f"/api/containers/{container_id}").json()["status"] == "open"


def test_close_with_full_requisites_passes(client: TestClient) -> None:
    """Сценарий: Закрытие ёмкости с полными реквизитами — передача в документы."""
    container_id = create_container(client, **FULL_DETAILS)

    res = client.post(f"/api/containers/{container_id}/close")
    assert res.status_code == 200, res.text
    assert client.get(f"/api/containers/{container_id}").json()["status"] == "closed"


def test_close_repeated_returns_same_reason(client: TestClient) -> None:
    """RS-012: повторное закрытие — идемпотентный 409, второго эффекта нет."""
    container_id = create_container(client, **FULL_DETAILS)
    assert client.post(f"/api/containers/{container_id}/close").status_code == 200

    res = client.post(f"/api/containers/{container_id}/close")
    assert res.status_code == 409
    assert client.get(f"/api/containers/{container_id}").json()["status"] == "closed"


def test_content_kind_outside_reference_rejected(client: TestClient) -> None:
    """RSec-003: вид вложения — только значения справочника, мусор отклоняется."""
    container_id = create_container(client)
    res = client.put(
        f"/api/containers/{container_id}/details", json={"content_kind": "всякая всячина"}
    )
    assert res.status_code == 422
    assert "всякая всячина" in res.json()["detail"]


def test_negative_tara_weight_rejected(client: TestClient) -> None:
    """RSec-003: отрицательная масса тары невозможна физически — отклонение на границе."""
    res = client.post(
        "/api/containers",
        json={"container_kind": "ящик", "tara_weight_g": -1},
    )
    assert res.status_code == 422


def test_oversize_shipment_flag(client: TestClient, session_factory) -> None:
    """Сценарий: Флаг негабарита на отправлении (BR-004) — тяжелее физического максимума."""
    seed_shipment(session_factory, "IN261116000001", PHYSICAL_MAX_WEIGHT_G + 1)
    seed_shipment(session_factory, "IN261116000002", PHYSICAL_MAX_WEIGHT_G)

    heavy = client.get("/api/shipments/IN261116000001").json()
    assert heavy["oversize"] is True
    # Граничный случай (RT-008): ровно на максимуме физической тары — ещё не негабарит
    border = client.get("/api/shipments/IN261116000002").json()
    assert border["oversize"] is False


def test_rpo_group_created_without_limit_and_reused(client: TestClient) -> None:
    """Сценарий: Группа РПО без лимита (BR-003/BR-004); RS-012 — открытая группа одна."""
    first = client.post("/api/containers/rpo-group")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["container_kind"] == "группа РПО"
    assert body["max_weight_g"] is None
    assert body["tara_model"] == "Без тары"  # руководство СИП п. 3.1.2.3
    assert body["content_kind"] == "С рег. отправлениями"

    second = client.post("/api/containers/rpo-group")
    assert second.status_code == 200, second.text
    assert second.json()["id"] == body["id"]  # переиспользована, дубля нет

    # После закрытия группы новая операция создаёт следующую группу
    assert client.put(f"/api/containers/{body['id']}/details", json={"destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000"}).status_code == 200
    assert client.post(f"/api/containers/{body['id']}/close").status_code == 200
    third = client.post("/api/containers/rpo-group")
    assert third.json()["id"] != body["id"]


def test_oversize_fits_rpo_group_but_not_box(client: TestClient, session_factory) -> None:
    """Сценарий: Негабаритное отправление — в группу РПО принимается без лимита (BR-004)."""
    seed_shipment(session_factory, "IN261116000001", PHYSICAL_MAX_WEIGHT_G + 7_000)
    group = client.post("/api/containers/rpo-group", json={"destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000"}).json()

    res = client.post(
        f"/api/containers/{group['id']}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": PHYSICAL_MAX_WEIGHT_G + 7_000},
    )
    assert res.status_code == 200, res.text
    body = client.get(f"/api/containers/{group['id']}").json()
    assert body["weight_g"] == PHYSICAL_MAX_WEIGHT_G + 7_000
    assert [i["barcode"] for i in body["items"]] == ["IN261116000001"]


def test_f16_lists_group_items_with_watermark_on_reprint(
    client: TestClient, session_factory
) -> None:
    """Сценарий: Негабаритное отправление — ф.16 формируется на группу (BR-004).

    Первичная печать POST — без водяного знака, повторная GET — с ним (BR-016).
    """
    seed_shipment(session_factory, "IN261116000001", PHYSICAL_MAX_WEIGHT_G + 1_000)
    group = client.post("/api/containers/rpo-group", json={"destination_index": "101000", "delivery_method": "Наземный", "direction": "Москва 101000"}).json()
    client.post(
        f"/api/containers/{group['id']}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": PHYSICAL_MAX_WEIGHT_G + 1_000},
    )

    first = client.post(f"/api/documents/containers/{group['id']}/f16")
    assert first.status_code == 200, first.text
    html = first.text
    assert "Накладная ф.16" in html
    assert "IN261116000001" in html  # ф.16 содержит ШИ открытых РПО
    assert "Посылка" in html  # вид отправления
    assert WATERMARK_TEXT not in html

    reprint = client.get(f"/api/documents/containers/{group['id']}/f16")
    assert reprint.status_code == 200, reprint.text
    assert WATERMARK_TEXT in reprint.text  # BR-016


def test_rpo_group_not_creatable_via_regular_create(client: TestClient) -> None:
    """RS-012 (ревью PR #19): обходной путь создания группы — только через /rpo-group."""
    res = client.post(
        "/api/containers", json={"category": "сборная", "container_kind": "группа РПО"}
    )
    assert res.status_code == 409
    assert "rpo-group" in res.json()["detail"]


def test_rpo_group_not_creatable_via_details(client: TestClient) -> None:
    """RS-012 (ревью PR #19): смена вида тары на «группа РПО» — тот же запрет."""
    container_id = create_container(client)
    res = client.put(
        f"/api/containers/{container_id}/details", json={"container_kind": "группа РПО"}
    )
    assert res.status_code == 409
    assert "rpo-group" in res.json()["detail"]


def test_rpo_group_unique_index_enforced_in_db(session_factory) -> None:
    """RS-012 (ревью PR #19): инвариант «открытая группа РПО одна» держит БД —
    вторая открытая группа невозможна физически (partial unique index)."""

    async def _seed_two() -> None:
        async with session_factory() as session:
            session.add(
                Container(
                    category=None,
                    container_kind="группа РПО",
                    content_kind="С рег. отправлениями",
                    tara_model="Без тары",
                    max_weight_g=None,
                    status="open",
                )
            )
            await session.commit()
        async with session_factory() as session:
            session.add(
                Container(
                    category=None,
                    container_kind="группа РПО",
                    content_kind="С рег. отправлениями",
                    tara_model="Без тары",
                    max_weight_g=None,
                    status="open",
                )
            )
            try:
                await session.commit()
                raise AssertionError("вторая открытая группа прошла мимо uq_one_open_rpo_group")
            except IntegrityError:
                await session.rollback()

    asyncio.run(_seed_two())


def test_rpo_group_race_reuses_existing_row(client: TestClient, session_factory) -> None:
    """RS-012 (ревью PR #19): запрос при уже созданной группе переиспользует
    строку победителя — двух открытых групп нет ни при каком порядке вызовов."""

    async def _seed() -> None:
        async with session_factory() as session:
            session.add(
                Container(
                    category=None,
                    container_kind="группа РПО",
                    content_kind="С рег. отправлениями",
                    tara_model="Без тары",
                    max_weight_g=None,
                    status="open",
                )
            )
            await session.commit()

    asyncio.run(_seed())

    res = client.post("/api/containers/rpo-group")
    assert res.status_code == 200, res.text
    open_groups = [
        c
        for c in client.get("/api/containers").json()["containers"]
        if c["container_kind"] == "группа РПО" and c["status"] == "open"
    ]
    assert len(open_groups) == 1


def test_regular_shipment_rejected_for_rpo_group(client: TestClient) -> None:
    """BR-004/SC-010: в группу РПО группируются только негабаритные отправления."""
    group = client.post("/api/containers/rpo-group").json()
    res = client.post(
        f"/api/containers/{group['id']}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": 1_000},
    )
    assert res.status_code == 409
    assert "негабарит" in res.json()["detail"]


def test_f16_rejected_for_regular_container(client: TestClient) -> None:
    """Граничный случай (RT-008): ф.16 — только на группу РПО, для ёмкости — ярлык."""
    container_id = create_container(client, **FULL_DETAILS)
    res = client.get(f"/api/documents/containers/{container_id}/f16")
    assert res.status_code == 409
    assert "РПО" in res.json()["detail"]


def test_label_rejected_for_rpo_group(client: TestClient) -> None:
    """Граничный случай (RT-008): у группы РПО нет ярлыка — печатается ф.16 (BR-004)."""
    group = client.post("/api/containers/rpo-group").json()
    res = client.post(f"/api/documents/containers/{group['id']}/label")
    assert res.status_code == 409
    assert "ф.16" in res.json()["detail"]


def test_details_whitespace_requisitions_normalized(client: TestClient) -> None:
    """Регрессия ревью PR #19 (п.3): пробельная модель тары не сохраняется «как есть» —
    поле очищается в NULL, обязательность на закрытии обхода не находит."""
    container_id = create_container(client, content_kind="С рег. отправлениями")

    res = client.put(
        f"/api/containers/{container_id}/details", json={"tara_model": "   "}
    )
    assert res.status_code == 200, res.text
    assert client.get(f"/api/containers/{container_id}").json()["tara_model"] is None

    # Реквизит фактически пуст — закрытие блокируется с перечнем
    res = client.post(f"/api/containers/{container_id}/close")
    assert res.status_code == 409
    assert "модель тары" in res.json()["detail"]


def test_close_blocks_whitespace_requisites_from_legacy_rows(
    client: TestClient, session_factory
) -> None:
    """Регрессия ревью PR #19 (п.3): обязательность реквизитов — и для старых
    записей: пробельный вид тары в БД блокирует закрытие."""

    async def _seed() -> None:
        async with session_factory() as session:
            session.add(
                Container(
                    category="заказная",
                    container_kind="ящик",
                    content_kind="  ",
                    tara_model="   ",
                    status="open",
                )
            )
            await session.commit()

    asyncio.run(_seed())

    res = client.post("/api/containers/1/close")
    assert res.status_code == 409
    detail = res.json()["detail"]
    assert "вид вложения" in detail and "модель тары" in detail


def test_create_normalizes_blank_strings(client: TestClient) -> None:
    """Пробельные реквизиты → NULL; ручная категория и пустой вид отклоняются."""
    res = client.post(
        "/api/containers",
        json={
            "container_kind": " ящик ",
            "content_kind": "   ",
            "tara_model": "  ",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["category"] is None  # BR-024 ждёт первый состав
    assert body["container_kind"] == "ящик"
    assert body["content_kind"] is None
    assert body["tara_model"] is None

    res = client.post(
        "/api/containers", json={"category": "   ", "container_kind": "ящик"}
    )
    assert res.status_code == 422
    assert "автоматически" in res.json()["detail"]

    res = client.post("/api/containers", json={"container_kind": "   "})
    assert res.status_code == 422
    assert "обязателен" in res.json()["detail"]


# --- Issue #23: смена параметров непустой ёмкости очищает вложения -----------
# Спека-дельта: openspec/changes/23-container-param-change/ — Requirement
# «Смена параметров непустой ёмкости» (руководство СИП 3.1.2).


def set_label_printed(session_factory, container_id: int) -> None:
    async def _seed() -> None:
        async with session_factory() as session:
            container = await session.get(Container, container_id)
            container.label_printed = True
            await session.commit()

    asyncio.run(_seed())


def add_weight_item(client: TestClient, container_id: int, weight_g: int = 4_000) -> None:
    res = client.post(
        f"/api/containers/{container_id}/items",
        json={"shipment_barcode": "IN261116000001", "weight_g": weight_g},
    )
    assert res.status_code == 200, res.text


def test_details_param_change_confirmed_clears_items_and_resets_label(
    client: TestClient, session_factory
) -> None:
    """Scenario: Смена параметров с подтверждением — вложения исключены,
    брутто = тара, «ярлык напечатан» сброшен."""
    container_id = create_container(client, tara_weight_g=500)
    add_weight_item(client, container_id)
    set_label_printed(session_factory, container_id)

    unconfirmed = client.put(
        f"/api/containers/{container_id}/details", json={"content_kind": "С ТМЦ"}
    )
    assert unconfirmed.status_code == 409
    assert "исключит" in unconfirmed.json()["detail"]
    before = client.get(f"/api/containers/{container_id}").json()
    assert len(before["items"]) == 1
    assert before["label_printed"] is True

    res = client.put(
        f"/api/containers/{container_id}/details",
        json={"content_kind": "С ТМЦ", "confirm_clear_items": True},
    )
    assert res.status_code == 200, res.text
    body = client.get(f"/api/containers/{container_id}").json()
    assert body["content_kind"] == "С ТМЦ"
    assert body["category"] == "с ТМЦ"  # BR-024 по виду вложения, состав пуст
    assert body["items"] == []
    assert body["weight_g"] == 500  # брутто = масса тары
    assert body["label_printed"] is False


def test_details_tara_model_change_confirmed_clears_items(client: TestClient) -> None:
    """Issue #23: модель тары входит в тройку параметров, очищающих состав."""
    container_id = create_container(client, tara_model="П-II-01")
    add_weight_item(client, container_id)

    unconfirmed = client.put(
        f"/api/containers/{container_id}/details", json={"tara_model": "П-II-02"}
    )
    assert unconfirmed.status_code == 409

    res = client.put(
        f"/api/containers/{container_id}/details",
        json={"tara_model": "П-II-02", "confirm_clear_items": True},
    )
    assert res.status_code == 200, res.text
    body = client.get(f"/api/containers/{container_id}").json()
    assert body["tara_model"] == "П-II-02"
    assert body["items"] == []
    assert body["category"] is None


def test_details_other_fields_keep_items_without_confirmation(client: TestClient) -> None:
    """Scenario: Параметры не менялись — прочие реквизиты не трогают состав."""
    container_id = create_container(client)
    add_weight_item(client, container_id)

    res = client.put(
        f"/api/containers/{container_id}/details",
        json={"tara_number": "00417731", "seal_number": "543210"},
    )
    assert res.status_code == 200, res.text
    body = client.get(f"/api/containers/{container_id}").json()
    assert body["tara_number"] == "00417731"
    assert len(body["items"]) == 1
    assert body["weight_g"] == 4_000


def test_details_confirm_flag_without_param_change_keeps_items(client: TestClient) -> None:
    """Подтверждение без фактической смены параметров не чистит состав
    (защита от случайного confirm_clear_items в запросе)."""
    container_id = create_container(client)
    add_weight_item(client, container_id)

    res = client.put(
        f"/api/containers/{container_id}/details",
        json={"tara_number": "00417731", "confirm_clear_items": True},
    )
    assert res.status_code == 200, res.text
    assert len(client.get(f"/api/containers/{container_id}").json()["items"]) == 1


def test_details_param_change_on_empty_container_needs_no_confirmation(
    client: TestClient,
) -> None:
    """Пустая ёмкость: смена параметров без подтверждения — чистить нечего."""
    container_id = create_container(client)

    res = client.put(
        f"/api/containers/{container_id}/details",
        json={"content_kind": "С ТМЦ", "container_kind": "мешок"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["content_kind"] == "С ТМЦ"
    assert body["container_kind"] == "мешок"


def test_details_confirmed_clear_rejected_when_tara_over_new_limit(
    client: TestClient,
) -> None:
    """RT-008: тара сверх нового лимита — 409 до очистки; состав и реквизиты
    остаются прежними (атомарность отказа)."""
    container_id = create_container(client, container_kind="паллета")  # лимит 500 кг
    add_weight_item(client, container_id, 1_000)

    res = client.put(
        f"/api/containers/{container_id}/details",
        json={
            "container_kind": "ящик",  # лимит 10 кг
            "tara_weight_g": 20_000,
            "confirm_clear_items": True,
        },
    )
    assert res.status_code == 409
    assert "Переполнение" in res.json()["detail"]

    body = client.get(f"/api/containers/{container_id}").json()
    assert body["container_kind"] == "паллета"
    assert body["max_weight_g"] == 500_000
    assert body["tara_weight_g"] == 0
    assert len(body["items"]) == 1
    assert body["weight_g"] == 1_000
