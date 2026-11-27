import { api } from "../../shared/api/client";
import {
  CONTAINER_BARCODE_LENGTH,
  CONTAINER_BARCODE_PATTERN,
  DOMESTIC_BARCODE_LENGTH,
  DOMESTIC_BARCODE_PATTERN,
  HTTP_STATUS_NOT_FOUND,
  S10_BARCODE_LENGTH,
  S10_BARCODE_PATTERN,
} from "../../shared/constants";
import { t } from "../../shared/i18n";
import type { Shipment } from "../../shared/types";
import { useAppStore } from "../../store/useAppStore";

export type BarcodeValidationResult =
  | { valid: true; barcode: string }
  | { valid: false; error: string };

export type LookupShipmentResult =
  | { ok: true; shipment: Shipment }
  | { ok: false; error: string };

const shipmentFormats = t("registration.barcode.formats")
  .replace("{domestic}", String(DOMESTIC_BARCODE_LENGTH))
  .replace("{s10}", String(S10_BARCODE_LENGTH));

/**
 * Валидация маски ШИ отправления до отправки HTTP-запроса (SC-001 / SC-004, BR-007).
 * Предотвращает лишние запросы с пустой строкой, неверной длиной или ШИ ёмкости.
 */
export function validateShipmentBarcode(raw: string): BarcodeValidationResult {
  const barcode = raw.trim();
  if (!barcode) {
    return { valid: false, error: t("registration.barcode.empty") };
  }

  if (CONTAINER_BARCODE_PATTERN.test(barcode)) {
    return {
      valid: false,
      error: t("registration.barcode.container")
        .replace("{length}", String(CONTAINER_BARCODE_LENGTH))
        .replace("{formats}", shipmentFormats),
    };
  }

  if (DOMESTIC_BARCODE_PATTERN.test(barcode)) return { valid: true, barcode };
  if (S10_BARCODE_PATTERN.test(barcode)) return { valid: true, barcode: barcode.toUpperCase() };
  return {
    valid: false,
    error: t("registration.barcode.invalid").replace("{formats}", shipmentFormats),
  };
}

/** Извлекает текст ошибки FastAPI `{ detail: string }` для показа оператору (BR-008). */
function extractDetail(error: unknown, status?: number): string {
  if (typeof error === "string" && error.trim()) return error;
  if (error && typeof error === "object" && "detail" in error) {
    return String((error as { detail: unknown }).detail);
  }
  if (status === HTTP_STATUS_NOT_FOUND) {
    return "Отправление не найдено";
  }
  return error instanceof Error ? error.message : "Отправление не найдено";
}

/**
 * Поиск и регистрация отправления по ШИ (SC-001):
 * валидирует маску до запроса, запрашивает GET /api/shipments/{barcode} и обновляет store.
 */
export async function lookupShipment(rawBarcode: string): Promise<LookupShipmentResult> {
  const { setShipment, setShipmentError, setShipmentLoading } = useAppStore.getState();
  setShipment(null);

  const validation = validateShipmentBarcode(rawBarcode);
  if (!validation.valid) {
    setShipmentError(validation.error, "validation");
    return { ok: false, error: validation.error };
  }

  setShipmentLoading(true);
  try {
    const { data, error, response } = await api.GET("/api/shipments/{barcode}", {
      params: { path: { barcode: validation.barcode } },
    });

    if (error === undefined && data) {
      setShipment(data);
      return { ok: true, shipment: data };
    }

    const message = extractDetail(error, response?.status);
    const kind = response?.status === HTTP_STATUS_NOT_FOUND ? "not_found" : "error";
    setShipmentError(message, kind);
    return { ok: false, error: message };
  } catch (err) {
    const message = extractDetail(err);
    setShipmentError(message, "error");
    return { ok: false, error: message };
  } finally {
    setShipmentLoading(false);
  }
}
