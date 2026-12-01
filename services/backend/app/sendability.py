"""Отбор отправлений и детерминированный мок кладовой (BR-013/014, SC-009)."""
from dataclasses import dataclass
from datetime import date, timedelta

RETENTION_DAYS = 30
DEMO_DATA_SOURCE = "Тестовая БД (демо)"
ACCEPTED_ORIGIN = "Приём"
SENDABLE_ORIGINS = {"Возврат", "Досылка почты"}
DEMO_RECENT_ACCEPTANCE_BARCODE = "99000011002196"
DEMO_WAREHOUSE_DENIED_BARCODE = "99000011000055"


@dataclass(frozen=True)
class Sendability:
    sendable: bool
    reason: str | None = None
    available_from: date | None = None


def demo_received_on(barcode: str, today: date) -> date:
    """Синтетическая дата для сида и бэкфилла демо-данных."""
    if barcode == DEMO_RECENT_ACCEPTANCE_BARCODE:
        return today
    return today - timedelta(days=RETENTION_DAYS)


def check_sendability(
    barcode: str, origin: str | None, received_on: date | None, *, today: date
) -> Sendability:
    if barcode == DEMO_WAREHOUSE_DENIED_BARCODE:
        return Sendability(False, "Кладовая отказала: статус отправления не готов к отправке.")
    if origin in SENDABLE_ORIGINS:
        return Sendability(True)
    if origin != ACCEPTED_ORIGIN:
        return Sendability(False, "Признак происхождения не определён.")
    if received_on is None:
        return Sendability(False, "Дата приёма неизвестна. Уточните срок хранения в кладовой.")

    available_from = received_on + timedelta(days=RETENTION_DAYS)
    if today < available_from:
        return Sendability(False, "Срок хранения ещё не истёк.", available_from)
    return Sendability(True)
