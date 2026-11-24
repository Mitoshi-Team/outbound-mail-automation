from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Shipment

router = APIRouter(prefix="/api/shipments", tags=["1. Идентификация и проверка"])


@router.get("/{barcode}")
async def get_shipment(barcode: str, session: AsyncSession = Depends(get_session)) -> dict:
    """Данные отправления по ШИ из тестовой БД (спека: identification, Requirement 1)."""
    shipment = await session.get(Shipment, barcode.strip())
    if shipment is None:
        raise HTTPException(status_code=404, detail="Отправление не найдено по ШИ")
    return {
        "barcode": shipment.barcode,
        "mail_kind": shipment.mail_kind,
        "weight_g": shipment.weight_g,
        "short_name": shipment.short_name,
        "category": shipment.category,
        "delivery_method": shipment.delivery_method,
        "origin_flag": shipment.origin_flag,
        "status": "найдено",
    }


@router.get("")
async def list_shipments(limit: int = 50, session: AsyncSession = Depends(get_session)) -> dict:
    result = await session.execute(select(Shipment).limit(min(limit, 500)))
    shipments = result.scalars().all()
    return {"total": len(shipments), "items": [s.barcode for s in shipments]}
