import { CONTAINER_STATUS } from "../shared/constants";
import type { Container } from "../shared/types";

/**
 * SC-005 / BR-003: при переполнении ёмкости оператору предлагается другая.
 *
 * Порядок подбора — по возрастанию id: первая созданная ёмкость наполняется
 * первой (BR-020), вторичные соображения вроде равномерности не учитываются.
 * Ёмкость без лимита (max_weight_g = null) вмещает любое отправление — это
 * зеркалит проверку бэкенда в POST /api/containers/{id}/items.
 */
export function suggestAlternativeContainer(
  containers: Container[],
  excludeId: number,
  itemWeightG: number,
): Container | null {
  const fits = (c: Container) =>
    c.status === CONTAINER_STATUS.OPEN &&
    c.id !== excludeId &&
    (c.max_weight_g == null || c.weight_g + itemWeightG <= c.max_weight_g);

  return [...containers].sort((a, b) => a.id - b.id).find(fits) ?? null;
}
