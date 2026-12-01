from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ShipmentOut(BaseModel):
    """Отправление после проверки (спека: openspec/specs/identification)."""

    model_config = ConfigDict(from_attributes=True)

    barcode: str
    destination_index: str | None = None
    mail_kind: str
    weight_g: int
    short_name: str | None = None
    category: str | None = None
    delivery_method: str | None = None
    origin_flag: str | None = None
    # BR-004: негабарит — тяжелее лимита любой физической тары (спека containers)
    oversize: bool = False
    status: str
    data_source: str
    sendable: bool
    sendability_reason: str | None
    available_from: date | None


class DispatchPlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    index_start: str
    index_end: str
    method: str
    direction: str
    synthetic: bool


class ShipmentListOut(BaseModel):
    total: int
    items: list[str]


class ContainerItemOut(BaseModel):
    barcode: str
    weight_g: int


class ContainerOut(BaseModel):
    id: int
    barcode: str | None = None
    destination_index: str | None = None
    delivery_method: str | None = None
    direction: str | None = None
    # NULL: регистрируемая ёмкость ещё пуста; BR-024 определит категорию по составу
    category: str | None = None
    container_kind: str
    # Вид вложения — реквизит ёмкости (спека containers); до закрытия может быть не задан
    content_kind: str | None = None
    tara_model: str | None = None
    tara_number: str | None = None
    seal_number: str | None = None
    # Масса тары; weight_g — брутто (тара + вложения, BR-015)
    tara_weight_g: int = 0
    weight_g: int
    max_weight_g: int | None = None
    status: str
    label_printed: bool = False
    dispatched_at: datetime | None = None
    items: list[ContainerItemOut] = []


class ContainerDetailsIn(BaseModel):
    """Реквизиты ёмкости (спека containers, «Реквизиты ёмкости»).

    Частичное обновление: None — поле не меняется; обязательность состава
    проверяется на закрытии, не здесь (оператор наполняет реквизиты постепенно).
    """

    destination_index: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    delivery_method: str | None = Field(default=None, max_length=50)
    direction: str | None = Field(default=None, max_length=255)
    content_kind: str | None = None
    category: str | None = None
    container_kind: str | None = None
    tara_model: str | None = None
    tara_number: str | None = None
    seal_number: str | None = None
    tara_weight_g: int | None = Field(default=None, ge=0)
    # Issue #23: смена вида вложения/вида ёмкости/модели тары у непустой ёмкости
    # очищает вложения — только после явного подтверждения оператора.
    confirm_clear_items: bool = False


class ContainersListOut(BaseModel):
    total: int
    containers: list[ContainerOut]


class ShipmentAddedOut(BaseModel):
    status: str
    container_id: int
    weight_g: int


class ContainerClosedOut(BaseModel):
    status: str
    container_id: int


class DocumentItemOut(BaseModel):
    """Ёмкость с её печатной формой либо сохранённая ф.23а (issue #32)."""

    document_type: str  # label / f16 / invoice
    # Старые реквизиты ёмкости сохранены; NULL допустим только у записи ф.23а.
    container_id: int | None = None
    container_kind: str | None = None
    status: str | None = None
    label_printed: bool = False
    barcode: str | None = None
    direction: str | None = None
    formed_at: datetime | None = None
    # Реквизиты сохранённой накладной; у ярлыка/ф.16 — NULL.
    invoice_id: int | None = None
    number: str | None = None
    dispatched_at: datetime | None = None


class DocumentsListOut(BaseModel):
    total: int
    items: list[DocumentItemOut]


class DispatchOut(BaseModel):
    dispatched_at: datetime | None = None
    containers_count: int
    already_dispatched: bool
    container_ids: list[int]
