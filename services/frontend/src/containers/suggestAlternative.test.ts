import { describe, expect, it } from "vitest";

import type { Container } from "../shared/types";
import { suggestAlternativeContainer } from "./suggestAlternative";

// Сценарий SC-005 (спека openspec/specs/containers, «Лимит превышен»):
// переполнение ёмкости → оператору предлагается другая подходящая ёмкость.

function container(partial: Partial<Container> & Pick<Container, "id">): Container {
  return {
    category: "заказная",
    container_kind: "ящик",
    barcode: null,
    direction: null,
    label_printed: false,
    content_kind: "С рег. отправлениями",
    tara_model: null,
    tara_number: null,
    seal_number: null,
    tara_weight_g: 0,
    weight_g: 0,
    max_weight_g: 10_000,
    status: "open",
    items: [],
    ...partial,
  };
}

describe("suggestAlternativeContainer (SC-005, BR-003, BR-020)", () => {
  it("предлагает первую созданную ёмкость, куда влезает отправление (BR-020)", () => {
    const containers = [
      container({ id: 1, weight_g: 9_000 }), // не влезает: 9000 + 2000 > 10000
      container({ id: 2, weight_g: 9_500 }), // тоже не влезает
      container({ id: 3, weight_g: 1_000 }), // влезает
    ];

    const suggestion = suggestAlternativeContainer(containers, 1, 2_000);

    expect(suggestion?.id).toBe(3);
  });

  it("исключает переполненную ёмкость и закрытые", () => {
    const containers = [
      container({ id: 1, weight_g: 0 }), // текущая (исключается по id)
      container({ id: 2, weight_g: 0, status: "closed" }), // закрыта — не принимает
      container({ id: 3, weight_g: 500 }),
    ];

    const suggestion = suggestAlternativeContainer(containers, 1, 2_000);

    expect(suggestion?.id).toBe(3);
  });

  it("ёмкость без лимита массы вмещает любое отправление (как проверка бэкенда)", () => {
    const containers = [container({ id: 5, max_weight_g: null, weight_g: 40_000 })];

    const suggestion = suggestAlternativeContainer(containers, 1, 999_000);

    expect(suggestion?.id).toBe(5);
  });

  it("возвращает null, когда подходящих ёмкостей нет → панель предлагает создать новую", () => {
    const containers = [
      container({ id: 1, weight_g: 9_500 }), // текущая
      container({ id: 2, weight_g: 9_000, status: "closed" }),
    ];

    expect(suggestAlternativeContainer(containers, 1, 2_000)).toBeNull();
  });
});
