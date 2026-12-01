import { CONTAINER_STATUS } from "./constants";
import { SHIPMENT_STATUS, type Container, type Shipment, type ShipmentStatus } from "./types";

/**
 * Статус отправления на конвейере SC-001 (issue #12): найдено → вложено →
 * документы готовы → отправлено (вывоз, change #31). Вычисляется из store, а не хранится: модули общаются
 * через store (openspec/project.md), поэтому карточка регистрации, панель
 * ёмкостей и панель документов видят один и тот же статус без синхронизации.
 */
export function shipmentPipelineStatus(
  shipment: Shipment,
  containers: Container[],
): ShipmentStatus {
  const holder = containers.find((c) => c.items.some((i) => i.barcode === shipment.barcode));
  if (!holder) return SHIPMENT_STATUS.FOUND;
  // Вывоз подтверждён — финальный статус SC-001 шага 9 (change #31, BR-012)
  if (holder.status === CONTAINER_STATUS.DISPATCHED) return SHIPMENT_STATUS.DISPATCHED;
  // Документы ёмкости (ярлык) готовы — отправление готово к вывозу (SC-001 шаг 9)
  if (holder.status === CONTAINER_STATUS.CLOSED && holder.label_printed)
    return SHIPMENT_STATUS.DOCS_READY;
  return SHIPMENT_STATUS.ATTACHED;
}
