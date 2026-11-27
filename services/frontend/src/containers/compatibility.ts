import {
  CONTAINER_FORBIDDEN_CONTENT_KINDS,
  CONTAINER_KIND_MESHOK_M,
} from "../shared/constants";
import { t } from "../shared/i18n";
import type { Container, Shipment } from "../shared/types";

/** Единое сравнение названий с CSV: регистр, кавычки и повторные пробелы не важны. */
export function normalizeShipmentKind(value: string): string {
  return value.toLocaleLowerCase("ru").replace(/[«»"]/g, "").trim().replace(/\s+/g, " ");
}

function withKind(template: string, kind: string): string {
  return template.replace("{kind}", kind);
}

/**
 * Предварительная блокировка только по известным UI реквизитам BR-005/006.
 * EMS проверяет бэкенд по фактическому составу: редактируемая категория не
 * описывает его и не должна блокировать разрешённое вложение (ревью PR #27).
 * Полная категория нового состава также вычисляется только на бэкенде; при
 * остальных несовместимостях UI покажет 409 detail.
 */
export function attachmentMatrixReason(
  container: Container,
  shipment: Shipment,
): string | null {
  const contentKind = container.content_kind ?? "";
  if (CONTAINER_FORBIDDEN_CONTENT_KINDS.has(contentKind)) {
    return withKind(t("containers.compatibility.forbiddenContent"), contentKind);
  }
  if (container.container_kind === CONTAINER_KIND_MESHOK_M) {
    if (container.items.length >= 1) return t("containers.compatibility.meshokFull");
    if (normalizeShipmentKind(shipment.mail_kind) !== "мешок м") {
      return t("containers.compatibility.meshokKind");
    }
  }
  return null;
}
