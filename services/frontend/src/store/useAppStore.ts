import { create } from "zustand";

import type { Container, Shipment } from "../shared/types";

// Единственный источник правды для рабочего места оператора (см. openspec/project.md):
// модули способностей читают/пишут store, не дергая друг друга напрямую.

export type ShipmentErrorKind = "validation" | "not_found" | "error";

export interface ContainerWarning {
  /** Текст причины от бэкенда (BR-003: переполнение, ёмкость закрыта) */
  message: string;
  /** Ёмкость, на которой вложение отклонено — её исключаем из подсказки */
  containerId: number;
  /** Вес отправления, которое не удалось вложить, — для подбора другой ёмкости */
  itemWeightG: number;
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

  setShipment: (shipment: Shipment | null) => void;
  setShipmentError: (message: string | null, kind?: ShipmentErrorKind | null) => void;
  setShipmentLoading: (loading: boolean) => void;
  setContainers: (containers: Container[]) => void;
  setContainerWarning: (warning: ContainerWarning | null) => void;
  reset: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  shipment: null,
  shipmentError: null,
  shipmentErrorKind: null,
  shipmentLoading: false,
  containers: [],
  containerWarning: null,

  setShipment: (shipment) =>
    set({ shipment, shipmentError: null, shipmentErrorKind: null, shipmentLoading: false }),
  setShipmentError: (message, kind = message ? "error" : null) =>
    set({ shipmentError: message, shipmentErrorKind: message ? kind : null }),
  setShipmentLoading: (shipmentLoading) => set({ shipmentLoading }),
  setContainers: (containers) => set({ containers }),
  setContainerWarning: (containerWarning) => set({ containerWarning }),
  reset: () =>
    set({
      shipment: null,
      shipmentError: null,
      shipmentErrorKind: null,
      shipmentLoading: false,
      containers: [],
      containerWarning: null,
    }),
}));
