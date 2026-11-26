from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Container, ContainerItem
from app.reference import (
    CONTENT_KIND_OPTIONS,
    KIND_MAX_WEIGHT_G,
    RPO_GROUP_CATEGORY,
    RPO_GROUP_KIND,
    RPO_GROUP_TARA_MODEL,
    is_oversize_weight_g,
)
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
    category: str  # заказная / страховая / EMS / сборная / простая...
    container_kind: str  # мешок / ящик / коробка / контейнер / паллета...
    # Направление — выбор оператора из плана направлений (BR-002, BR-018)
    direction: str | None = None
    # Вид вложения — реквизит ёмкости; можно дозаполнить до закрытия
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


def _validate_content_kind(content_kind: str | None) -> None:
    """RSec-003: вид вложения — только значения справочника, ручной ввод исключён."""
    if content_kind is not None and content_kind not in CONTENT_KIND_OPTIONS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Неизвестный вид вложения «{content_kind}» — выберите значение из справочника"
            ),
        )


def to_dict(c: Container, items: list[ContainerItem]) -> ContainerOut:
    return ContainerOut(
        id=c.id,
        barcode=c.barcode,
        direction=c.direction,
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
    _validate_content_kind(payload.content_kind)
    data = payload.model_dump()
    if data["container_kind"] == RPO_GROUP_KIND:
        # BR-003/BR-004: виртуальная группа РПО — без лимита массы
        data["max_weight_g"] = None
    elif data["max_weight_g"] is None:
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
    # Общая масса пустой ёмкости = масса тары (брутто, BR-015); вложения добавит бэкенд
    data["weight_g"] = data["tara_weight_g"]
    container = Container(**data)
    session.add(container)
    await session.flush()  # PK нужен для детерминированного ШИ ёмкости (BR-007)
    container.barcode = generate_container_barcode(container.id)
    await session.commit()
    await session.refresh(container)
    return ContainerOut.model_validate(container, from_attributes=True)


@router.post("/rpo-group", response_model=ContainerOut)
async def ensure_rpo_group(session: AsyncSession = Depends(get_session)) -> ContainerOut:
    """Виртуальная группа РПО для негабарита (BR-004, SC-010).

    RS-012: открытая группа одна — повторный вызов возвращает её, дублей нет.
    Руководство СИП п. 3.1.2.3: вид вложения «С рег. отправлениями»,
    модель тары «Без тары» ставится системой.
    """
    existing = await session.scalar(
        select(Container).where(
            Container.container_kind == RPO_GROUP_KIND, Container.status == "open"
        )
    )
    if existing is not None:
        items = (
            (
                await session.execute(
                    select(ContainerItem).where(ContainerItem.container_id == existing.id)
                )
            )
            .scalars()
            .all()
        )
        return to_dict(existing, list(items))

    container = Container(
        category=RPO_GROUP_CATEGORY,
        container_kind=RPO_GROUP_KIND,
        content_kind="С рег. отправлениями",
        tara_model=RPO_GROUP_TARA_MODEL,
        max_weight_g=None,  # BR-003: группа РПО не ограничена
    )
    session.add(container)
    await session.flush()
    container.barcode = generate_container_barcode(container.id)
    await session.commit()
    await session.refresh(container)
    return to_dict(container, [])


@router.get("/{container_id}", response_model=ContainerOut)
async def get_container(container_id: int, session: AsyncSession = Depends(get_session)) -> ContainerOut:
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
    """Сохранить реквизиты ёмкости (спека containers, «Сохранение реквизитов»).

    Смена вида вложения/вида ёмкости/модели тары НЕ удаляет вложения: руководство
    СИП (п. 3.1.2 «Смена вида вложения») требует удалять, но поведение не покрыто
    задачей — вопрос в llm-wiki/decisions.md («Открытые вопросы к enabler»).
    """
    container = await session.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    if container.status != "open":
        raise HTTPException(status_code=409, detail="Ёмкость закрыта — состав менять нельзя")

    _validate_content_kind(payload.content_kind)
    # Частичное обновление: None — поле не менять (оператор дозаполняет по одному)
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    old_tara_weight = container.tara_weight_g
    for field, value in updates.items():
        setattr(container, field, value)
    if payload.tara_weight_g is not None:
        # Брутто пересчитывается: тара новая + вложения прежние (BR-015)
        container.weight_g += container.tara_weight_g - old_tara_weight
    await session.commit()
    await session.refresh(container)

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


@router.post("/{container_id}/items")
async def add_item(
    container_id: int, payload: ItemIn, session: AsyncSession = Depends(get_session)
) -> dict:
    """Вложение отправления в ёмкость с проверкой лимита массы (BR-003)."""
    container = await session.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    if container.status != "open":
        raise HTTPException(status_code=409, detail="Ёмкость закрыта — состав менять нельзя")
    if container.container_kind == RPO_GROUP_KIND and not is_oversize_weight_g(payload.weight_g):
        # BR-004/SC-010: в группу РПО группируются только негабаритные отправления
        raise HTTPException(
            status_code=409,
            detail="В группу РПО вкладываются только негабаритные отправления (BR-004)",
        )
    # Проверки совместимости (матрица BR-005/BR-006) здесь НЕ выполняются:
    # требование спеки containers не покрыто задачей — вопрос в
    # llm-wiki/decisions.md («Открытые вопросы к enabler»); сейчас проверяются
    # только лимит массы (BR-003), статус закрытия и дубликаты (RS-012).

    barcode = payload.shipment_barcode.strip()
    # Контроль дубликатов (спека identification): повторный ШИ не учитывается дважды.
    # Проверка до вложения даёт понятный текст; гонку одновременных запросов ловит
    # UniqueConstraint на (container_id, shipment_barcode) — IntegrityError ниже (RS-012).
    existing = await session.scalar(
        select(ContainerItem.id).where(
            ContainerItem.container_id == container_id,
            ContainerItem.shipment_barcode == barcode,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Отправление {barcode} уже вложено в ёмкость №{container_id} — повторный учёт запрещён",
        )

    new_weight = container.weight_g + payload.weight_g
    if container.max_weight_g is not None and new_weight > container.max_weight_g:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Переполнение ёмкости: {new_weight} г > лимита {container.max_weight_g} г "
                "(BR-003) — выберите другую ёмкость"
            ),
        )

    item = ContainerItem(
        container_id=container_id,
        shipment_barcode=barcode,
        weight_g=payload.weight_g,
    )
    session.add(item)
    container.weight_g = new_weight
    try:
        await session.commit()
    except IntegrityError:
        # Проиграли гонку параллельному вложению того же ШИ — считаем как дубликат
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Отправление {barcode} уже вложено в ёмкость №{container_id} — повторный учёт запрещён",
        ) from None
    return {"status": "вложено", "container_id": container_id, "weight_g": new_weight}


def missing_requisites(container: Container) -> list[str]:
    """Перечень недостающих обязательных реквизитов (спека containers, «Неполные реквизиты»)."""
    return [
        title
        for field, title in REQUIRED_FOR_CLOSE.items()
        if not getattr(container, field, None)
    ]


@router.post("/{container_id}/close")
async def close_container(container_id: int, session: AsyncSession = Depends(get_session)) -> dict:
    container = await session.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    if container.status != "open":
        # RS-012: повторное закрытие — идемпотентный отказ с той же причиной
        raise HTTPException(status_code=409, detail="Ёмкость закрыта — состав менять нельзя")

    missing = missing_requisites(container)
    if missing:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Неполные реквизиты ёмкости №{container_id}: "
                f"{', '.join(missing)}. Заполните реквизиты и повторите закрытие"
            ),
        )

    container.status = "closed"
    await session.commit()
    return {"status": "closed", "container_id": container_id}
