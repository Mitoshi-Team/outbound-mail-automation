"""Документы и вывоз (спека: openspec/specs/documents).

Печатные формы отдаются готовым HTML (BR-011): фронт показывает превью в
iframe и печатает средствами браузера (PDF). Первичная печать ярлыка — POST
(фиксирует «ярлык напечатан»), повторная — GET того же шаблона с водяным
знаком «копия · повторная печать» (BR-016, правка формулировки). Накладная
ф.23а содержит сводные количества (BR-010) и пункт назначения рейса (change #24).

Вес брутто ярлыка — общая масса ёмкости weight_g: тара + вложения (BR-015,
масса тары вводится оператором в реквизитах ёмкости, change #10).

Для группы РПО вместо ярлыка печатается накладная ф.16 (BR-004, SC-010).
"""

from collections import Counter

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.routers.dispatch_plan import check_direction
from app.db import get_session
from app.marks import container_marks
from app.models import Container, ContainerItem, Shipment
from app.reference import RPO_GROUP_KIND
from app.rendering import render_f16_html, render_invoice_html, render_label_html
from app.routers.containers import _get_container_locked
from app.schemas import DocumentsListOut, DocumentItemOut

router = APIRouter(prefix="/api/documents", tags=["3. Документы и вывоз"])

# BR-010 (исключение): группа РПО в накладной учитывается как «открыто идущие РПО»
INVOICE_KIND_TITLES = {"группа РПО": "открыто идущие РПО"}

SHIPMENT_KIND_UNDEFINED = "вид не определён"


def outgoing_invoice_counts(
    container_kinds: list[str],
    items: list[tuple[str, str | None]],
) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """Количества ф.23а по видам ёмкостей и отправлений (BR-010) — чистая функция.

    ШИ отправлений в накладную не включаются (BR-010): водитель принимает по
    счёту. Вложение без отправления в БД — строка «вид не определён», счёт
    не теряется (RT-008). Группа РПО учитывается как «открыто идущие РПО»
    (исключение BR-010). Строки отсортированы по убыванию количества.
    """
    container_rows = sorted(
        ((INVOICE_KIND_TITLES.get(k, k), q) for k, q in Counter(container_kinds).items()),
        key=lambda kv: (-kv[1], kv[0]),
    )
    shipment_counts: Counter[str] = Counter()
    for _, kind in items:
        shipment_counts[kind or SHIPMENT_KIND_UNDEFINED] += 1
    shipment_rows = sorted(shipment_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return container_rows, shipment_rows


async def _load_label_context(
    container_id: int, session: AsyncSession, *, lock: bool = False
) -> tuple[Container, list[str]]:
    """Ёмкость + виды вложенных отправлений; 404 — ёмкость не найдена."""
    container = await _get_container_locked(container_id, session) if lock else await session.get(Container, container_id)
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
    barcodes = [i.shipment_barcode for i in items]
    kinds: list[str] = []
    if barcodes:
        shipments = (
            (await session.execute(select(Shipment).where(Shipment.barcode.in_(barcodes))))
            .scalars()
            .all()
        )
        # Вложение проходит через проверку, поэтому отправление обычно есть в БД;
        # отсутствие (мусор во вложениях) не ломает ярлык — вид помечается как неопределённый
        kind_by_barcode = {s.barcode: s.mail_kind for s in shipments}
        kinds = [kind_by_barcode.get(b, SHIPMENT_KIND_UNDEFINED) for b in barcodes]
    return container, kinds


@router.get("", response_model=DocumentsListOut)
async def list_documents(session: AsyncSession = Depends(get_session)) -> DocumentsListOut:
    """Поиск ранее сформированных документов: список ёмкостей с признаком печати ярлыка."""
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
                label_printed=bool(c.label_printed),
            )
            for c in containers
        ],
    )


@router.post("/containers/{container_id}/label", response_class=HTMLResponse)
async def print_label(
    container_id: int, session: AsyncSession = Depends(get_session)
) -> HTMLResponse:
    """Первичная печать ярлыка ёмкости (спека documents, «Первичная печать ярлыка»)."""
    container, shipment_kinds = await _load_label_context(container_id, session, lock=True)
    if container.container_kind == RPO_GROUP_KIND:
        # BR-004: на группу РПО печатается ф.16, ярлыка у неё нет
        raise HTTPException(
            status_code=409,
            detail="Группа РПО не закрывается ярлыком — печатается накладная ф.16 (BR-004)",
        )
    container.label_printed = True
    # RS-012: повторный POST не создаёт второго эффекта — флаг ставится повторно,
    # состав ярлыка всегда пересчитывается из актуального состояния ёмкости
    await session.commit()
    return HTMLResponse(
        render_label_html(
            container_barcode=container.barcode,
            direction=container.direction,
            kind=container.container_kind,
            category=container.category,
            content_kind=container.content_kind,
            gross_weight_g=container.weight_g,
            marks=container_marks(container.container_kind, shipment_kinds),
            reprint=False,
        )
    )


@router.get("/containers/{container_id}/label", response_class=HTMLResponse)
async def reprint_label(
    container_id: int, session: AsyncSession = Depends(get_session)
) -> HTMLResponse:
    """Повторная печать ярлыка (SC-006): тот же шаблон, водяной знак «копия · повторная печать» (BR-016)."""
    container, shipment_kinds = await _load_label_context(container_id, session)
    if container.container_kind == RPO_GROUP_KIND:
        raise HTTPException(
            status_code=409,
            detail="Группа РПО не закрывается ярлыком — печатается накладная ф.16 (BR-004)",
        )
    return HTMLResponse(
        render_label_html(
            container_barcode=container.barcode,
            direction=container.direction,
            kind=container.container_kind,
            category=container.category,
            content_kind=container.content_kind,
            gross_weight_g=container.weight_g,
            marks=container_marks(container.container_kind, shipment_kinds),
            reprint=True,
        )
    )


async def _load_f16_context(
    container_id: int, session: AsyncSession
) -> tuple[Container, list[tuple[str, str, int]]]:
    """Группа РПО + перечень её отправлений (ШИ, вид, масса); 404/409 — не группа РПО."""
    container = await session.get(Container, container_id)
    if container is None:
        raise HTTPException(status_code=404, detail="Ёмкость не найдена")
    if container.container_kind != RPO_GROUP_KIND:
        raise HTTPException(
            status_code=409,
            detail="Ф.16 формируется на группу РПО (BR-004) — для ёмкости печатается ярлык",
        )
    await check_direction(session, container.destination_index, container.delivery_method, container.direction)
    items = (
        (
            await session.execute(
                select(ContainerItem).where(ContainerItem.container_id == container_id)
            )
        )
        .scalars()
        .all()
    )
    barcodes = [i.shipment_barcode for i in items]
    kind_by_barcode: dict[str, str] = {}
    if barcodes:
        shipments = (
            (await session.execute(select(Shipment).where(Shipment.barcode.in_(barcodes))))
            .scalars()
            .all()
        )
        kind_by_barcode = {s.barcode: s.mail_kind for s in shipments}
    # Отсутствие отправления в БД не теряет строку ф.16 — вид «не определён» (RT-008)
    rows = [
        (i.shipment_barcode, kind_by_barcode.get(i.shipment_barcode, SHIPMENT_KIND_UNDEFINED), i.weight_g)
        for i in items
    ]
    return container, rows


@router.post("/containers/{container_id}/f16", response_class=HTMLResponse)
async def print_f16(container_id: int, session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    """Первичная печать ф.16 на группу РПО (BR-004, SC-010)."""
    container, rows = await _load_f16_context(container_id, session)
    return HTMLResponse(
        render_f16_html(
            group_barcode=container.barcode,
            direction=container.direction,
            items=rows,
            reprint=False,
        )
    )


@router.get("/containers/{container_id}/f16", response_class=HTMLResponse)
async def reprint_f16(container_id: int, session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    """Повторная печать ф.16 — водяной знак «копия · повторная печать» (BR-016)."""
    container, rows = await _load_f16_context(container_id, session)
    return HTMLResponse(
        render_f16_html(
            group_barcode=container.barcode,
            direction=container.direction,
            items=rows,
            reprint=True,
        )
    )


@router.get("/outgoing-invoice", response_class=HTMLResponse)
async def outgoing_invoice(session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    """Накладная ф.23а на сформированную почту с адресатом рейса и сводными количествами (BR-010/029)."""
    # BR-029: физическая ёмкость сформирована, когда напечатан её ярлык;
    # открытие и сброс ярлыка после возврата исключают её из накладной. Группы
    # РПО не имеют ярлыков и учитываются всегда, включая открытые.
    containers = (
        (
            await session.execute(
                select(Container)
                .where(
                    Container.label_printed.is_(True)
                    | (Container.container_kind == RPO_GROUP_KIND)
                )
                .order_by(Container.id)
            )
        )
        .scalars()
        .all()
    )
    container_ids = [container.id for container in containers]
    if container_ids:
        # Вложения черновиков не должны оставаться в количествах отправлений.
        items = (
            (
                await session.execute(
                    select(ContainerItem).where(ContainerItem.container_id.in_(container_ids))
                )
            )
            .scalars()
            .all()
        )
    else:
        items = []
    barcodes = [i.shipment_barcode for i in items]
    kind_by_barcode: dict[str, str] = {}
    if barcodes:
        shipments = (
            (await session.execute(select(Shipment).where(Shipment.barcode.in_(barcodes))))
            .scalars()
            .all()
        )
        kind_by_barcode = {s.barcode: s.mail_kind for s in shipments}

    container_rows, shipment_rows = outgoing_invoice_counts(
        [c.container_kind for c in containers],
        [(b, kind_by_barcode.get(b)) for b in barcodes],
    )
    settings = get_settings()
    return HTMLResponse(render_invoice_html(
        container_rows=container_rows, shipment_rows=shipment_rows, trip_destination=f"{settings.trip_destination_index} {settings.trip_destination_name}"
    ))
