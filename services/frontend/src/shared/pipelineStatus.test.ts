import { describe, expect, it } from "vitest";

import { shipmentPipelineStatus } from "./pipelineStatus";
import { SHIPMENT_STATUS, type Container, type Shipment } from "./types";

// RT-001: тесты выводятся из сценария SC-001 и постановки issue #12 (задача 2):
// единые статусы «найдено → вложено → документы готовы» между тремя модулями.

const shipment: Shipment = {
  barcode: "IN261116000001",
  mail_kind: "Письмо",
  weight_g: 19,
  short_name: null,
  category: null,
  delivery_method: null,
  data_source: "Тестовая БД (демо)",
  sendable: true,
  sendability_reason: null,
  available_from: null,
  origin_flag: null,
  oversize: false,
  status: "найдено",
};

function containerFixture(partial: Partial<Container> & Pick<Container, "id">): Container {
  return {
    category: "заказная",
    container_kind: "ящик",
    barcode: "8200000000000001",
    direction: null,
    label_printed: false,
    content_kind: "С рег. отправлениями",
    tara_model: null,
    tara_number: null,
    seal_number: null,
    tara_weight_g: 0,
    weight_g: 19,
    max_weight_g: 10_000,
    status: "open",
    items: [],
    ...partial,
  };
}

describe("shipmentPipelineStatus — единый статус конвейера SC-001 (issue #12)", () => {
  it("отправление не вложено — «найдено»", () => {
    expect(shipmentPipelineStatus(shipment, [])).toBe(SHIPMENT_STATUS.FOUND);
  });

  it("отправление в открытой ёмкости — «вложено»", () => {
    const containers = [
      containerFixture({ id: 1, items: [{ barcode: shipment.barcode, weight_g: 19 }] }),
    ];
    expect(shipmentPipelineStatus(shipment, containers)).toBe(SHIPMENT_STATUS.ATTACHED);
  });

  it("ёмкость закрыта, ярлык напечатан — «документы готовы»", () => {
    const containers = [
      containerFixture({
        id: 2,
        status: "closed",
        label_printed: true,
        items: [{ barcode: shipment.barcode, weight_g: 19 }],
      }),
    ];
    expect(shipmentPipelineStatus(shipment, containers)).toBe(SHIPMENT_STATUS.DOCS_READY);
  });

  it("ёмкость закрыта, но ярлык ещё не напечатан — «вложено» (печать в панели документов)", () => {
    const containers = [
      containerFixture({
        id: 3,
        status: "closed",
        label_printed: false,
        items: [{ barcode: shipment.barcode, weight_g: 19 }],
      }),
    ];
    expect(shipmentPipelineStatus(shipment, containers)).toBe(SHIPMENT_STATUS.ATTACHED);
  });

  it("негабарит в группе РПО учитывается так же (BR-004)", () => {
    const containers = [
      containerFixture({
        id: 4,
        container_kind: "группа РПО",
        items: [{ barcode: shipment.barcode, weight_g: 502_000 }],
      }),
    ];
    expect(shipmentPipelineStatus(shipment, containers)).toBe(SHIPMENT_STATUS.ATTACHED);
  });

  it("issue #31: после вывоза отправление получает финальный статус «отправлено» (SC-001 шаг 9)", () => {
    const containers = [
      containerFixture({
        id: 5,
        status: "dispatched",
        label_printed: true,
        items: [{ barcode: shipment.barcode, weight_g: 19 }],
      }),
    ];
    expect(shipmentPipelineStatus(shipment, containers)).toBe(SHIPMENT_STATUS.DISPATCHED);
  });
});
