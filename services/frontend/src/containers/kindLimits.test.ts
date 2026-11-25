import { describe, expect, it } from "vitest";

import { defaultMaxWeightG } from "./kindLimits";

// Справочник лимитов массы по виду тары (BR-003): у физической тары лимит есть
// всегда — пустое поле формы означает «подставит бэкенд», а не «без лимита».
describe("defaultMaxWeightG — справочный лимит вида тары (BR-003)", () => {
  it.each([
    ["ящик", 10_000],
    ["коробка", 10_000],
    ["газетная пачка", 10_000],
    ["мешок", 10_000], // консервативно: 10/32 кг по видам — llm-wiki/decisions.md
    ["мешок М", 14_500],
    ["контейнер", 500_000],
    ["паллета", 500_000],
  ])("«%s» → %i г", (kind, limit) => {
    expect(defaultMaxWeightG(kind)).toBe(limit);
  });

  it("вид вне справочника → undefined (граничный случай, RT-008)", () => {
    expect(defaultMaxWeightG("рюкзак")).toBeUndefined();
  });
});
