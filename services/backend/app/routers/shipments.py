from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Shipment
from app.reference import is_oversize_weight_g
from app.routers.dispatch_plan import demo_index
from app.schemas import ShipmentListOut, ShipmentOut
from app.sendability import DEMO_DATA_SOURCE, check_sendability

router = APIRouter(prefix="/api/shipments", tags=["1. Идентификация и проверка"])


@router.get("/{barcode}", response_model=ShipmentOut)
async def get_shipment(barcode: str, session: AsyncSession = Depends(get_session)) -> ShipmentOut:
    """Данные отправления по ШИ из тестовой БД (спека: identification, Requirement 1)."""
    shipment = await session.get(Shipment, barcode.strip())
    if shipment is None:
        raise HTTPException(status_code=404, detail="Отправление не найдено по ШИ")
    # Статус — вычисляемое поле конвейера (спека identification, «Отправление найдено»),
    # в тестовой БД заказчика его нет — поэтому проставляем явно, а не валидируем ORM-объект.
    decision = check_sendability(shipment.barcode, shipment.origin_flag, shipment.received_on, today=date.today())
    return ShipmentOut(
        barcode=shipment.barcode,
        destination_index=shipment.destination_index or demo_index(shipment.barcode),
        mail_kind=shipment.mail_kind,
        weight_g=shipment.weight_g,
        short_name=shipment.short_name,
        category=shipment.category,
        delivery_method=shipment.delivery_method,
        origin_flag=shipment.origin_flag,
        # BR-004: негабарит — тяжелее лимита любой физической тары
        oversize=is_oversize_weight_g(shipment.weight_g),
        status="найдено",
        data_source=DEMO_DATA_SOURCE,
        sendable=decision.sendable,
        sendability_reason=decision.reason,
        available_from=decision.available_from,
    )


@router.get("", response_model=ShipmentListOut)
async def list_shipments(limit: int = 50, session: AsyncSession = Depends(get_session)) -> ShipmentListOut:
    result = await session.execute(select(Shipment).limit(min(limit, 500)))
    shipments = result.scalars().all()
    return ShipmentListOut(total=len(shipments), items=[s.barcode for s in shipments])
