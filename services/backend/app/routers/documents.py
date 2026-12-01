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

import hashlib
import json

from collections import defaultdict
from datetime import date, datetime, time
from typing import NamedTuple, Sequence

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import BigInteger, String, and_, case, cast, func, literal, or_, select, text, union_all
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.constants import DOCUMENTS_DEFAULT_LIMIT, DOCUMENTS_MAX_LIMIT
from app.db import get_session
from app.marks import container_marks
from app.models import Container, ContainerItem, OutgoingInvoice, Shipment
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


# Аналогичная точка синхронизации для гонки сохранения одинаковой ф.23а:
# оба POST уже прочитали последнюю версию и вычислили ключ, но INSERT ещё не начался.
async def _after_invoice_snapshot_checked(snapshot_hash: str) -> None:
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


def _like_contains(normalized_value: str) -> str:
    """Экранирует LIKE-маску: пользователь ищет литеральные %, _ и \\."""
    escaped = normalized_value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get("", response_model=DocumentsListOut)
async def list_documents(
    q: str | None = Query(default=None, max_length=255),
    date_from: date | None = None,
    date_to: date | None = None,
    direction: str | None = Query(default=None, max_length=255),
    limit: int = Query(default=DOCUMENTS_DEFAULT_LIMIT, ge=1, le=DOCUMENTS_MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> DocumentsListOut:
    """Поиск ёмкостей, их печатных форм и сохранённых ф.23а (SC-006/SC-007).

    Фильтры комбинируются по AND. Даты включают начало и конец календарного дня;
    ёмкости без первичной печати имеют formed_at=NULL и в дату не попадают.
    Поиск без совпадений — штатный ответ 200 с пустой выдачей. total — число всех
    совпадений, items — страница limit/offset; snapshot_json не загружается.
    """
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail="Дата начала поиска не может быть позже даты окончания",
        )
    normalized_query = q.strip().casefold() if q else ""
    normalized_direction = direction.strip().casefold() if direction else ""

    container_formed_at = case(
        (Container.container_kind == RPO_GROUP_KIND, Container.f16_formed_at),
        else_=Container.label_formed_at,
    )
    containers = select(
        case(
            (Container.container_kind == RPO_GROUP_KIND, literal("f16")),
            else_=literal("label"),
        ).label("document_type"),
        Container.id.label("container_id"),
        Container.container_kind.label("container_kind"),
        Container.status.label("status"),
        Container.label_printed.label("label_printed"),
        Container.barcode.label("barcode"),
        Container.direction.label("direction"),
        container_formed_at.label("formed_at"),
        Container.dispatched_at.label("dispatched_at"),
        cast(None, BigInteger).label("invoice_id"),
        cast(None, String).label("number"),
        Container.id.label("sort_id"),
        literal(0).label("source_order"),
    )
    invoices = select(
        literal("invoice").label("document_type"),
        cast(None, BigInteger).label("container_id"),
        cast(None, String).label("container_kind"),
        case((OutgoingInvoice.dispatched_at.is_not(None), "dispatched"), else_="printed").label("status"),
        literal(False).label("label_printed"),
        cast(None, String).label("barcode"),
        OutgoingInvoice.trip_destination.label("direction"),
        OutgoingInvoice.formed_at.label("formed_at"),
        OutgoingInvoice.dispatched_at.label("dispatched_at"),
        OutgoingInvoice.id.label("invoice_id"),
        OutgoingInvoice.number.label("number"),
        OutgoingInvoice.id.label("sort_id"),
        literal(1).label("source_order"),
    )
    documents = union_all(containers, invoices).subquery("document_cards")

    # SQLite получает Unicode casefold() через зарегистрированную функцию;
    # PostgreSQL lower() работает с кириллицей. Все фильтры выполняются в SQL.
    fold = func.casefold if session.get_bind().dialect.name == "sqlite" else func.lower
    conditions = []
    if normalized_query:
        conditions.append(
            fold(func.coalesce(documents.c.barcode, documents.c.number, "")).like(
                _like_contains(normalized_query), escape="\\"
            )
        )
    if normalized_direction:
        conditions.append(
            fold(func.coalesce(documents.c.direction, "")).like(
                _like_contains(normalized_direction), escape="\\"
            )
        )
    if date_from is not None:
        conditions.append(
            documents.c.formed_at >= datetime.combine(date_from, time.min)
        )
    if date_to is not None:
        conditions.append(
            documents.c.formed_at <= datetime.combine(date_to, time.max)
        )

    total = await session.scalar(
        select(func.count()).select_from(documents).where(*conditions)
    )
    rows = (
        await session.execute(
            select(
                documents.c.document_type,
                documents.c.container_id,
                documents.c.container_kind,
                documents.c.status,
                documents.c.label_printed,
                documents.c.barcode,
                documents.c.direction,
                documents.c.formed_at,
                documents.c.dispatched_at,
                documents.c.invoice_id,
                documents.c.number,
            )
            .where(*conditions)
            .order_by(
                documents.c.formed_at.desc().nulls_last(),
                documents.c.sort_id.desc(),
                documents.c.source_order.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).mappings().all()
    return DocumentsListOut(
        total=total or 0,
        items=[DocumentItemOut(**row) for row in rows],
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
    """Первичная печать ф.16 на группу РПО (BR-004, SC-010, RS-018/RS-021)."""
    container, rows = await _load_f16_context(container_id, session)
    # Дата ф.16 отдельна от даты ярлыка: у группы РПО ярлыка нет. COALESCE на
    # уровне СУБД сохраняет время первой печати даже при параллельных POST.
    formed_at = (
        await session.execute(
            text(
                "UPDATE containers SET f16_formed_at = COALESCE(f16_formed_at, :now) "
                "WHERE id = :id RETURNING f16_formed_at"
            ),
            {"now": datetime.now(), "id": container_id},
        )
    ).scalar_one()
    if isinstance(formed_at, str):  # SQLite возвращает строку (RT-009)
        formed_at = datetime.fromisoformat(formed_at)
    await session.commit()
    return HTMLResponse(
        render_f16_html(
            group_barcode=container.barcode,
            direction=container.direction,
            items=rows,
            formed_at=formed_at,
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
            formed_at=container.f16_formed_at,
            reprint=True,
        )
    )


async def _dispatch_candidates(session: AsyncSession, *, lock: bool = False) -> list[Container]:
    """BR-029: один состав для текущей ф.23а и передачи водителю."""
    group = Container.container_kind == RPO_GROUP_KIND
    route_fields = (Container.direction, Container.destination_index, Container.delivery_method)
    has_route = and_(*(func.length(func.trim(field)) > 0 for field in route_fields))
    stmt = select(Container).where(
        Container.dispatched_at.is_(None),
        Container.status != "dispatched",
        or_(and_(~group, Container.label_printed.is_(True)), and_(group, has_route)),
    ).order_by(Container.id)
    if lock:
        stmt = stmt.with_for_update()
    return list((await session.scalars(stmt)).all())


async def _outgoing_invoice_content(
    session: AsyncSession, containers: Sequence[Container],
) -> tuple[list[InvoiceColumn], str, list[dict[str, object]]]:
    """Количества, адресат и фактический состав текущего рейса."""
    container_ids = [container.id for container in containers]
    if container_ids:
        # Вложения черновиков не должны оставаться в количествах отправлений.
        items = (
            (
                await session.execute(
                    select(ContainerItem)
                    .where(ContainerItem.container_id.in_(container_ids))
                    .order_by(ContainerItem.container_id, ContainerItem.id)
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
    composition: list[dict[str, object]] = []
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
        # Идентичность ёмкостей и вложений входит в версию: одинаковые итоги
        # другой ёмкости — новый фактический состав. В HTML эти ШИ не выводятся.
        composition.append(
            {
                "container_id": container.id,
                "barcode": container.barcode,
                "container_kind": container.container_kind,
                "category": container.category,
                "direction": container.direction,
                "weight_g": container.weight_g,
                "items": [
                    {
                        "shipment_barcode": item.shipment_barcode,
                        "mail_kind": kind,
                        "weight_g": item.weight_g,
                    }
                    for item, kind in zip(container_items, kinds)
                ],
            }
        )
        if container.container_kind == RPO_GROUP_KIND:
            # Открытые отправления — вложения групп РПО (графа 20 макета).
            # Вес вложения — фактический брутто (BR-026: подавательский в модели нет)
            open_shipments.extend(
                (kind, item.weight_g) for item, kind in zip(container_items, kinds)
            )

    columns = outgoing_invoice_columns(invoice_containers, open_shipments)
    settings = get_settings()
    trip_destination = (
        f"{settings.trip_destination_index} {settings.trip_destination_name}"
    )
    return columns, trip_destination, composition


INVOICE_NUMBER_PREFIX = "83"
INVOICE_NUMBER_ID_DIGITS = 14


def _render_saved_invoice(invoice: OutgoingInvoice, *, reprint: bool) -> str:
    """Печать из неизменяемого снимка, без перечитывания текущего состава (SC-007)."""
    snapshot = json.loads(invoice.snapshot_json)
    columns = [
        InvoiceColumn(
            title=column["title"],
            count=column["count"],
            weight_g=column["weight_g"],
        )
        for column in snapshot["columns"]
    ]
    return render_invoice_html(
        columns=columns,
        trip_destination=snapshot["trip_destination"],
        formed_at=invoice.formed_at,
        invoice_number=invoice.number,
        reprint=reprint,
    )


async def _save_outgoing_invoice(
    session: AsyncSession,
    *,
    columns: Sequence[InvoiceColumn],
    trip_destination: str,
    composition: Sequence[dict[str, object]],
) -> OutgoingInvoice:
    """Дедуплицировать только повтор последней версии, сохраняя A → B → A (RS-022)."""
    snapshot = {
        "columns": [
            {"title": column.title, "count": column.count, "weight_g": column.weight_g}
            for column in columns
        ],
        "trip_destination": trip_destination,
        "composition": composition,
    }
    snapshot_json = json.dumps(
        snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    latest = (
        await session.execute(
            select(OutgoingInvoice).order_by(OutgoingInvoice.id.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if latest is not None and latest.dispatched_at is None and latest.snapshot_json == snapshot_json:
        return latest

    # Хеш ключа версии, а не глобальный хеш содержимого: предыдущий ID сохраняет
    # возврат к старому составу, а одинаковый ключ защищает параллельную первую печать.
    version_key = json.dumps(
        {
            "previous_invoice_id": latest.id if latest is not None else None,
            "snapshot": snapshot,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    snapshot_hash = hashlib.sha256(version_key.encode()).hexdigest()
    await _after_invoice_snapshot_checked(snapshot_hash)

    invoice = OutgoingInvoice(
        formed_at=datetime.now(),
        trip_destination=trip_destination,
        snapshot_json=snapshot_json,
        snapshot_hash=snapshot_hash,
    )
    try:
        async with session.begin_nested():
            session.add(invoice)
            await session.flush()
            invoice.number = f"{INVOICE_NUMBER_PREFIX}{invoice.id:0{INVOICE_NUMBER_ID_DIGITS}d}"
    except IntegrityError:
        # Другой запрос мог успешно сохранить ту же версию между SELECT и INSERT.
        existing = (
            await session.execute(
                select(OutgoingInvoice).where(OutgoingInvoice.snapshot_hash == snapshot_hash)
            )
        ).scalar_one_or_none()
        if existing is None:
            raise
        return existing
    return invoice


@router.get("/outgoing-invoice", response_class=HTMLResponse)
async def outgoing_invoice(session: AsyncSession = Depends(get_session)) -> HTMLResponse:
    """Live-preview текущей ф.23а; совместимый GET не создаёт запись истории."""
    columns, trip_destination, _ = await _outgoing_invoice_content(session, await _dispatch_candidates(session))
    return HTMLResponse(
        render_invoice_html(columns=columns, trip_destination=trip_destination)
    )


@router.post("/outgoing-invoice", response_class=HTMLResponse)
async def print_outgoing_invoice(
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    """Первичная печать фиксирует дату, номер и содержимое накладной (SC-007)."""
    if session.get_bind().dialect.name == "sqlite":
        await session.execute(text("BEGIN IMMEDIATE"))
    containers = await _dispatch_candidates(session, lock=True)
    columns, trip_destination, composition = await _outgoing_invoice_content(session, containers)
    invoice = await _save_outgoing_invoice(
        session,
        columns=columns,
        trip_destination=trip_destination,
        composition=composition,
    )
    await session.commit()
    return HTMLResponse(_render_saved_invoice(invoice, reprint=False))


@router.post("/dispatch", response_model=DispatchOut)
async def dispatch_containers(session: AsyncSession = Depends(get_session)) -> DispatchOut:
    """Фиксирует накладную текущего рейса и передачу её ёмкостей одной транзакцией."""
    if session.get_bind().dialect.name == "sqlite":
        await session.execute(text("BEGIN IMMEDIATE"))
    containers = await _dispatch_candidates(session, lock=True)
    if not containers:
        last = await session.scalar(
            select(OutgoingInvoice)
            .where(OutgoingInvoice.dispatched_at.is_not(None))
            .order_by(OutgoingInvoice.dispatched_at.desc(), OutgoingInvoice.id.desc())
            .limit(1)
        )
        ids = (
            [row["container_id"] for row in json.loads(last.snapshot_json)["composition"]]
            if last is not None else []
        )
        return DispatchOut(
            dispatched_at=last.dispatched_at if last else None,
            containers_count=len(ids), already_dispatched=True, container_ids=ids,
        )

    columns, destination, composition = await _outgoing_invoice_content(session, containers)
    invoice = await _save_outgoing_invoice(
        session, columns=columns, trip_destination=destination, composition=composition,
    )
    now = datetime.now()
    invoice.dispatched_at = now
    for container in containers:
        container.dispatched_at = now
        container.status = "dispatched"
    await session.commit()
    ids = [container.id for container in containers]
    return DispatchOut(
        dispatched_at=now, containers_count=len(ids), already_dispatched=False, container_ids=ids,
    )


@router.get("/outgoing-invoice/{invoice_id}", response_class=HTMLResponse)
async def reprint_outgoing_invoice(
    invoice_id: int, session: AsyncSession = Depends(get_session)
) -> HTMLResponse:
    """Повторная печать выбранной версии с водяным знаком (BR-016, SC-007)."""
    invoice = await session.get(OutgoingInvoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Накладная не найдена")
    return HTMLResponse(_render_saved_invoice(invoice, reprint=True))
