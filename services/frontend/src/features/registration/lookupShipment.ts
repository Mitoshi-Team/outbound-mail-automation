import { api } from "../../shared/api/client";
import {
  CONTAINER_BARCODE_LENGTH,
  CONTAINER_BARCODE_PATTERN,
  HTTP_STATUS_NOT_FOUND,
  SHIPMENT_BARCODE_LENGTHS,
  SHIPMENT_BARCODE_PATTERN,
} from "../../shared/constants";
import type { Shipment } from "../../shared/types";
import { useAppStore } from "../../store/useAppStore";

export type BarcodeValidationResult =
  | { valid: true; barcode: string }
  | { valid: false; error: string };

export type LookupShipmentResult =
  | { ok: true; shipment: Shipment }
  | { ok: false; error: string };

const EXPECTED_SHIPMENT_LENGTHS_TEXT = SHIPMENT_BARCODE_LENGTHS.join(" или ");

/**
 * Валидация маски ШИ отправления до отправки HTTP-запроса (SC-001 / SC-004, BR-007).
 * Предотвращает лишние запросы с пустой строкой, неверной длиной или ШИ ёмкости.
 */
export function validateShipmentBarcode(raw: string): BarcodeValidationResult {
  const barcode = raw.trim();
  if (!barcode) {
    return { valid: false, error: "Введите штриховой идентификатор отправления" };
  }

  if (CONTAINER_BARCODE_PATTERN.test(barcode)) {
    return {
      valid: false,
      error: `Введён ШИ ёмкости или накладной (${CONTAINER_BARCODE_LENGTH} цифр). Ожидается ШИ отправления (${EXPECTED_SHIPMENT_LENGTHS_TEXT} символов)`,
    };
  }

  const isAllowedLength = (SHIPMENT_BARCODE_LENGTHS as readonly number[]).includes(barcode.length);
  if (!isAllowedLength || !SHIPMENT_BARCODE_PATTERN.test(barcode)) {
    return {
      valid: false,
      error: `Неверный формат ШИ отправления: требуется ${EXPECTED_SHIPMENT_LENGTHS_TEXT} символов (латинские буквы и цифры)`,
    };
  }

  return { valid: true, barcode };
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
