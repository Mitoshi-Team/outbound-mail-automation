// Доменные типы — алиасы над схемой, сгенерированной из OpenAPI (npm run gen:api).
// Hand-written типы для сущностей запрещены (один контракт: FastAPI → OpenAPI → TS).
import type { components } from "./api/api-schema";

export type Shipment = components["schemas"]["ShipmentOut"];
export type ShipmentList = components["schemas"]["ShipmentListOut"];
export type Container = components["schemas"]["ContainerOut"];
export type ContainerItem = components["schemas"]["ContainerItemOut"];
export type DocumentItem = components["schemas"]["DocumentItemOut"];

/**
 * Единый словарь статусов конвейера SC-001 (issue #12): найдено → вложено →
 * документы готовы. Один источник для всех трёх модулей: значения совпадают
 * с бэкендом (app/routers/shipments.py — «найдено», app/routers/containers.py —
 * «вложено»); «документы готовы» вычисляется на фронте (см. pipelineStatus.ts).
 */
export const SHIPMENT_STATUS = {
  FOUND: "найдено",
  ATTACHED: "вложено",
  DOCS_READY: "документы готовы",
  DISPATCHED: "отправлено",
} as const;

export type ShipmentStatus = (typeof SHIPMENT_STATUS)[keyof typeof SHIPMENT_STATUS];
