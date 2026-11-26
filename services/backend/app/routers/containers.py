from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Container, ContainerItem
from app.schemas import ContainerItemOut, ContainerOut, ContainersListOut

router = APIRouter(prefix="/api/containers", tags=["2. Формирование ёмкостей"])

# BR-003: у каждой тары есть максимальная масса из справочника — ёмкости
# «без лимита» для физической тары не существует (не ограничена только
# виртуальная группа РПО, она здесь не создаётся). Оператор может задать лимит
# явно; если не задан — подставляется справочный по виду тары.
# Мешок: 10 кг консервативно (10/32 кг по видам мешка — вопрос к носителю домена,
# см. llm-wiki/decisions.md, 2026-11-26).
KIND_MAX_WEIGHT_G: dict[str, int] = {
    "мешок": 10_000,
    "мешок М": 14_500,
    "ящик": 10_000,
    "коробка": 10_000,
    "газетная пачка": 10_000,
    "контейнер": 500_000,
    "паллета": 500_000,
}


# RS-010: конфигурационные константы формирования ёмкостей
# Префикс ШИ ёмкости: ШИ ёмкости — 16 цифр (BR-007); структура ШПИ из РТМ-0030Е
# для прототипа не воспроизводится — сервисный префикс «82» + id с ведущими
# нулями, уникальность гарантируется PK (см. generate_container_barcode).
CONTAINER_BARCODE_PREFIX = "82"
CONTAINER_BARCODE_DIGITS = 16


class ContainerIn(BaseModel):
    category: str  # заказная / страховая / EMS / сборная / простая...
    container_kind: str  # мешок / ящик / коробка / контейнер / паллета...
    # Направление — выбор оператора из плана направлений (BR-002, BR-018)
    direction: str | None = None
    tara_model: str | None = None
    tara_number: str | None = None
    seal_number: str | None = None
    weight_g: int = 0
    max_weight_g: int | None = None


class ItemIn(BaseModel):
    shipment_barcode: str
    weight_g: int


def generate_container_barcode(container_id: int) -> str:
    """ШИ ёмкости — 16 цифр (BR-007); детерминирован по PK, перепечатка его не меняет."""
    return f"{CONTAINER_BARCODE_PREFIX}{container_id:0{CONTAINER_BARCODE_DIGITS - len(CONTAINER_BARCODE_PREFIX)}d}"


def to_dict(c: Container, items: list[ContainerItem]) -> ContainerOut:
    return ContainerOut(
        id=c.id,
        barcode=c.barcode,
        direction=c.direction,
        category=c.category,
        container_kind=c.container_kind,
        tara_model=c.tara_model,
        tara_number=c.tara_number,
        seal_number=c.seal_number,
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
    return {
        "total": len(containers),
        "containers": [to_dict(c, by_container.get(c.id, [])) for c in containers],
    }


@router.post("", response_model=ContainerOut)
async def create_container(
    payload: ContainerIn, session: AsyncSession = Depends(get_session)
) -> ContainerOut:
    data = payload.model_dump()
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
    container = Container(**data)
    session.add(container)
    await session.flush()  # PK нужен для детерминированного ШИ ёмкости (BR-007)
    container.barcode = generate_container_barcode(container.id)
    await session.commit()
    await session.refresh(container)
    return ContainerOut.model_validate(container, from_attributes=True)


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


@router.post("/{container_id}/close")
async def close_container(container_id: int, session: AsyncSession = Depends(get_session)) -> dict:
    container = await session.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    container.status = "closed"
    await session.commit()
    return {"status": "closed", "container_id": container_id}
