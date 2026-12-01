from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# Автоинкрементный PK: в PostgreSQL — BIGINT, в SQLite (unit-тесты, RT-009) автоинкремент
# работает только у INTEGER PRIMARY KEY — поэтому диалектный вариант, а не смена типа.
BigIntPk = BigInteger().with_variant(Integer, "sqlite")


class Shipment(Base):
    """Отправление из тестовой БД заказчика (спека: openspec/specs/identification)."""

    __tablename__ = "shipments"

    barcode: Mapped[str] = mapped_column(String(14), primary_key=True)
    destination_index: Mapped[str | None] = mapped_column(String(6))
    mail_kind: Mapped[str] = mapped_column(String(100))
    weight_g: Mapped[int] = mapped_column(BigInteger)
    short_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    delivery_method: Mapped[str | None] = mapped_column(String(100), nullable=True)
    origin_flag: Mapped[str | None] = mapped_column(String(100), nullable=True)
    received_on: Mapped[date | None] = mapped_column(Date)


class Container(Base):
    """Ёмкость исходящей почты (спека: openspec/specs/containers)."""

    # RS-012: инвариант «на каждое направление одна открытая группа РПО» — на уровне БД (partial unique
    # index): поиск+вставка в роутере не атомарны, гонку параллельных запросов
    # ловит только СУБД. Значения предиката — константы из app/reference.py.
    __table_args__ = (
        Index(
            "uq_open_rpo_group_per_direction",
            text("(COALESCE(direction, ''))"),
            unique=True,
            postgresql_where=text("container_kind = 'группа РПО' AND status = 'open'"),
            sqlite_where=text("container_kind = 'группа РПО' AND status = 'open'"),
        ),
    )

    __tablename__ = "containers"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    # ШИ ёмкости — 16 цифр (BR-007), генерируется при создании; перепечатка ярлыка его не меняет
    barcode: Mapped[str | None] = mapped_column(String(16), nullable=True, unique=True)
    # Направление — выбор оператора (BR-002); в тестовой БД плана направлений нет,
    # для демо значения — синтетические (BR-014), справочник направлений — change #12
    destination_index: Mapped[str | None] = mapped_column(String(6))
    delivery_method: Mapped[str | None] = mapped_column(String(50))
    direction: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # BR-024: NULL у пустой регистрируемой ёмкости — категория определится по составу
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    container_kind: Mapped[str] = mapped_column(String(50))  # мешок / ящик / коробка / контейнер / паллета...
    # Вид вложения — обязательный реквизит закрытия (спека containers,
    # «Реквизиты ёмкости»); справочник значений — app/reference.py
    content_kind: Mapped[str | None] = mapped_column(String(50), nullable=True)
    tara_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tara_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    seal_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # Масса тары (г); общая масса ёмкости weight_g — брутто: тара + вложения
    # (BR-015, руководство СИП: «масса ёмкости с учётом массы тары и вложений»)
    tara_weight_g: Mapped[int] = mapped_column(BigInteger, default=0)
    weight_g: Mapped[int] = mapped_column(BigInteger, default=0)
    max_weight_g: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="open")  # open / closed / dispatched
    # «Ярлык напечатан» (спека documents, «Первичная печать ярлыка») — повторная
    # печать флаг не снимает (RS-012: мутация идемпотентна)
    label_printed: Mapped[bool] = mapped_column(Boolean, default=False)
    # «Дата и место формирования» ярлыка (бланк): фиксируется ПЕРВОЙ печатью —
    # повторная печать дату не меняет (ревью PR #29, P2). NULL — до первой печати
    label_formed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # У группы РПО нет ярлыка: дата её ф.16 хранится отдельно и используется поиском.
    # NULL у старых записей — факт первичной печати ф.16 раньше не сохранялся.
    f16_formed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ContainerItem(Base):
    """Отправление, вложенное в ёмкость."""

    __tablename__ = "container_items"
    # Одно отправление учитывается в ёмкости один раз (контроль дубликатов, спека
    # identification). Ограничение в БД — защита от гонки одновременных запросов,
    # поверх неё в роутере есть дружелюбная проверка с понятным текстом (RS-012).
    __table_args__ = (
        UniqueConstraint("container_id", "shipment_barcode", name="uq_container_item"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    container_id: Mapped[int] = mapped_column(BigInteger, index=True)
    shipment_barcode: Mapped[str] = mapped_column(String(14))
    weight_g: Mapped[int] = mapped_column(BigInteger)

class DispatchPlan(Base):
    """Диапазоны фиксированной длины, включая точный индекс (start == end)."""
    __tablename__ = "dispatch_plan"
    __table_args__ = (UniqueConstraint("index_start", "index_end", "method", "direction"),)

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True)
    index_start: Mapped[str] = mapped_column(String(6))
    index_end: Mapped[str] = mapped_column(String(6))
    method: Mapped[str] = mapped_column(String(50), index=True)
    direction: Mapped[str] = mapped_column(String(255))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class OutgoingInvoice(Base):
    """Сохранённая версия накладной ф.23а (SC-007, issue #32).

    Снимок хранится как JSON и не перечитывает текущий состав при перепечатке.
    Хеш ключа версии (предыдущий ID + полный снимок) дедуплицирует только повтор
    последней версии и защищает параллельную печать (RS-012, RS-022).
    """

    __tablename__ = "outgoing_invoices"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    # Номер вычисляется из ID после flush; внутри незавершённой транзакции
    # допускается NULL, но все успешно сохранённые записи получают номер.
    number: Mapped[str | None] = mapped_column(String(16), nullable=True, unique=True)
    formed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    trip_destination: Mapped[str] = mapped_column(String(255), nullable=False)
    snapshot_json: Mapped[str] = mapped_column(String, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
