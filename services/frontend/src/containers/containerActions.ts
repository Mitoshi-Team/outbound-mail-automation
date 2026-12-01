import type { DispatchChoice } from "./DispatchFields";
import { api } from "../shared/api/client";
import { extractDetail } from "../shared/api/extractDetail";
import { t } from "../shared/i18n";
import type { Shipment } from "../shared/types";
import { useAppStore } from "../store/useAppStore";
import { parseWeightLimitG } from "./parseWeightLimit";

// Действия способности «Формирование ёмкостей» (спека: openspec/specs/containers).
// Модули общаются только через store (openspec/project.md): действия пишут в store,
// компоненты читают из него.

/** Загрузить список ёмкостей в store; при ошибке — предупреждение в панели.
 *  Ошибку пробрасываем: вызывающий код может различить успех и сбой обновления
 *  (например, после подтверждения вывоза — RS-020). */
export async function loadContainers(): Promise<void> {
  const { data, error } = await api.GET("/api/containers").catch((error: unknown) => ({ data: undefined, error }));
  const { setContainers, setContainerWarning } = useAppStore.getState();
  if (error === undefined && data) {
    setContainers(data.containers);
    return;
  }
  const message = `${t("containers.loadError")}: ${extractDetail(error)}`;
  setContainerWarning({
    message,
    containerId: -1, // ошибка загрузки, а не конкретной ёмкости — подсказка не предлагается
    itemWeightG: 0,
  });
  throw new Error(message);
}

export interface NewContainer {
  container_kind: string;
  /** По виду вложения бэкенд определяет категорию автоматически (BR-024). */
  content_kind: string;
  /** Направление — выбор оператора из плана (BR-002); пустая строка = не указано */
  route?: DispatchChoice;
  tara_model?: string;
  /** Лимит массы как введён оператором; пустая строка = справочный лимит
   * по виду тары подставит бэкенд (BR-003, см. kindLimits.ts) */
  max_weight_raw: string;
}

/**
 * Создать ёмкость и обновить список. Возвращает успех — форма по нему очищается.
 * Некорректный лимит массы — ошибка до запроса, POST не уходит (RS-011).
 */
export async function createContainer(input: NewContainer): Promise<boolean> {
  const { setContainerWarning } = useAppStore.getState();

  const limit = parseWeightLimitG(input.max_weight_raw);
  if (!limit.ok) {
    setContainerWarning({
      message: t("containers.invalidMaxWeight"),
      containerId: -1, // ошибка формы, а не конкретной ёмкости — подсказка не предлагается
      itemWeightG: 0,
    });
    return false;
  }

  const { error } = await api.POST("/api/containers", {
    body: {
      container_kind: input.container_kind,
      content_kind: input.content_kind,
      // Масса тары вводится в реквизитах (change #10); новая ёмкость пустая — тара по умолчанию 0
      tara_weight_g: 0,
      ...input.route,
      ...(input.tara_model ? { tara_model: input.tara_model } : {}),
      ...(limit.value != null ? { max_weight_g: limit.value } : {}),
    },
  });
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
 * Вложить отправление в ёмкость (BR-003: лимит проверяет бэкенд).
 * Отправление передаётся явно (RS-014): многошаговое действие не перечитывает
 * store между шагами — скан нового ШИ во время запроса не подменяет вложение.
 * При 409 (переполнение/закрыта) пишет containerWarning — панель покажет причину
 * и предложит другую ёмкость (SC-005).
 */
export async function addItemToContainer(
  containerId: number,
  shipment: Shipment,
): Promise<boolean> {
  const { setContainerWarning, setAttachSuccess } = useAppStore.getState();

  const { error } = await api.POST("/api/containers/{container_id}/items", {
    params: { path: { container_id: containerId } },
    body: { shipment_barcode: shipment.barcode, weight_g: shipment.weight_g },
  });
  if (error === undefined) {
    setContainerWarning(null);
    // Фидбек «что дальше» (issue #12): вложено — подсказка про закрытие и ярлык
    setAttachSuccess({ barcode: shipment.barcode, containerId });
    try {
      await loadContainers();
    } catch {
      // предупреждение уже установлено loadContainers
    }
    return true;
  }
  setAttachSuccess(null);
  setContainerWarning({
    message: extractDetail(error),
    containerId,
    itemWeightG: shipment.weight_g,
  });
  return false;
}

/** Вложить текущее проверенное отправление из store (обёртка над addItemToContainer). */
export function addShipmentToContainer(containerId: number): Promise<boolean> {
  const shipment = useAppStore.getState().shipment;
  return shipment ? addItemToContainer(containerId, shipment) : Promise.resolve(false);
}

/**
 * Вернуть отправление из ёмкости (кнопка «Вернуть», issue #12).
 * Для закрытой ёмкости бэкенд сбрасывает «ярлык напечатан» — до вывоза
 * требуется повторная печать (спека containers, «Изменение состава»).
 */
export async function removeShipmentFromContainer(
  containerId: number,
  barcode: string,
): Promise<boolean> {
  const { setContainerWarning, setAttachSuccess } = useAppStore.getState();
  const { error } = await api.DELETE("/api/containers/{container_id}/items/{shipment_barcode}", {
    params: { path: { container_id: containerId, shipment_barcode: barcode } },
  });
  if (error === undefined) {
    // Отправление снова не вложено — фидбек вложения больше не актуален
    setAttachSuccess(null);
    setContainerWarning(null);
    try {
      await loadContainers();
    } catch {
      // предупреждение уже установлено loadContainers
    }
    return true;
  }
  setContainerWarning({
    message: extractDetail(error),
    containerId,
    itemWeightG: 0,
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

export interface ContainerDetailsInput {
  route?: DispatchChoice;
  content_kind: string | null;
  /** undefined — оператор не менял категорию; null — пересчитать по BR-024. */
  category?: string | null;
  container_kind: string;
  tara_model: string | null;
  tara_number: string | null;
  seal_number: string | null;
  /** Масса тары как введена оператором; пустая строка = не менять (RS-011) */
  tara_weight_raw: string;
  /** Issue #23: оператор подтвердил очистку вложений при смене параметров */
  confirm_clear_items?: boolean;
}

/**
 * Сохранить реквизиты открытой ёмкости (спека containers, «Сохранение
 * реквизитов»). Некорректная масса тары — ошибка до запроса (RS-011).
 * Возвращает текст ошибки или null при успехе.
 */
export async function saveContainerDetails(
  containerId: number,
  input: ContainerDetailsInput,
): Promise<string | null> {
  const parse = parseWeightLimitG(input.tara_weight_raw);
  if (!parse.ok) return t("containers.details.invalidTaraWeight");

  const { error } = await api.PUT("/api/containers/{container_id}/details", {
    params: { path: { container_id: containerId } },
    body: {
      ...input.route,
      content_kind: input.content_kind,
      ...(input.category !== undefined ? { category: input.category } : {}),
      container_kind: input.container_kind,
      tara_model: input.tara_model,
      tara_number: input.tara_number,
      seal_number: input.seal_number,
      ...(parse.value != null ? { tara_weight_g: parse.value } : {}),
      confirm_clear_items: input.confirm_clear_items ?? false,
    },
  });
  if (error === undefined) {
    await loadContainers();
    return null;
  }
  return extractDetail(error);
}

/**
 * Отправить негабаритное отправление в виртуальную группу РПО (BR-004, SC-010):
 * открытая группа переиспользуется (RS-012), затем вложение обычным порядком —
 * его предупреждение об отказе панель показывает из store.
 * Отправление фиксируется в момент старта (RS-014): скан следующего ШИ, пока
 * создаётся группа, не подменяет вложение (регрессия ревью PR #19).
 */
export async function sendToRpoGroup(route: DispatchChoice, shipment = useAppStore.getState().shipment): Promise<boolean> {
  const { setContainerWarning } = useAppStore.getState();
  if (!shipment) return false;

  const { data, error } = await api.POST("/api/containers/rpo-group", {
    body: { ...route, confirm_clear_items: false },
  });
  if (error !== undefined || !data) {
    setContainerWarning({
      message: extractDetail(error),
      containerId: -1,
      itemWeightG: shipment.weight_g,
    });
    return false;
  }
  // Вложение — тот же контракт, что и для физических ёмкостей; лимита у группы нет (BR-003)
  return addItemToContainer(data.id, shipment);
}
