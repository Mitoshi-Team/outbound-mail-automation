import { create } from "zustand";

import type { Container, Shipment } from "../shared/types";

// Единственный источник правды для рабочего места оператора (см. openspec/project.md):
// модули способностей читают/пишут store, не дергая друг друга напрямую.

export type ShipmentErrorKind = "validation" | "not_found" | "error";

/** Модули рабочего места — шаги маршрута оператора SC-001 (issue #12). */
export type AppModule = "registration" | "containers" | "documents";

/** Доступность бэкенда: unknown — проверка ещё не выполнялась. */
export type BackendState = "unknown" | "ok" | "down";

export interface ContainerWarning {
  /** Текст причины от бэкенда (BR-003: переполнение, ёмкость закрыта) */
  message: string;
  /** Ёмкость, на которой вложение отклонено — её исключаем из подсказки */
  containerId: number;
  /** Вес отправления, которое не удалось вложить, — для подбора другой ёмкости */
  itemWeightG: number;
}

/** Успешное вложение — фидбек оператору с подсказкой следующего шага (issue #12). */
export interface AttachSuccess {
  barcode: string;
  containerId: number;
}

interface AppState {
  /** Проверенное отправление (результат шага «Идентификация и проверка») */
  shipment: Shipment | null;
  /** Ошибка поиска/проверки — текст для оператора */
  shipmentError: string | null;
  /** Тип ошибки для корректного отображения баннера (валидация / не найдено / сбой) */
  shipmentErrorKind: ShipmentErrorKind | null;
  /** Идёт запрос поиска отправления по ШИ */
  shipmentLoading: boolean;
  /** Ёмкости исходящей почты (результат шага «Формирование ёмкостей») */
  containers: Container[];
  /** Отказ вложения (SC-005): причина + данные для подсказки другой ёмкости */
  containerWarning: ContainerWarning | null;
  /** Успешное вложение: куда вложено + подсказка «что дальше» (issue #12) */
  attachSuccess: AttachSuccess | null;
  /** Активный модуль рабочего места — шаг маршрута оператора SC-001 (issue #12) */
  activeModule: AppModule;
  /** Доступность бэкенда (проверка /health, issue #12: ошибка на стыке → баннер) */
  backendState: BackendState;
  /** Причина недоступности бэкенда — текст для баннера */
  backendReason: string | null;

  setShipment: (shipment: Shipment | null) => void;
  setShipmentError: (message: string | null, kind?: ShipmentErrorKind | null) => void;
  setShipmentLoading: (loading: boolean) => void;
  setContainers: (containers: Container[]) => void;
  setContainerWarning: (warning: ContainerWarning | null) => void;
  setAttachSuccess: (success: AttachSuccess | null) => void;
  setActiveModule: (module: AppModule) => void;
  setBackendState: (state: BackendState, reason?: string | null) => void;
  reset: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  shipment: null,
  shipmentError: null,
  shipmentErrorKind: null,
  shipmentLoading: false,
  containers: [],
  containerWarning: null,
  attachSuccess: null,
  activeModule: "registration",
  backendState: "unknown",
  backendReason: null,

  setShipment: (shipment) =>
    set({
      shipment,
      shipmentError: null,
      shipmentErrorKind: null,
      shipmentLoading: false,
      // Новый скан — предыдущее вложение больше не «текущее» действие (issue #12)
      attachSuccess: null,
    }),
  setShipmentError: (message, kind = message ? "error" : null) =>
    set({ shipmentError: message, shipmentErrorKind: message ? kind : null }),
  setShipmentLoading: (shipmentLoading) => set({ shipmentLoading }),
  setContainers: (containers) => set({ containers }),
  setContainerWarning: (containerWarning) => set({ containerWarning }),
  setAttachSuccess: (attachSuccess) => set({ attachSuccess }),
  setActiveModule: (activeModule) => set({ activeModule }),
  setBackendState: (backendState, reason = null) =>
    set({ backendState, backendReason: backendState === "down" ? reason : null }),
  reset: () =>
    set({
      shipment: null,
      shipmentError: null,
      shipmentErrorKind: null,
      shipmentLoading: false,
      containers: [],
      containerWarning: null,
      attachSuccess: null,
      activeModule: "registration",
      backendState: "unknown",
      backendReason: null,
    }),
}));
