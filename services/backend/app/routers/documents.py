from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Container

router = APIRouter(prefix="/api/documents", tags=["3. Документы и вывоз"])

# Скелет: генерация PDF (ярлык, ф.23а) — следующий change (openspec/specs/documents)


@router.get("")
async def list_documents(session: AsyncSession = Depends(get_session)) -> dict:
    containers = (
        (await session.execute(select(Container).order_by(Container.id))).scalars().all()
    )
    return {
        "total": len(containers),
        "items": [
            {
                "container_id": c.id,
                "container_kind": c.container_kind,
                "status": c.status,
                "label_printed": False,  # TODO(#документы): печать ярлыков — следующий change
            }
            for c in containers
        ],
    }


@router.post("/containers/{container_id}/label")
async def label(container_id: int, session: AsyncSession = Depends(get_session)) -> dict:
    container = await session.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    return {
        "container_id": container_id,
        "document": "label",
        "format": "pdf",
        "status": "stub",  # генерация PDF — следующий change (BR-011)
    }
