import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// API-клиент замокан: сеть в unit-тестах не используется (RT-009)
vi.mock("../shared/api/client", () => ({
  api: {
    GET: vi.fn().mockResolvedValue({ data: { containers: [], total: 0 } }),
    POST: vi.fn().mockResolvedValue({}),
    PUT: vi.fn().mockResolvedValue({}),
  },
}));

import { api } from "../shared/api/client";
import { useAppStore } from "../store/useAppStore";
import { checkBackendHealth, retryBackendConnection } from "./healthActions";

// DoD issue #12: «остановленный бэкенд → баннер с причиной, интерфейс не падает».
// Стык фронт↔бэк проверяется по GET /health (app/main.py: status + schema).

const getMock = vi.mocked(api.GET);

function stubFetch(impl: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(impl));
}

const healthResponse = (body: unknown, ok = true, status = 200) =>
  ({
    ok,
    status,
    json: async () => body,
  }) as unknown as Response;

beforeEach(() => {
  useAppStore.getState().reset();
  vi.clearAllMocks();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("checkBackendHealth — проверка стыка фронт↔бэк (issue #12)", () => {
  it("бэкенд и схема БД готовы — состояние «ok», данные загружать можно", async () => {
    stubFetch(() => Promise.resolve(healthResponse({ status: "ok", schema: "ready" })));

    await expect(checkBackendHealth()).resolves.toBe(true);
    expect(useAppStore.getState().backendState).toBe("ok");
    expect(useAppStore.getState().backendReason).toBeNull();
  });

  it("бэкенд остановлен (сеть недоступна) — «down» с причиной, без исключения наверх", async () => {
    stubFetch(() => Promise.reject(new Error("ECONNREFUSED")));

    await expect(checkBackendHealth()).resolves.toBe(false);
    expect(useAppStore.getState().backendState).toBe("down");
    expect(useAppStore.getState().backendReason).toContain("Сервис недоступен");
  });

  it("HTTP 500 — «down» с кодом ответа в причине", async () => {
    stubFetch(() => Promise.resolve(healthResponse({}, false, 500)));

    await expect(checkBackendHealth()).resolves.toBe(false);
    expect(useAppStore.getState().backendReason).toContain("HTTP 500");
  });

  it("schema=not_ready (миграция БД не прошла) — «down», причина про базу данных", async () => {
    stubFetch(() => Promise.resolve(healthResponse({ status: "ok", schema: "not_ready" })));

    await expect(checkBackendHealth()).resolves.toBe(false);
    expect(useAppStore.getState().backendState).toBe("down");
    expect(useAppStore.getState().backendReason).toContain("база данных");
  });
});

describe("retryBackendConnection — кнопка «Повторить проверку» в баннере (issue #12)", () => {
  it("после успешного повтора данные ёмкостей перезагружаются (SC-001 продолжается)", async () => {
    stubFetch(() => Promise.resolve(healthResponse({ status: "ok", schema: "ready" })));

    await retryBackendConnection();

    expect(useAppStore.getState().backendState).toBe("ok");
    expect(getMock).toHaveBeenCalledWith("/api/containers");
  });

  it("повтор при недоступном бэкенде данные не грузит, баннер остаётся", async () => {
    stubFetch(() => Promise.reject(new Error("ECONNREFUSED")));

    await retryBackendConnection();

    expect(useAppStore.getState().backendState).toBe("down");
    expect(getMock).not.toHaveBeenCalled();
  });
});
