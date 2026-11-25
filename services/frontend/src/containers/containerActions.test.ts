import { beforeEach, describe, expect, it, vi } from "vitest";

// API-клиент замокан: тесты проверяют, ЧТО ушло бы в POST, без сети (RT-009)
vi.mock("../shared/api/client", () => ({
  api: {
    GET: vi.fn().mockResolvedValue({ data: { containers: [], total: 0 } }),
    POST: vi.fn().mockResolvedValue({}),
  },
}));

import { api } from "../shared/api/client";
import { useAppStore } from "../store/useAppStore";
import { createContainer } from "./containerActions";

// Регрессия по замечанию ревью PR #13 (RT-004): опечатка «10 000» не должна
// молча создавать ёмкость без лимита; мусорный ввод — ошибка до запроса.
// Спека: openspec/specs/containers, «Реквизиты ёмкости» (вес/лимит).

const postMock = vi.mocked(api.POST);

beforeEach(() => {
  useAppStore.getState().reset();
  vi.clearAllMocks();
});

describe("createContainer — валидация лимита массы (RS-011)", () => {
  it("корректный ввод с разрядностью «10 000» уходит в POST как 10000", async () => {
    const ok = await createContainer({
      category: "заказная",
      container_kind: "ящик",
      max_weight_raw: "10 000",
    });

    expect(ok).toBe(true);
    expect(postMock).toHaveBeenCalledWith("/api/containers", {
      body: { category: "заказная", container_kind: "ящик", weight_g: 0, max_weight_g: 10_000 },
    });
  });

  it("пустое поле лимита — справочный по виду тары: max_weight_g не отправляется, подставит бэкенд (BR-003)", async () => {
    const ok = await createContainer({
      category: "сборная",
      container_kind: "мешок",
      max_weight_raw: "   ",
    });

    expect(ok).toBe(true);
    // mock.calls типизируется как never из-за перегруженной сигнатуры openapi-fetch — приводим явно
    const calls = postMock.mock.calls as unknown as [string, { body: Record<string, unknown> }][];
    expect(calls[0][1].body).not.toHaveProperty("max_weight_g");
  });

  it.each(["abc", "10кг", "1.5", "-100"])(
    "мусорный ввод «%s» — предупреждение оператору, запрос не отправляется",
    async (raw) => {
      const ok = await createContainer({
        category: "заказная",
        container_kind: "ящик",
        max_weight_raw: raw,
      });

      expect(ok).toBe(false);
      expect(postMock).not.toHaveBeenCalled();
      expect(useAppStore.getState().containerWarning?.message).toContain("Лимит массы");
    },
  );
});
