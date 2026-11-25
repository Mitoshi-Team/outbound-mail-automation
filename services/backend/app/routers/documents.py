from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Container
from app.schemas import DocumentsListOut, DocumentItemOut, LabelOut

router = APIRouter(prefix="/api/documents", tags=["3. Документы и вывоз"])


@router.get("", response_model=DocumentsListOut)
async def list_documents(session: AsyncSession = Depends(get_session)) -> DocumentsListOut:
    containers = (
        (await session.execute(select(Container).order_by(Container.id))).scalars().all()
    )
    return DocumentsListOut(
        total=len(containers),
        items=[
            DocumentItemOut(
                container_id=c.id,
                container_kind=c.container_kind,
                status=c.status,
                label_printed=False,  # TODO(#документы): печать ярлыков — следующий change
            )
            for c in containers
        ],
    )


@router.post("/containers/{container_id}/label", response_model=LabelOut)
async def label(container_id: int, session: AsyncSession = Depends(get_session)) -> LabelOut:
    container = await session.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    return LabelOut(
        container_id=container_id,
        document="label",
        format="pdf",
        status="stub",  # генерация PDF — следующий change (BR-011)
    )
