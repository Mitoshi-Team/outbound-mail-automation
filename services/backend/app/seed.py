import csv
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Shipment

logger = logging.getLogger(__name__)


async def load_test_db_if_empty(session: AsyncSession, csv_path: str) -> int:
    """Загружает тестовую БД заказчика в PostgreSQL, если таблица пуста.

    Данные вымышленные (BR-014): `reference/test-db-outgoing-shipments.csv`.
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


async def count_shipments(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(Shipment))
