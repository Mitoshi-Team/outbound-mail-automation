from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Shipment
from app.schemas import ShipmentListOut, ShipmentOut

router = APIRouter(prefix="/api/shipments", tags=["1. Идентификация и проверка"])


@router.get("/{barcode}", response_model=ShipmentOut)
async def get_shipment(barcode: str, session: AsyncSession = Depends(get_session)) -> ShipmentOut:
    """Данные отправления по ШИ из тестовой БД (спека: identification, Requirement 1)."""
    shipment = await session.get(Shipment, barcode.strip())
    if shipment is None:
        raise HTTPException(status_code=404, detail="Отправление не найдено по ШИ")
    return ShipmentOut.model_validate(shipment)


@router.get("", response_model=ShipmentListOut)
async def list_shipments(limit: int = 50, session: AsyncSession = Depends(get_session)) -> ShipmentListOut:
    result = await session.execute(select(Shipment).limit(min(limit, 500)))
    shipments = result.scalars().all()
    return ShipmentListOut(total=len(shipments), items=[s.barcode for s in shipments])
