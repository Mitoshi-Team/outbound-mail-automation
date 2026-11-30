"""Документы и вывоз (спека: openspec/specs/documents).

Печатные формы отдаются готовым HTML (BR-011): фронт показывает превью в
iframe и печатает средствами браузера (PDF). Первичная печать ярлыка — POST
(фиксирует «ярлык напечатан»), повторная — GET того же шаблона с водяным
знаком «копия · повторная печать» (BR-016, правка формулировки). Накладная
ф.23а содержит сводные количества по официальному макету (BR-010, BR-022),
вес — кг с тремя знаками (BR-026) и пункт назначения рейса (change #24).

Вес брутто ярлыка — общая масса ёмкости weight_g: тара + вложения (BR-015,
масса тары вводится оператором в реквизитах ёмкости, change #10).

Для группы РПО вместо ярлыка печатается накладная ф.16 (BR-004, SC-010).
"""

from collections import defaultdict
from datetime import datetime
from typing import NamedTuple, Sequence

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.marks import container_marks
from app.models import Container, ContainerItem, Shipment
from app.reference import RPO_GROUP_KIND, canonical_category, is_ems_mail_kind
from app.rendering import (
    InvoiceColumn,
    render_f16_html,
    render_invoice_html,
    render_label_html,
)
from app.routers.containers import _get_container_locked
from app.routers.dispatch_plan import check_direction
from app.schemas import DispatchOut, DocumentsListOut, DocumentItemOut

router = APIRouter(prefix="/api/documents", tags=["3. Документы и вывоз"])

# Точка синхронизации для детерминированных тестов гонки первой печати
# (интеграционные, RT-010): в проде хук не установлен — ожидания нет.
# Тест подменяет его барьером «оба POST прочитали label_formed_at = NULL».
async def _after_container_loaded(container_id: int) -> None:
    return None

SHIPMENT_KIND_UNDEFINED = "вид не определён"

# Графы количеств ф.23а в порядке официального макета (BR-022,
# reference/Накладные.txt, поля 9–20)
COLUMN_FIRST_CLASS = "С отпр. 1 кл."
COLUMN_EMS = "EMS"
COLUMN_GOVERNMENT = "Правительственные"
COLUMN_INTERNATIONAL = "Международные"
COLUMN_INSURED = "Страховые"
COLUMN_ORDERED = "С заказной корр."
COLUMN_SIMPLE = "С простой корр."
COLUMN_STAMPED = "С печатью"
COLUMN_EMPTY_TARE = "Порожняя тара"
COLUMN_RPO_GROUP = "Группа РПО"
TOTAL_CONTAINERS_TITLE = "Всего ёмкостей"
TOTAL_OPEN_RPO_TITLE = "Всего РПО, пересылаемых открыто"

INVOICE_GRID_TITLES = (
    COLUMN_FIRST_CLASS,
    COLUMN_EMS,
    COLUMN_GOVERNMENT,
    COLUMN_INTERNATIONAL,
    COLUMN_INSURED,
    COLUMN_ORDERED,
    COLUMN_SIMPLE,
    COLUMN_STAMPED,
    COLUMN_EMPTY_TARE,
    COLUMN_RPO_GROUP,
)

# Отметки, меняющие графу (BR-022); формулировки — как в app/marks.py (BR-009).
# Правительственная/Международная в данных прототипа не встречаются (app/marks.py),
# ветки остаются для полноты правила макета
MARK_FIRST_CLASS = "1-й класс"
MARK_GOVERNMENT = "Правительственная"
MARK_INTERNATIONAL = "Международная"

# Категории без подходящих отметок → графы по BR-022 (поля 11–16 макета):
# сборные без отметок и ёмкости с ТМЦ → «Страховые», со счетами и ДМ → «С простой корр.»
_CATEGORY_COLUMN: dict[str, str] = {
    "страховая": COLUMN_INSURED,
    "сборная": COLUMN_INSURED,
    "с ТМЦ": COLUMN_INSURED,
    "заказная": COLUMN_ORDERED,
    "простая": COLUMN_SIMPLE,
    "со счетами и ДМ": COLUMN_SIMPLE,
    "с порожней тарой": COLUMN_EMPTY_TARE,
    "с печатью": COLUMN_STAMPED,
}


def _formed_containers_stmt(*, for_update: bool = False):
    """Сформированная почта ф.23а (BR-029): с напечатанным ярлыком и группы
    РПО (у них ярлыка нет). Переиспользуется накладной и подтверждением
    вывоза — оба действия обязаны видеть один и тот же набор (RS-002)."""
    stmt = (
        select(Container)
        .where(Container.label_printed.is_(True) | (Container.container_kind == RPO_GROUP_KIND))
        .order_by(Container.id)
    )
    return stmt.with_for_update() if for_update else stmt


class InvoiceContainerData(NamedTuple):
    """Реквизиты ёмкости для распределения по графам ф.23а (BR-022)."""

    container_kind: str
    category: str | None
    marks: Sequence[str]
    weight_g: int
    # Есть вложенные EMS — по фактическому составу, а не по (ручной) категории
    # (RT-015): группа РПО с EMS уходит в «EMS» независимо от категории
    has_ems: bool


def _invoice_column_for(container: InvoiceContainerData) -> str:
    """Графа одной ёмкости по BR-022 (правила заполнения полей 9–18 макета)."""
    if container.container_kind == RPO_GROUP_KIND:
        # Группа РПО с вложенными EMS → «EMS», остальные группы → «Гр. РПО»
        return COLUMN_EMS if container.has_ems else COLUMN_RPO_GROUP
    # EMS — вне зависимости от отметок и вида ёмкости (BR-022)
    if container.has_ems or canonical_category(container.category) == "EMS":
        return COLUMN_EMS
    category = canonical_category(container.category)
    # Отметки меняют графу только у сборных/простых/страховых (не групп РПО):
    # правило полей 9–12 макета
    if category in (None, "сборная", "простая", "страховая"):
        if MARK_FIRST_CLASS in container.marks:
            return COLUMN_FIRST_CLASS
        if MARK_GOVERNMENT in container.marks:
            return COLUMN_GOVERNMENT
        if MARK_INTERNATIONAL in container.marks:
            return COLUMN_INTERNATIONAL
    # Категория не определена (пустая сформированная ёмкость) — макет графу не
    # задаёт; консервативно «Страховые» (вопрос записан: llm-wiki/decisions.md)
    return _CATEGORY_COLUMN.get(category or "", COLUMN_INSURED)


def outgoing_invoice_columns(
    containers: Sequence[InvoiceContainerData],
    open_shipments: Sequence[tuple[str | None, int]],
) -> list[InvoiceColumn]:
    """Графы ф.23а по официальному макету (BR-022) — чистая функция.

    open_shipments — (вид, вес в г) отправлений, открытых в составах групп РПО:
    итоговая графа «Всего РПО, пересылаемых открыто» (поле 20 макета). Открыто
    идущие EMS учитываются только здесь — в графу «EMS» не попадают (BR-022).
    Черновики ёмкостей до этой функции не доходят: их исключает роутер (BR-029).
    """
    counts = {title: 0 for title in INVOICE_GRID_TITLES}
    weights = {title: 0 for title in INVOICE_GRID_TITLES}
    for container in containers:
        column = _invoice_column_for(container)
        counts[column] += 1
        weights[column] += container.weight_g
    grid = [
        InvoiceColumn(title, counts[title], weights[title])
        for title in INVOICE_GRID_TITLES
    ]
    return [
        *grid,
        InvoiceColumn(
            TOTAL_CONTAINERS_TITLE,
            len(containers),
            sum(c.weight_g for c in containers),
        ),
        InvoiceColumn(
            TOTAL_OPEN_RPO_TITLE,
            len(open_shipments),
            sum(w for _, w in open_shipments),
        ),
    ]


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
                dispatched_at=c.dispatched_at,
            )
            for c in containers
        ],
    )


@router.post("/dispatch", response_model=DispatchOut)
async def dispatch_containers(session: AsyncSession = Depends(get_session)) -> DispatchOut:
    """Подтверждение вывоза (change #31, BR-012, SC-001 шаг 9): фиксирует
    дату рейса у всей сформированной почты. Повтор не меняет состояние (RS-012),
    но досылает ёмкости, сформированные после предыдущего рейса."""
    containers = (
        (await session.execute(_formed_containers_stmt(for_update=True))).scalars().all()
    )
    # Ревью krangras #31: не вывозить черновую группу РПО без маршрута —
    # печать ф.16 для неё невозможна, а после dispatch менять нельзя (BR-028).
    containers = [
        c
        for c in containers
        if not (
            c.container_kind == RPO_GROUP_KIND
            and (not c.direction or not c.destination_index or not c.delivery_method)
        )
    ]
    now = datetime.now()
    changed = False
    timestamps: list[datetime] = []
    for container in containers:
        if container.dispatched_at is None:
            # FOR UPDATE сериализует параллельные подтверждения: второй запрос
            # ждёт COMMIT первого и видит уже заполненную дату.
            container.dispatched_at = now
            container.status = "dispatched"
            changed = True
        timestamps.append(container.dispatched_at)
    if changed:
        await session.commit()
    return DispatchOut(
        dispatched_at=max(timestamps) if timestamps else None,
        containers_count=len(containers),
        already_dispatched=not changed,
    )


@router.post("/containers/{container_id}/label", response_class=HTMLResponse)
async def print_label(
    container_id: int, session: AsyncSession = Depends(get_session)
) -> HTMLResponse:
    """Первичная печать ярлыка ёмкости (спека documents, «Первичная печать ярлыка»)."""
    await _load_label_context(container_id, session)
    await _after_container_loaded(container_id)
    container, shipment_kinds = await _load_label_context(container_id, session, lock=True)
    await session.refresh(container)
    if container.container_kind == RPO_GROUP_KIND:
        # BR-004: на группу РПО печатается ф.16, ярлыка у неё нет
        raise HTTPException(
            status_code=409,
            detail="Группа РПО не закрывается ярлыком — печатается накладная ф.16 (BR-004)",
        )
    container.label_printed = True
    # Дата формирования фиксируется ПЕРВОЙ печатью (ревью PR #29, P2) — атомарно:
    # два параллельных POST успевают прочитать label_formed_at = NULL до COMMIT,
    # поэтому setattr перетирал дату вторым значением. Один UPDATE ... COALESCE
    # ... RETURNING решает гонку на уровне СУБД: второй запрос ждёт блокировку
    # строки и получает уже зафиксированное значение первого (RS-012).
    formed_at = (
        await session.execute(
            text(
                "UPDATE containers SET label_formed_at = COALESCE(label_formed_at, :now) "
                "WHERE id = :id RETURNING label_formed_at"
            ),
            {"now": datetime.now(), "id": container_id},
        )
    ).scalar_one()
    if isinstance(formed_at, str):  # SQLite (unit-набор, RT-009) возвращает строку
        formed_at = datetime.fromisoformat(formed_at)
    await session.commit()
    return HTMLResponse(
        render_label_html(
            container_barcode=container.barcode,
            direction=container.direction,
            category=container.category,
            gross_weight_g=container.weight_g,
            marks=container_marks(container.container_kind, shipment_kinds),
            seal_number=container.seal_number,
            tara_number=container.tara_number,
            formed_at=formed_at,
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
            category=container.category,
            gross_weight_g=container.weight_g,
            marks=container_marks(container.container_kind, shipment_kinds),
            seal_number=container.seal_number,
            tara_number=container.tara_number,
            formed_at=container.label_formed_at,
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
        (await session.execute(_formed_containers_stmt())).scalars().all()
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

    items_by_container: dict[int, list[ContainerItem]] = defaultdict(list)
    for item in items:
        items_by_container[item.container_id].append(item)

    invoice_containers: list[InvoiceContainerData] = []
    open_shipments: list[tuple[str | None, int]] = []
    for container in containers:
        container_items = items_by_container.get(container.id, [])
        kinds = [
            kind_by_barcode.get(i.shipment_barcode, SHIPMENT_KIND_UNDEFINED)
            for i in container_items
        ]
        invoice_containers.append(
            InvoiceContainerData(
                container_kind=container.container_kind,
                category=container.category,
                marks=container_marks(container.container_kind, kinds),
                weight_g=container.weight_g,
                has_ems=any(is_ems_mail_kind(kind) for kind in kinds),
            )
        )
        if container.container_kind == RPO_GROUP_KIND:
            # Открытые отправления — вложения групп РПО (графа 20 макета).
            # Вес вложения — фактический брутто (BR-026: подавательский в модели нет)
            open_shipments.extend(
                (kind, item.weight_g) for item, kind in zip(container_items, kinds)
            )

    columns = outgoing_invoice_columns(invoice_containers, open_shipments)
    settings = get_settings()
    return HTMLResponse(render_invoice_html(
        columns=columns,
        trip_destination=f"{settings.trip_destination_index} {settings.trip_destination_name}",
    ))
