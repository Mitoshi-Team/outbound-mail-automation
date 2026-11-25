from pydantic import BaseModel, ConfigDict


class ShipmentOut(BaseModel):
    """Отправление после проверки (спека: openspec/specs/identification)."""

    model_config = ConfigDict(from_attributes=True)

    barcode: str
    mail_kind: str
    weight_g: int
    short_name: str | None = None
    category: str | None = None
    delivery_method: str | None = None
    origin_flag: str | None = None
    status: str


class ShipmentListOut(BaseModel):
    total: int
    items: list[str]


class ContainerItemOut(BaseModel):
    barcode: str
    weight_g: int


class ContainerOut(BaseModel):
    id: int
    category: str
    container_kind: str
    tara_model: str | None = None
    tara_number: str | None = None
    seal_number: str | None = None
    weight_g: int
    max_weight_g: int | None = None
    status: str
    items: list[ContainerItemOut] = []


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


class LabelOut(BaseModel):
    container_id: int
    document: str
    format: str
    status: str


class DocumentItemOut(BaseModel):
    container_id: int
    container_kind: str
    status: str
    label_printed: bool


class DocumentsListOut(BaseModel):
    total: int
    items: list[DocumentItemOut]
