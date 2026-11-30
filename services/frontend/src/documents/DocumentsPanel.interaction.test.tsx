// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../shared/api/client", () => ({
  api: {
    GET: vi.fn(),
    POST: vi.fn(),
    PUT: vi.fn(),
    DELETE: vi.fn(),
  },
}));

import { api } from "../shared/api/client";
import type { Container } from "../shared/types";
import { useAppStore } from "../store/useAppStore";
import { DocumentsPanel } from "./DocumentsPanel";

// Сценарии спеки documents «Подтверждение вывоза» (issue #31, BR-012):
// подтверждение — явным кликом, отмена и повтор не отправляют запрос (RT-019).

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const getMock = vi.mocked(api.GET);
const postMock = vi.mocked(api.POST);

function containerFixture(status: "closed" | "dispatched" = "closed"): Container {
  return {
    id: 7,
    barcode: "8200000000000007",
    direction: "Москва 101000",
    category: "заказная",
    container_kind: "ящик",
    content_kind: "С рег. отправлениями",
    tara_model: "П-II-01",
    tara_number: null,
    seal_number: null,
    tara_weight_g: 0,
    weight_g: 4_000,
    max_weight_g: 10_000,
    status,
    label_printed: true,
    dispatched_at: status === "dispatched" ? "2026-11-30T10:00:00" : null,
    items: [],
  };
}

function findButton(host: HTMLElement, label: string): HTMLButtonElement {
  const button = [...host.querySelectorAll("button")].find(
    (candidate) => candidate.textContent === label,
  );
  if (!button) throw new Error(`Кнопка «${label}» не найдена`);
  return button;
}

async function settle(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("DocumentsPanel — передача водителю (issue #31)", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    useAppStore.getState().reset();
    vi.clearAllMocks();
    getMock.mockResolvedValue({
      data: { containers: [containerFixture()], total: 1 },
      error: undefined,
    } as never);
    postMock.mockResolvedValue({
      data: { dispatched_at: "2026-11-30T10:00:00", containers_count: 1, already_dispatched: false },
      error: undefined,
    } as never);
    act(() => useAppStore.getState().setContainers([containerFixture()]));
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    act(() => root.render(<DocumentsPanel />));
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
  });

  it("первый клик только показывает предупреждение; «Отменить» запроса не отправляет", async () => {
    await act(async () => findButton(host, "Передать водителю").click());
    await settle();

    expect(postMock).not.toHaveBeenCalled();
    expect(host.textContent).toContain("Передать всю сформированную почту");

    await act(async () => findButton(host, "Отменить").click());
    await settle();

    expect(postMock).not.toHaveBeenCalled();
    expect(host.textContent).not.toContain("Передать всю сформированную почту");
    expect(findButton(host, "Передать водителю")).toBeTruthy();
  });

  it("подтверждение уходит только по клику «Передать» и обновляет статус", async () => {
    postMock.mockImplementationOnce(async () => {
      getMock.mockResolvedValue({
        data: { containers: [containerFixture("dispatched")], total: 1 },
        error: undefined,
      } as never);
      return {
        data: { dispatched_at: "2026-11-30T10:00:00", containers_count: 1, already_dispatched: false },
        error: undefined,
      } as never;
    });

    await act(async () => findButton(host, "Передать водителю").click());
    await settle();

    await act(async () => findButton(host, "Передать").click());
    await settle();

    expect(postMock).toHaveBeenCalledTimes(1);
    expect(postMock).toHaveBeenCalledWith("/api/documents/dispatch", {});
    expect(host.textContent).toContain("Отправлено");
    expect(() => findButton(host, "Передать водителю")).toThrow();
  });
});
