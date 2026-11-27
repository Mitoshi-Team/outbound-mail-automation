import csv
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Container, Shipment
from app.reference import KIND_MAX_WEIGHT_G
from app.routers.containers import generate_container_barcode

logger = logging.getLogger(__name__)

# Демо-ёмкости свежей БД (issue #12, DoD): открытые, без вложений — оператор
# сразу видит цели для вложения. Направления — из демо-плана (BR-014, решение
# 2026-11-26); лимиты — справочные по виду тары (BR-003). Группа РПО в сид
# не входит: она создаётся действием «В группу РПО» (RS-012, инвариант БД).
DEMO_CONTAINERS: tuple[dict[str, str], ...] = (
    {
        "category": "заказная",
        "container_kind": "ящик",
        "direction": "Москва 101000",
    },
    {
        "category": "страховая",
        "container_kind": "мешок М",
        "direction": "Санкт-Петербург 190000",
    },
    {
        "category": "сборная",
        "container_kind": "паллета",
        "direction": "Казань 420000",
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

    shipments = [
        Shipment(
            barcode=row["Штриховой идентификатор отправления"].strip(),
            mail_kind=row["Вид отправления"].strip(),
            weight_g=int(row["Вес, г"] or 0),
            short_name=row["Сокращенное наименование"].strip() or None,
            category=row["Категория отправления"].strip() or None,
            delivery_method=row["Способ пересылки"].strip() or None,
            origin_flag=row["Признак происхождения"].strip() or None,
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
            container_kind=spec["container_kind"],
            direction=spec["direction"],
            max_weight_g=KIND_MAX_WEIGHT_G[spec["container_kind"]],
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
