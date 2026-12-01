from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.sendability import check_sendability
from app.models import Container, ContainerItem, Shipment
from app.reference import (
    CATEGORY_OPTIONS,
    CONTENT_KIND_OPTIONS,
    KIND_MAX_WEIGHT_G,
    RPO_GROUP_CATEGORY,
    RPO_GROUP_KIND,
    RPO_GROUP_TARA_MODEL,
    attachment_rejection,
    canonical_category,
    category_form_allowed,
    composition_rejection,
    derive_container_category,
    is_oversize_weight_g,
)
from app.routers.dispatch_plan import NO_ROUTE, check_direction, demo_index
from app.schemas import ContainerDetailsIn, ContainerItemOut, ContainerOut, ContainersListOut

router = APIRouter(prefix="/api/containers", tags=["2. Формирование ёмкостей"])


# RS-010: конфигурационные константы формирования ёмкостей
# Префикс ШИ ёмкости: ШИ ёмкости — 16 цифр (BR-007); структура ШПИ из РТМ-0030Е
# для прототипа не воспроизводится — сервисный префикс «82» + id с ведущими
# нулями, уникальность гарантируется PK (см. generate_container_barcode).
CONTAINER_BARCODE_PREFIX = "82"
CONTAINER_BARCODE_DIGITS = 16

# Спека containers, «Реквизиты ёмкости»: закрывать можно только с полными
# обязательными реквизитами. Номер тары и пломбы — «если имеются» (опциональны).
REQUIRED_FOR_CLOSE: dict[str, str] = {
    "content_kind": "вид вложения",
    "tara_model": "модель тары",
}


class ContainerIn(BaseModel):
    # Старое поле оставлено в схеме для понятной 422 старым клиентам: категория
    # больше не задаётся вручную при создании, а вычисляется по BR-024.
    category: str | None = None
    container_kind: str  # мешок / ящик / коробка / контейнер / паллета...
    # Направление — выбор оператора из плана направлений (BR-002, BR-018)
    destination_index: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    delivery_method: str | None = Field(default=None, max_length=50)
    direction: str | None = Field(default=None, max_length=255)
    # Вид вложения определяет алгоритм категории; у legacy-записей может быть NULL
    content_kind: str | None = None
    tara_model: str | None = None
    tara_number: str | None = None
    seal_number: str | None = None
    tara_weight_g: int = Field(default=0, ge=0)  # масса тары (БР-015)
    max_weight_g: int | None = None


class ItemIn(BaseModel):
    shipment_barcode: str
    weight_g: int


def generate_container_barcode(container_id: int) -> str:
    """ШИ ёмкости — 16 цифр (BR-007); детерминирован по PK, перепечатка его не меняет."""
    return f"{CONTAINER_BARCODE_PREFIX}{container_id:0{CONTAINER_BARCODE_DIGITS - len(CONTAINER_BARCODE_PREFIX)}d}"


def _clean_str(value: str | None) -> str | None:
    """Ревью PR #19 (п.3): пустая/пробельная строка — это «реквизит не указан»:
    сохраняется как NULL, а не как «   » (иначе обходится обязательность на закрытии)."""
    if value is None or not value.strip():
        return None
    return value.strip()


def _validate_content_kind(content_kind: str | None) -> None:
    """RSec-003: вид вложения — только значения справочника, ручной ввод исключён."""
    if content_kind is not None and content_kind not in CONTENT_KIND_OPTIONS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Неизвестный вид вложения «{content_kind}» — выберите значение из справочника"
            ),
        )


async def _get_container_locked(container_id: int, session: AsyncSession) -> Container | None:
    """Единая точка чтения ёмкости для мутаций (правка реквизитов, вложение,
    закрытие): блокировка строки до конца транзакции. Ревью PR #19 (п.1):
    правка тары и вложение считали брутто по разным снимкам — сумма терялась.
    FOR UPDATE поддержан PostgreSQL; SQLite (unit-тесты) его не рендерит —
    параллельность проверяет интеграционный тест на PG."""
    result = await session.execute(
        select(Container).where(Container.id == container_id).with_for_update()
    )
    return result.scalar_one_or_none()


def _dispatched_reason(container: Container) -> str | None:
    """Причина отказа мутации после вывоза (change #31, BR-028) — до общих
    проверок статуса, чтобы оператор видел настоящую причину, а не «закрыта»."""
    if container.dispatched_at is not None or container.status == "dispatched":
        return "Почта передана водителю — состав и реквизиты ёмкости менять нельзя (BR-028)"
    return None


def missing_requisites(container: Container) -> list[str]:
    """Перечень недостающих обязательных реквизитов (спека containers, «Неполные
    реквизиты»). Пустая/пробельная строка в старых записях = реквизит отсутствует
    (ревью PR #19, п.3: «обязательность — в том числе для имеющихся записей»)."""
    return [
        title
        for field, title in REQUIRED_FOR_CLOSE.items()
        if not (value := getattr(container, field, None)) or not str(value).strip()
    ]


def to_dict(c: Container, items: list[ContainerItem]) -> ContainerOut:
    return ContainerOut(
        id=c.id,
        barcode=c.barcode,
        direction=c.direction,
        destination_index=c.destination_index,
        delivery_method=c.delivery_method,
        category=c.category,
        container_kind=c.container_kind,
        content_kind=c.content_kind,
        tara_model=c.tara_model,
        tara_number=c.tara_number,
        seal_number=c.seal_number,
        tara_weight_g=c.tara_weight_g,
        weight_g=c.weight_g,
        max_weight_g=c.max_weight_g,
        status=c.status,
        label_printed=bool(c.label_printed),
        dispatched_at=c.dispatched_at,
        items=[ContainerItemOut(barcode=i.shipment_barcode, weight_g=i.weight_g) for i in items],
    )


@router.get("", response_model=ContainersListOut)
async def list_containers(session: AsyncSession = Depends(get_session)) -> ContainersListOut:
    containers = (
        (await session.execute(select(Container).order_by(Container.id))).scalars().all()
    )
    all_items = (await session.execute(select(ContainerItem))).scalars().all()
    by_container: dict[int, list[ContainerItem]] = {}
    for item in all_items:
        by_container.setdefault(item.container_id, []).append(item)
    return ContainersListOut(
        total=len(containers),
        containers=[to_dict(c, by_container.get(c.id, [])) for c in containers],
    )


@router.post("", response_model=ContainerOut)
async def create_container(
    payload: ContainerIn, session: AsyncSession = Depends(get_session)
) -> ContainerOut:
    if payload.container_kind == RPO_GROUP_KIND:
        # BR-004 + RS-012: группа РПО виртуальная, создаётся только через
        # /rpo-group — иначе обходной путь ломал бы инвариант одной открытой группы на направление
        raise HTTPException(
            status_code=409,
            detail="Группа РПО создаётся автоматически: POST /api/containers/rpo-group (BR-004)",
        )
    if payload.category is not None:
        raise HTTPException(
            status_code=422,
            detail=(
                "Категория определяется автоматически по BR-024 — при создании "
                "передайте вид вложения, но не категорию; изменить её можно в реквизитах"
            ),
        )
    container_kind = _clean_str(payload.container_kind)
    if container_kind is None:
        raise HTTPException(status_code=422, detail="Вид ёмкости обязателен")
    content_kind = _clean_str(payload.content_kind)
    _validate_content_kind(content_kind)
    data = payload.model_dump()
    data["container_kind"] = container_kind
    for str_field in ("direction", "delivery_method", "content_kind", "tara_model", "tara_number", "seal_number"):
        data[str_field] = _clean_str(data[str_field])
    if data["direction"]:
        await check_direction(session, payload.destination_index, payload.delivery_method, data["direction"])
    if data["max_weight_g"] is None:
        # Лимит не задан — подставляем справочный по виду тары (BR-003)
        reference_limit = KIND_MAX_WEIGHT_G.get(data["container_kind"])
        if reference_limit is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Неизвестный вид тары «{data['container_kind']}» — "
                    "задайте лимит массы явно (BR-003)"
                ),
            )
        data["max_weight_g"] = reference_limit

    # Простые виды получают категорию сразу; регистрируемые — после первого
    # вложения. Пустой all() не должен превращаться в ложное «только EMS».
    category = derive_container_category(content_kind, container_kind, [])
    if content_kind in (None, "С рег. отправлениями"):
        data["category"] = None
    elif category is None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Категория для вида вложения «{content_kind}» несовместима "
                f"с формой «{container_kind}» (BR-024)"
            ),
        )
    else:
        data["category"] = category
    # Общая масса пустой ёмкости = масса тары (брутто, BR-015); вложения добавит бэкенд
    data["weight_g"] = data["tara_weight_g"]
    container = Container(**data)
    session.add(container)
    await session.flush()  # PK нужен для детерминированного ШИ ёмкости (BR-007)
    container.barcode = generate_container_barcode(container.id)
    await session.commit()
    await session.refresh(container)
    return ContainerOut.model_validate(container, from_attributes=True)


async def _open_rpo_group(session: AsyncSession, direction: str | None) -> Container | None:
    """Открытая виртуальная группа РПО, если есть (BR-004)."""
    return await session.scalar(
        select(Container).where(
            Container.container_kind == RPO_GROUP_KIND, Container.status == "open",
            Container.direction == direction,
        )
    )


def _rpo_reopen_conflict(open_group_id: int | None = None) -> HTTPException:
    """Понятный отказ вместо нарушения uq_open_rpo_group_per_direction для открытой группы этого направления."""
    if open_group_id is None:
        detail = (
            "Не удалось переоткрыть прежнюю группу РПО из-за параллельного "
            "изменения. Повторите возврат"
        )
    else:
        detail = (
            f"Возврат отклонён: уже открыта группа РПО №{open_group_id}. "
            "Сначала закройте её, затем повторите возврат"
        )
    return HTTPException(status_code=409, detail=detail)


async def _container_items(container_id: int, session: AsyncSession) -> list[ContainerItem]:
    return list(
        (
            await session.execute(
                select(ContainerItem).where(ContainerItem.container_id == container_id)
            )
        )
        .scalars()
        .all()
    )


async def _container_with_items(container: Container, session: AsyncSession) -> ContainerOut:
    return to_dict(container, await _container_items(container.id, session))


async def _shipments_for_items(
    items: list[ContainerItem], session: AsyncSession
) -> list[Shipment]:
    """Состав отправлений для BR-024 в порядке вложений; старый мусор не скрываем."""
    barcodes = [item.shipment_barcode for item in items]
    if not barcodes:
        return []
    shipments = list(
        (await session.execute(select(Shipment).where(Shipment.barcode.in_(barcodes))))
        .scalars()
        .all()
    )
    by_barcode = {shipment.barcode: shipment for shipment in shipments}
    missing = [barcode for barcode in barcodes if barcode not in by_barcode]
    if missing:
        raise HTTPException(
            status_code=409,
            detail=(
                "Невозможно определить категорию по BR-024: нет данных отправлений "
                f"{', '.join(missing)}"
            ),
        )
    return [by_barcode[barcode] for barcode in barcodes]


def _category_form_error(category: str, container_kind: str) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail=(
            f"Категория «{category}» несовместима с формой ёмкости "
            f"«{container_kind}» по таблице BR-024"
        ),
    )


@router.post("/rpo-group", response_model=ContainerOut)
async def ensure_rpo_group(
    payload: ContainerDetailsIn | None = None, session: AsyncSession = Depends(get_session)
) -> ContainerOut:
    """Виртуальная группа РПО для негабарита (BR-004, SC-010).

    RS-012: одна открытая группа на направление, включая черновик без направления.
    Гонку параллельных запросов ловит partial unique index в БД. Руководство
    СИП п. 3.1.2.3: вид вложения «С рег. отправлениями», модель тары «Без тары»
    ставится системой.
    """
    direction = _clean_str(payload.direction) if payload else None
    index = payload.destination_index if payload else None
    method = _clean_str(payload.delivery_method) if payload else None
    if payload is not None:
        await check_direction(session, index, method, direction)
    existing = await _open_rpo_group(session, direction)
    if existing is not None:
        return await _container_with_items(existing, session)

    container = Container(
        category=RPO_GROUP_CATEGORY,
        container_kind=RPO_GROUP_KIND,
        direction=direction, destination_index=index, delivery_method=method,
        content_kind="С рег. отправлениями",
        tara_model=RPO_GROUP_TARA_MODEL,
        max_weight_g=None,  # BR-003: группа РПО не ограничена
    )
    session.add(container)
    try:
        await session.flush()  # PK нужен для детерминированного ШИ ёмкости (BR-007)
    except IntegrityError:
        # Проиграли гонку параллельному созданию — инвариант одной открытой
        # группы на направление на уровне БД; переиспользуем победителя (RS-012)
        await session.rollback()
        existing = await _open_rpo_group(session, direction)
        if existing is None:
            raise HTTPException(
                status_code=409,
                detail="Не удалось создать группу РПО — повторите запрос",
            ) from None
        return await _container_with_items(existing, session)
    container.barcode = generate_container_barcode(container.id)
    await session.commit()
    await session.refresh(container)
    return await _container_with_items(container, session)


@router.get("/{container_id}", response_model=ContainerOut)
async def get_container(container_id: int, session: AsyncSession = Depends(get_session)) -> ContainerOut:
    # Чтение — без блокировки: FOR UPDATE нужен только мутациям (details/items/close)
    container = await session.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    items = (
        (
            await session.execute(
                select(ContainerItem).where(ContainerItem.container_id == container_id)
            )
        )
        .scalars()
        .all()
    )
    return to_dict(container, list(items))


@router.put("/{container_id}/details", response_model=ContainerOut)
async def update_container_details(
    container_id: int,
    payload: ContainerDetailsIn,
    session: AsyncSession = Depends(get_session),
) -> ContainerOut:
    """Сохранить реквизиты; категория — авто по BR-024 либо явный override.

    Спека разрешает оператору менять предзаполненную категорию. Поэтому при
    переданной непустой категории проверяется её совместимость с формой; при
    выборе «авто», смене вида вложения или формы категория пересчитывается.
    """
    container = await _get_container_locked(container_id, session)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    if reason := _dispatched_reason(container):
        raise HTTPException(status_code=409, detail=reason)
    if container.status != "open":
        raise HTTPException(status_code=409, detail="Ёмкость закрыта — состав менять нельзя")
    requested_kind = _clean_str(payload.container_kind)
    if container.container_kind == RPO_GROUP_KIND and requested_kind not in (None, RPO_GROUP_KIND):
        raise HTTPException(status_code=409, detail="Вид группы РПО изменить нельзя")
    if requested_kind == RPO_GROUP_KIND and container.container_kind != RPO_GROUP_KIND:
        # RS-012: смена вида — обходной путь создания второй группы; блокируем
        raise HTTPException(
            status_code=409,
            detail="Группа РПО создаётся автоматически: POST /api/containers/rpo-group (BR-004)",
        )
    group = container.container_kind == RPO_GROUP_KIND
    route_fields = {"direction", "destination_index", "delivery_method"}
    if route_fields & payload.model_fields_set:
        index = payload.destination_index if "destination_index" in payload.model_fields_set else container.destination_index
        method = _clean_str(payload.delivery_method) if "delivery_method" in payload.model_fields_set else container.delivery_method
        direction = _clean_str(payload.direction)
        if direction:
            await check_direction(session, index, method, direction)
        if group and direction != container.direction:
            existing_group = await _open_rpo_group(session, direction)
            if existing_group:
                raise HTTPException(
                    status_code=409, detail=f"Для этого направления уже открыта группа РПО №{existing_group.id}"
                )
            shipments = await _shipments_for_items(await _container_items(container_id, session), session)
            for shipment in shipments:
                await _check_rpo_shipment_route(session, shipment, direction)
        if direction != container.direction:
            container.label_printed = False
        container.destination_index, container.delivery_method, container.direction = index, method, direction
    content_kind = _clean_str(payload.content_kind)
    _validate_content_kind(content_kind)

    updates = payload.model_dump(exclude_unset=True)
    sent_kind = requested_kind
    new_kind = sent_kind or container.container_kind
    kind_changed = sent_kind is not None and sent_kind != container.container_kind
    sent_tara_model = _clean_str(payload.tara_model)
    content_changed = "content_kind" in updates and content_kind != container.content_kind
    tara_model_changed = "tara_model" in updates and sent_tara_model != container.tara_model

    # Issue #23 (руководство СИП 3.1.2): смена вида вложения / вида ёмкости /
    # модели тары у непустой ёмкости исключает все вложения — только после
    # явного подтверждения; без него состояние не меняется (RT-008).
    items = await _container_items(container_id, session)
    clears_items = (kind_changed or content_changed or tara_model_changed) and bool(items)
    if clears_items and not payload.confirm_clear_items:
        items_weight = sum(item.weight_g for item in items)
        raise HTTPException(
            status_code=409,
            detail=(
                "Смена вида вложения, вида ёмкости или модели тары исключит все "
                f"вложения из ёмкости ({len(items)} шт., {items_weight} г). "
                "Повторите сохранение с подтверждением очистки (confirm_clear_items)"
            ),
        )

    # RS-015: считаем итог ДО изменений — сохранение атомарно, при отказе
    # состояние не меняется (RT-008). Смена вида тары переносит справочный лимит.
    if kind_changed:
        reference_limit = KIND_MAX_WEIGHT_G.get(new_kind)
        if reference_limit is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Неизвестный вид тары «{new_kind}» — задайте лимит массы явно (BR-003)"
                ),
            )
        effective_limit: int | None = reference_limit
    else:
        effective_limit = container.max_weight_g

    new_tara = payload.tara_weight_g if payload.tara_weight_g is not None else container.tara_weight_g
    if clears_items:
        # После очистки брутто = масса тары (issue #23): лимит проверяем по ней
        new_weight = new_tara
    else:
        new_weight = container.weight_g - container.tara_weight_g + new_tara
    if effective_limit is not None and new_weight > effective_limit:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Переполнение ёмкости: {new_weight} г брутто > лимита {effective_limit} г "
                "(BR-003) — уменьшите массу тары или освободите ёмкость"
            ),
        )

    effective_content = content_kind if "content_kind" in updates else container.content_kind
    # Очищаемый состав не проверяем по матрице: после подтверждения вложений
    # не останется — оператор раскладывает их заново (issue #23)
    effective_items = [] if clears_items else items
    shipments = await _shipments_for_items(effective_items, session)
    if group:
        for shipment in shipments:
            await _check_rpo_shipment_route(session, shipment, container.direction)
    rejection = composition_rejection(
        content_kind=effective_content,
        container_kind=new_kind,
        shipments=shipments,
    )
    if rejection is not None:
        # Ревью PR #27: новые реквизиты проверяют весь имеющийся состав до
        # любого сохранения; ручная категория не является обходом BR-005/BR-006.
        raise HTTPException(status_code=409, detail=rejection)

    sent_category = _clean_str(payload.category)
    category_sent = "category" in updates
    if category_sent and sent_category is not None:
        category = canonical_category(sent_category)
        if category is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Неизвестная категория «{sent_category}». "
                    f"Допустимы: {', '.join(CATEGORY_OPTIONS)}"
                ),
            )
        if not category_form_allowed(category, new_kind):
            raise _category_form_error(category, new_kind)
        new_category = category
    elif category_sent or content_changed or kind_changed or clears_items:
        new_category = derive_container_category(effective_content, new_kind, shipments)
        if new_category is None and (
            effective_items or effective_content not in (None, "С рег. отправлениями")
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Категория по BR-024 не определена: вид вложения/состав "
                    f"несовместим с формой ёмкости «{new_kind}»"
                ),
            )
    else:
        new_category = container.category

    # Частичное обновление: поле не пришло — не менять; пришло пустым — очистить.
    cleaned_fields = {
        "content_kind": content_kind,
        "container_kind": sent_kind,
        "tara_model": sent_tara_model,
        "tara_number": _clean_str(payload.tara_number),
        "seal_number": _clean_str(payload.seal_number),
    }
    for field, value in cleaned_fields.items():
        if field in updates:
            setattr(container, field, value)
    container.category = new_category
    if payload.tara_weight_g is not None:
        container.tara_weight_g = payload.tara_weight_g
    container.max_weight_g = effective_limit
    if clears_items:
        for item in items:
            await session.delete(item)
        # Состав изменился — ярлык, если печатался, требует повторной печати
        container.label_printed = False
    container.weight_g = new_weight
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        if group and route_fields & payload.model_fields_set:
            raise HTTPException(
                status_code=409, detail="Не удалось сохранить направление группы РПО. Повторите запрос."
            ) from None
        raise
    await session.refresh(container)
    return await _container_with_items(container, session)


async def _check_rpo_shipment_route(session: AsyncSession, shipment: Shipment, direction: str | None) -> None:
    await check_direction(
        session, shipment.destination_index or demo_index(shipment.barcode),
        shipment.delivery_method, direction,
    )


@router.post("/{container_id}/items")
async def add_item(
    container_id: int, payload: ItemIn, session: AsyncSession = Depends(get_session)
) -> dict:
    """Вложение с лимитом BR-003, матрицей BR-005/006 и авто-категорией BR-024."""
    container = await _get_container_locked(container_id, session)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    if reason := _dispatched_reason(container):
        raise HTTPException(status_code=409, detail=reason)
    if container.status != "open":
        raise HTTPException(status_code=409, detail="Ёмкость закрыта — состав менять нельзя")
    if container.container_kind == RPO_GROUP_KIND and not is_oversize_weight_g(payload.weight_g):
        # BR-004/SC-010: в группу РПО группируются только негабаритные отправления
        raise HTTPException(
            status_code=409,
            detail="В группу РПО вкладываются только негабаритные отправления (BR-004)",
        )

    barcode = payload.shipment_barcode.strip()
    # Контроль дубликатов (спека identification): отправление учитывается один раз.
    # Гонку одновременных запросов дополнительно ловит UniqueConstraint (RS-012).
    existing = await session.scalar(
        select(ContainerItem.container_id).where(
            ContainerItem.shipment_barcode == barcode,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Отправление {barcode} уже вложено в ёмкость №{existing} — повторный учёт запрещён",
        )

    shipment = await session.get(Shipment, barcode)
    if shipment is None:
        raise HTTPException(
            status_code=404,
            detail=f"Отправление {barcode} не найдено — сначала зарегистрируйте и проверьте его",
        )
    decision = check_sendability(shipment.barcode, shipment.origin_flag, shipment.received_on, today=date.today())
    if not decision.sendable:
        raise HTTPException(status_code=409, detail=decision.reason)
    if container.container_kind == RPO_GROUP_KIND:
        await _check_rpo_shipment_route(session, shipment, container.direction)
    items = await _container_items(container_id, session)
    current_shipments = await _shipments_for_items(items, session)
    rejection = attachment_rejection(
        content_kind=container.content_kind,
        container_kind=container.container_kind,
        current_shipments=current_shipments,
        shipment=shipment,
    )
    if rejection is not None:
        # Scenario: Запрещённое вложение — 409 с причиной, состояние не меняется.
        raise HTTPException(status_code=409, detail=rejection)

    new_weight = container.weight_g + payload.weight_g
    if container.max_weight_g is not None and new_weight > container.max_weight_g:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Переполнение ёмкости: {new_weight} г > лимита {container.max_weight_g} г "
                "(BR-003) — выберите другую ёмкость"
            ),
        )

    category = derive_container_category(
        container.content_kind,
        container.container_kind,
        [*current_shipments, shipment],
    )
    if category is None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Вложение отклонено: категория по BR-024 несовместима с формой "
                f"ёмкости «{container.container_kind}». Выберите допустимую форму"
            ),
        )

    item = ContainerItem(
        container_id=container_id,
        shipment_barcode=barcode,
        weight_g=payload.weight_g,
    )
    session.add(item)
    container.weight_g = new_weight
    container.category = category
    try:
        await session.commit()
    except IntegrityError:
        # Проиграли гонку параллельному вложению того же ШИ — считаем как дубликат
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Отправление {barcode} уже вложено в ёмкость — повторный учёт запрещён",
        ) from None
    return {
        "status": "вложено",
        "container_id": container_id,
        "weight_g": new_weight,
        "category": category,
    }


@router.delete("/{container_id}/items/{shipment_barcode}")
async def remove_item(
    container_id: int, shipment_barcode: str, session: AsyncSession = Depends(get_session)
) -> dict:
    """Вернуть отправление из ёмкости (спека containers, «Изменение состава»).

    Для закрытой ёмкости состав менять можно (SC-005 шаг 2), но ярлык сбрасывается
    в «не напечатан» — до вывоза требуется повторная печать (сценарий «Состав
    изменён, ярлык не перепечатан»). Вес брутто пересчитывается (BR-015).
    """
    container = await _get_container_locked(container_id, session)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    if reason := _dispatched_reason(container):
        raise HTTPException(status_code=409, detail=reason)
    barcode = shipment_barcode.strip()
    item = await session.scalar(
        select(ContainerItem).where(
            ContainerItem.container_id == container_id,
            ContainerItem.shipment_barcode == barcode,
        )
    )
    if item is None:
        raise HTTPException(
            status_code=404,
            detail=f"Отправление {barcode} не найдено в ёмкости №{container_id}",
        )

    # Сначала вычисляем итог без удаляемого отправления: любой отказ должен
    # оставить состав, вес, реквизиты и статус прежними (атомарность RT-008).
    items = await _container_items(container_id, session)
    remaining_items = [candidate for candidate in items if candidate.shipment_barcode != barcode]
    remaining_shipments = await _shipments_for_items(remaining_items, session)
    new_weight = container.weight_g - item.weight_g
    new_category = derive_container_category(
        container.content_kind, container.container_kind, remaining_shipments
    )
    rejection = composition_rejection(
        content_kind=container.content_kind,
        container_kind=container.container_kind,
        shipments=remaining_shipments,
    )
    reopen_required = bool(
        container.status == "closed"
        and remaining_items
        and (rejection is not None or new_category is None)
    )
    group_direction = container.direction
    if reopen_required and container.container_kind == RPO_GROUP_KIND:
        # Нельзя переоткрыть прежнюю группу, пока существует новая открытая:
        # иначе частичный уникальный индекс uq_open_rpo_group_per_direction вернёт 500.
        open_group = await _open_rpo_group(session, group_direction)
        if open_group is not None and open_group.id != container_id:
            raise _rpo_reopen_conflict(open_group.id)

    was_printed = container.label_printed
    await session.delete(item)
    container.weight_g = new_weight
    if reopen_required:
        # Возврат разрешён как способ исправить состав, но несовместимый остаток
        # нельзя оставлять в документах: потребуется повторное закрытие после правок.
        container.status = "open"
    container.category = new_category
    # Состав изменился после печати — ярлык подлежит повторной печати (спека)
    container.label_printed = False
    # Сохраняем признак до rollback: после него ORM может инвалидировать атрибуты.
    is_rpo_group = container.container_kind == RPO_GROUP_KIND
    try:
        await session.commit()
    except IntegrityError:
        # Между предпроверкой и commit могла появиться другая открытая группа.
        # Откатываем весь возврат и объясняем оператору следующий шаг, не 500.
        await session.rollback()
        if reopen_required and is_rpo_group:
            open_group = await _open_rpo_group(session, group_direction)
            raise _rpo_reopen_conflict(
                open_group.id if open_group is not None else None
            ) from None
        raise
    return {
        "status": "убрано",
        "container_id": container_id,
        "weight_g": new_weight,
        # Флаг сбрасывается и для открытой ёмкости — состав другой, старая печать недействительна
        "label_reprint_required": was_printed,
    }


@router.post("/{container_id}/close")
async def close_container(container_id: int, session: AsyncSession = Depends(get_session)) -> dict:
    container = await _get_container_locked(container_id, session)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    if reason := _dispatched_reason(container):
        raise HTTPException(status_code=409, detail=reason)
    if container.status != "open":
        # RS-012: повторное закрытие — идемпотентный отказ с той же причиной
        raise HTTPException(status_code=409, detail="Ёмкость закрыта — состав менять нельзя")

    missing = missing_requisites(container)
    if not container.direction:
        missing.append(NO_ROUTE)
    if missing:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Неполные реквизиты ёмкости №{container_id}: "
                f"{', '.join(missing)}. Заполните реквизиты и повторите закрытие"
            ),
        )

    await check_direction(session, container.destination_index, container.delivery_method, container.direction)
    items = await _container_items(container_id, session)
    shipments = await _shipments_for_items(items, session)
    if container.container_kind == RPO_GROUP_KIND:
        for shipment in shipments:
            await _check_rpo_shipment_route(session, shipment, container.direction)
    rejection = composition_rejection(
        content_kind=container.content_kind,
        container_kind=container.container_kind,
        shipments=shipments,
    )
    if rejection is not None:
        raise HTTPException(status_code=409, detail=rejection)
    actual_category = derive_container_category(
        container.content_kind, container.container_kind, shipments
    )
    if items and actual_category is None:
        # Ревью PR #27: категория после возврата может быть NULL. Закрытие
        # повторно проверяет фактический состав, а не доверяет сохранённому полю.
        raise HTTPException(
            status_code=409,
            detail=(
                f"Нельзя закрыть ёмкость №{container_id}: фактический состав "
                f"несовместим с формой «{container.container_kind}» по BR-024. "
                "Измените состав или реквизиты"
            ),
        )

    container.status = "closed"
    await session.commit()
    return {"status": "closed", "container_id": container_id}
