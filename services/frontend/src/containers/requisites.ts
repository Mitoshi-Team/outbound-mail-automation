import { REQUIRED_FOR_CLOSE } from "../shared/constants";
import type { Container } from "../shared/types";

/**
 * Перечень недостающих обязательных реквизитов закрытия (спека containers,
 * «Неполные реквизиты»). Правило — зеркало бэкенда (REQUIRED_FOR_CLOSE):
 * бэкенд — авторитет, фронт предотвращает ошибку заранее (RS-012 в UI).
 */
export function missingRequisites(container: Container): string[] {
  return Object.entries(REQUIRED_FOR_CLOSE)
    .filter(([field]) => !container[field as keyof Container])
    .map(([, title]) => title);
}
