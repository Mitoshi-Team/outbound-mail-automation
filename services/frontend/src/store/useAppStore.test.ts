import { beforeEach, describe, expect, it } from "vitest";

import { useAppStore } from "./useAppStore";

const shipment = {
  barcode: "IN261116000001",
  mail_kind: "Письмо 1-го класса",
  weight_g: 19,
  short_name: "к/б",
  category: "с ОЦ+НП",
  delivery_method: "наземный",
  data_source: "Тестовая БД (демо)",
  sendable: true,
  sendability_reason: null,
  available_from: null,
  origin_flag: "приём",
  oversize: false,
  status: "найдено",
};

beforeEach(() => {
  useAppStore.getState().reset();
});

describe("useAppStore (RB-005, каркас рабочего места)", () => {
  it("setShipment кладёт отправление и сбрасывает ошибку", () => {
    useAppStore.getState().setShipmentError("что-то пошло не так");
    useAppStore.getState().setShipment(shipment);

    expect(useAppStore.getState().shipment).toEqual(shipment);
    expect(useAppStore.getState().shipmentError).toBeNull();
  });

  it("setShipmentError кладёт текст ошибки для оператора (BR-008, RP-002)", () => {
    useAppStore.getState().setShipmentError("Отправление не найдено по ШИ");

    expect(useAppStore.getState().shipmentError).toBe("Отправление не найдено по ШИ");
    expect(useAppStore.getState().shipment).toBeNull();
  });

  it("setContainers обновляет список ёмкостей", () => {
    useAppStore.getState().setContainers([
      {
        id: 1,
        category: "заказная",
        container_kind: "ящик",
        barcode: "8200000000000001",
        direction: null,
        label_printed: false,
        content_kind: "С рег. отправлениями",
        tara_model: "Стандартный",
        tara_number: null,
        seal_number: null,
        tara_weight_g: 0,
        weight_g: 19,
        max_weight_g: 10000,
        status: "open",
        items: [{ barcode: "IN261116000001", weight_g: 19 }],
      },
    ]);

    expect(useAppStore.getState().containers).toHaveLength(1);
    expect(useAppStore.getState().containers[0].items).toHaveLength(1);
  });

  it("reset очищает состояние рабочей смены", () => {
    useAppStore.getState().setShipment(shipment);
    useAppStore.getState().reset();

    expect(useAppStore.getState().shipment).toBeNull();
    expect(useAppStore.getState().containers).toHaveLength(0);
  });

  it("setActiveModule переключает шаг маршрута без сброса данных (issue #12, SC-001)", () => {
    useAppStore.getState().setShipment(shipment);
    useAppStore.getState().setActiveModule("containers");

    expect(useAppStore.getState().activeModule).toBe("containers");
    // Переключение модулей не теряет состояние store (DoD issue #12)
    expect(useAppStore.getState().shipment).toEqual(shipment);

    useAppStore.getState().setActiveModule("documents");
    expect(useAppStore.getState().activeModule).toBe("documents");
  });

  it("setAttachSuccess хранит фидбек вложения, новый скан его сбрасывает (issue #12)", () => {
    useAppStore.getState().setAttachSuccess({ barcode: "IN261116000001", containerId: 2 });

    expect(useAppStore.getState().attachSuccess).toEqual({
      barcode: "IN261116000001",
      containerId: 2,
    });

    useAppStore.getState().setShipment(null);
    expect(useAppStore.getState().attachSuccess).toBeNull();
  });

  it("setBackendState хранит причину только при недоступности (issue #12)", () => {
    useAppStore.getState().setBackendState("down", "Сервис недоступен");

    expect(useAppStore.getState().backendState).toBe("down");
    expect(useAppStore.getState().backendReason).toBe("Сервис недоступен");

    useAppStore.getState().setBackendState("ok");
    expect(useAppStore.getState().backendState).toBe("ok");
    expect(useAppStore.getState().backendReason).toBeNull();
  });

  it("setContainerWarning кладёт отказ вложения, reset его очищает (SC-005)", () => {
    const warning = { message: "Переполнение ёмкости (BR-003)", containerId: 1, itemWeightG: 2_000 };
    useAppStore.getState().setContainerWarning(warning);

    expect(useAppStore.getState().containerWarning).toEqual(warning);

    useAppStore.getState().reset();
    expect(useAppStore.getState().containerWarning).toBeNull();
  });
});
