"""Синтетический план ОПС. В исходном CSV есть способы пересылки, адресов нет."""
from zlib import crc32

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import DispatchPlan, Shipment
from app.schemas import DispatchPlanOut

router = APIRouter(prefix="/api/dispatch-plan", tags=["План направлений"])
NO_ROUTE = "Подходящее направление не найдено. Обратитесь в техподдержку."
DEMO_ROWS = (
    ("101000", "101000", "Наземный", "Москва 101000"),
    ("100000", "119999", "Наземный", "Подольск 140960"),
    ("190000", "199999", "Наземный", "Санкт-Петербург 190000"),
    ("190000", "199999", "Авиа", "Пулково 196140"),
    ("420000", "429999", "Наземный", "Казань 420000"),
    ("630000", "639999", "Комбинированный", "Новосибирск 630000"),
)
# Эмуляция адресного реквизита системы регистрации для строк без адреса.
DEMO_INDICES = ("690001", "198261", "420012", "630099", "101000")


def demo_index(barcode: str) -> str:
    # Для старых импортов без адресного реквизита индекс стабилен между запусками.
    return DEMO_INDICES[crc32(barcode.encode("ascii", errors="replace")) % len(DEMO_INDICES)]


def matching_routes(index: str | None = None, method: str | None = None):
    query = select(DispatchPlan)
    if index is not None:
        query = query.where(DispatchPlan.index_start <= index, DispatchPlan.index_end >= index)
    if method is not None:
        query = query.where(DispatchPlan.method == method.strip())
    return query.order_by((DispatchPlan.index_start == DispatchPlan.index_end).desc(),
                      DispatchPlan.direction, DispatchPlan.id)


async def check_direction(
    session: AsyncSession, index: str | None, method: str | None, direction: str | None
) -> None:
    if not index or not method or not direction:
        raise HTTPException(409, NO_ROUTE)
    row = await session.scalar(matching_routes(index, method).where(DispatchPlan.direction == direction).limit(1))
    if not row:
        raise HTTPException(409, NO_ROUTE)


@router.get("", response_model=list[DispatchPlanOut])
async def list_plan(index: str | None = Query(default=None, pattern=r"^[0-9]{6}$"),
                    method: str | None = Query(default=None, min_length=1, max_length=50),
                    session: AsyncSession = Depends(get_session)):
    return (await session.scalars(matching_routes(index, method))).all()


@router.get("/indices", response_model=list[str])
async def destination_indices(session: AsyncSession = Depends(get_session)):
    indices = await session.scalars(select(Shipment.destination_index).where(
        Shipment.destination_index.is_not(None)).distinct())
    return sorted(set(indices) | set(DEMO_INDICES))


async def seed_dispatch_plan(session: AsyncSession) -> None:
    # Стабильный естественный ключ. Повторный запуск не дублирует строки.
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    for start, end, method, direction in DEMO_ROWS:
        await session.execute(insert(DispatchPlan).values(index_start=start, index_end=end,
            method=method, direction=direction, synthetic=True).on_conflict_do_nothing())
    await session.commit()
