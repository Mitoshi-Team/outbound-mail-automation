import { t } from "../shared/i18n";
import { REQUIRED_FOR_CLOSE } from "../shared/constants";
import type { Container } from "../shared/types";

/**
 * Перечень недостающих обязательных реквизитов закрытия (спека containers,
 * «Неполные реквизиты»). Правило — зеркало бэкенда (REQUIRED_FOR_CLOSE):
 * бэкенд — авторитет, фронт предотвращает ошибку заранее (RS-012 в UI).
 */
export function missingRequisites(container: Container): string[] {
  const missing: string[] = Object.entries(REQUIRED_FOR_CLOSE)
    .filter(([field]) => !container[field as keyof Container])
    .map(([, title]) => title);
  if (!container.direction || !container.destination_index || !container.delivery_method) {
    missing.push(t("dispatch.required"));
  }
  return missing;
}
