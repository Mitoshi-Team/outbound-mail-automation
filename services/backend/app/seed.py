import csv
import logging
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.routers.dispatch_plan import demo_index
from app.models import Container, Shipment
from app.reference import KIND_MAX_WEIGHT_G
from app.sendability import ACCEPTED_ORIGIN, demo_received_on
from app.routers.containers import generate_container_barcode

logger = logging.getLogger(__name__)

# Демо-ёмкости свежей БД (issue #12, DoD): открытые, без вложений — оператор
# сразу видит цели для вложения. Все реквизиты заполнены (нет пустых «модель
# и прочее»): вид вложения — из справочника СИП, модель/номер тары, пломба и
# масса тары — синтетика (BR-014). Направления — из демо-плана (BR-014, решение
# 2026-11-26); лимиты — справочные по виду тары (BR-003). Группа РПО в сид
# не входит: она создаётся действием «В группу РПО» (RS-012, инвариант БД).
DEMO_CONTAINERS: tuple[dict[str, str | int | None], ...] = (
    {
        # Регистрируемая пустая ёмкость: категория появится по составу (BR-024)
        "category": None,
        "container_kind": "ящик",
        "direction": "Москва 101000",
        "content_kind": "С рег. отправлениями",
        "tara_model": "П-II-01",
        "tara_number": "00417731",
        "seal_number": "543210",
        "tara_weight_g": 900,
    },
    {
        "category": "простая",
        "container_kind": "мешок М",
        "direction": "Санкт-Петербург 190000",
        "content_kind": "Простая ёмкость",
        "tara_model": "ММ-СИП-02",
        "tara_number": "00417732",
        "seal_number": "543211",
        "tara_weight_g": 300,
    },
    {
        "category": "с порожней тарой",
        "container_kind": "паллета",
        "direction": "Казань 420000",
        "content_kind": "С порожней тарой",
        "tara_model": "ПАЛ-1200",
        "tara_number": "00417733",
        "seal_number": "543212",
        "tara_weight_g": 25_000,
    },
)


async def load_test_db_if_empty(session: AsyncSession, csv_path: str) -> int:
    """Загружает тестовую БД заказчика в PostgreSQL, если таблица пуста.

    Данные вымышленные (BR-014): `reference/test-db-outgoing-shipments.csv`;
    демо-стенд (docker compose) указывает на маленький демо-CSV.
    """
    total = await session.scalar(select(func.count()).select_from(Shipment))
    if total:
        return 0

    try:
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f, delimiter=";"))
    except FileNotFoundError:
        logger.warning("Тестовая БД не найдена: %s — пропускаю загрузку", csv_path)
        return 0

    today = date.today()
    shipments = [
        Shipment(
            barcode=row["Штриховой идентификатор отправления"].strip(),
            destination_index=row.get("Индекс назначения") or demo_index(row["Штриховой идентификатор отправления"].strip()),
            mail_kind=row["Вид отправления"].strip(),
            weight_g=int(row["Вес, г"] or 0),
            short_name=row["Сокращенное наименование"].strip() or None,
            category=row["Категория отправления"].strip() or None,
            delivery_method=row["Способ пересылки"].strip() or None,
            origin_flag=row["Признак происхождения"].strip() or None,
            received_on=(
                demo_received_on(row["Штриховой идентификатор отправления"].strip(), today)
                if row["Признак происхождения"].strip() == ACCEPTED_ORIGIN else None
            ),
        )
        for row in rows
        if row.get("Штриховой идентификатор отправления", "").strip()
    ]
    session.add_all(shipments)
    await session.commit()
    logger.info("Загружено отправлений из тестовой БД: %d", len(shipments))
    return len(shipments)


async def load_demo_containers_if_empty(session: AsyncSession) -> int:
    """Создать демо-ёмкости в пустой БД (идемпотентно, RS-012).

    Выполняется автоматически при старте вместе с сидом отправлений (issue #12):
    свежий стенд показывает открытые цели для вложения без ручного создания.
    Ёмкости — без вложений; ШИ — по тому же правилу, что у созданных оператором.
    """
    total = await session.scalar(select(func.count()).select_from(Container))
    if total:
        return 0

    containers = [
        Container(
            category=spec["category"],
            container_kind=str(spec["container_kind"]),
            direction=str(spec["direction"]),
            destination_index=str(spec["direction"]).split()[-1],
            delivery_method="Наземный",
            content_kind=str(spec["content_kind"]),
            tara_model=str(spec["tara_model"]),
            tara_number=str(spec["tara_number"]),
            seal_number=str(spec["seal_number"]),
            # Масса тары — реквизит; брутто weight_g = тара + вложения (BR-015),
            # вложений в сиде нет — брутто 0, ярлык посчитает по таре
            tara_weight_g=int(spec["tara_weight_g"]),
            max_weight_g=KIND_MAX_WEIGHT_G[str(spec["container_kind"])],
            status="open",
        )
        for spec in DEMO_CONTAINERS
    ]
    session.add_all(containers)
    await session.commit()
    # ШИ ёмкости детерминирован по PK — проставляется после commit (как в роутере)
    for container in containers:
        container.barcode = generate_container_barcode(container.id)
    await session.commit()
    logger.info("Созданы демо-ёмкости: %d", len(containers))
    return len(containers)


async def count_shipments(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(Shipment))
