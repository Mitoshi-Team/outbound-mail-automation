// Доменные типы — алиасы над схемой, сгенерированной из OpenAPI (npm run gen:api).
// Hand-written типы для сущностей запрещены (один контракт: FastAPI → OpenAPI → TS).
import type { components } from "./api/api-schema";

export type Shipment = components["schemas"]["ShipmentOut"];
export type ShipmentList = components["schemas"]["ShipmentListOut"];
export type Container = components["schemas"]["ContainerOut"];
export type ContainerItem = components["schemas"]["ContainerItemOut"];
export type Label = components["schemas"]["LabelOut"];
export type DocumentItem = components["schemas"]["DocumentItemOut"];
