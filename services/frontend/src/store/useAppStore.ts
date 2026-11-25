import { create } from "zustand";

import type { Container, Shipment } from "../shared/types";

// Единственный источник правды для рабочего места оператора (см. openspec/project.md):
// модули способностей читают/пишут store, не дергая друг друга напрямую.

interface AppState {
  /** Проверенное отправление (результат шага «Идентификация и проверка») */
  shipment: Shipment | null;
  /** Ошибка поиска/проверки — текст для оператора */
  shipmentError: string | null;
  /** Ёмкости исходящей почты (результат шага «Формирование ёмкостей») */
  containers: Container[];

  setShipment: (shipment: Shipment | null) => void;
  setShipmentError: (message: string | null) => void;
  setContainers: (containers: Container[]) => void;
  reset: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  shipment: null,
  shipmentError: null,
  containers: [],

  setShipment: (shipment) => set({ shipment, shipmentError: null }),
  setShipmentError: (message) => set({ shipmentError: message }),
  setContainers: (containers) => set({ containers }),
  reset: () => set({ shipment: null, shipmentError: null, containers: [] }),
}));
