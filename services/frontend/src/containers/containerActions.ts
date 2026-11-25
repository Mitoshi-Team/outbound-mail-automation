import { api } from "../shared/api/client";
import { extractDetail } from "../shared/api/extractDetail";
import { t } from "../shared/i18n";
import { useAppStore } from "../store/useAppStore";

// Действия способности «Формирование ёмкостей» (спека: openspec/specs/containers).
// Модули общаются только через store (openspec/project.md): действия пишут в store,
// компоненты читают из него.

/** Загрузить список ёмкостей в store; при ошибке — предупреждение в панели. */
export async function loadContainers(): Promise<void> {
  const { data, error } = await api.GET("/api/containers");
  const { setContainers, setContainerWarning } = useAppStore.getState();
  if (error === undefined && data) {
    setContainers(data.containers);
    return;
  }
  setContainerWarning({
    message: `${t("containers.loadError")}: ${extractDetail(error)}`,
    containerId: -1, // ошибка загрузки, а не конкретной ёмкости — подсказка не предлагается
    itemWeightG: 0,
  });
}

export interface NewContainer {
  category: string;
  container_kind: string;
  tara_model?: string;
  max_weight_g?: number;
}

/** Создать ёмкость и обновить список. Возвращает успех — форма по нему очищается. */
export async function createContainer(input: NewContainer): Promise<boolean> {
  const { setContainerWarning } = useAppStore.getState();
  // weight_g обязателен в контракте: новая ёмкость всегда пустая (0), дальше вес считает бэкенд
  const { error } = await api.POST("/api/containers", { body: { ...input, weight_g: 0 } });
  if (error === undefined) {
    setContainerWarning(null);
    await loadContainers();
    return true;
  }
  setContainerWarning({
    message: extractDetail(error),
    containerId: -1,
    itemWeightG: 0,
  });
  return false;
}

/**
 * Вложить проверенное отправление в ёмкость (BR-003: лимит проверяет бэкенд).
 * При 409 (переполнение/закрыта) пишет containerWarning — панель покажет причину
 * и предложит другую ёмкость (SC-005).
 */
export async function addShipmentToContainer(containerId: number): Promise<boolean> {
  const { shipment, setContainerWarning } = useAppStore.getState();
  if (!shipment) return false;

  const { error } = await api.POST("/api/containers/{container_id}/items", {
    params: { path: { container_id: containerId } },
    body: { shipment_barcode: shipment.barcode, weight_g: shipment.weight_g },
  });
  if (error === undefined) {
    setContainerWarning(null);
    await loadContainers();
    return true;
  }
  setContainerWarning({
    message: extractDetail(error),
    containerId,
    itemWeightG: shipment.weight_g,
  });
  return false;
}

/** Закрыть ёмкость (реквизиты при закрытии — change #10) и обновить список. */
export async function closeContainer(containerId: number): Promise<void> {
  const { error } = await api.POST("/api/containers/{container_id}/close", {
    params: { path: { container_id: containerId } },
  });
  if (error === undefined) {
    await loadContainers();
    return;
  }
  useAppStore.getState().setContainerWarning({
    message: extractDetail(error),
    containerId,
    itemWeightG: 0,
  });
}
