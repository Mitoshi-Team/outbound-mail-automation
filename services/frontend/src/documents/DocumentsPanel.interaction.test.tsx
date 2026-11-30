// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// API-клиент замокан: сеть в unit-тестах не используется (RT-009)
vi.mock("../shared/api/client", () => ({
  api: { GET: vi.fn(), POST: vi.fn() },
}));
vi.mock("../containers/containerActions", () => ({
  loadContainers: vi.fn().mockResolvedValue(undefined),
}));

import { api } from "../shared/api/client";
import { useAppStore } from "../store/useAppStore";
import type { DocumentItem } from "../shared/types";
import { DocumentsPanel } from "./DocumentsPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const getMock = vi.mocked(api.GET);
const postMock = vi.mocked(api.POST);

const invoiceDocument: DocumentItem = {
  document_type: "invoice",
  invoice_id: 12,
  number: "8300000000000012",
  direction: "Москва 101000",
  label_printed: false,
  formed_at: "2026-11-30T12:00:00Z",
};

function setInputValue(input: HTMLInputElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

function findInput(host: HTMLElement, label: string): HTMLInputElement {
  const input = [...host.querySelectorAll("input")]
    .find((candidate) => candidate.getAttribute("aria-label") === label);
  if (!input) throw new Error(`Поле «${label}» не найдено`);
  return input;
}

function findButton(host: HTMLElement, label: string): HTMLButtonElement {
  const button = [...host.querySelectorAll("button")]
    .find((candidate) => candidate.textContent === label);
  if (!button) throw new Error(`Кнопка «${label}» не найдена`);
  return button;
}

async function settle(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("DocumentsPanel — поиск и повторная печать (issue #32)", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(async () => {
    getMock.mockReset();
    postMock.mockReset();
    getMock.mockResolvedValue({
      data: { total: 1, items: [invoiceDocument] },
      error: undefined,
    } as never);
    useAppStore.getState().reset();
    useAppStore.getState().setActiveModule("documents");
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => root.render(<DocumentsPanel />));
    await settle();
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
  });

  it("форма передаёт ШИ, включительные даты и направление одним поисковым запросом", async () => {
    getMock.mockClear();

    await act(async () => setInputValue(
      findInput(host, "ШИ ёмкости или номер накладной"),
      "8300000000000012",
    ));
    await act(async () => setInputValue(findInput(host, "Дата формирования с"), "2026-11-01"));
    await act(async () => setInputValue(findInput(host, "Дата формирования по"), "2026-11-30"));
    await act(async () => setInputValue(findInput(host, "Направление"), "Москва"));

    const form = host.querySelector("form");
    if (!form) throw new Error("Форма поиска не найдена");
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    await settle();

    expect(getMock).toHaveBeenCalledTimes(1);
    expect(getMock).toHaveBeenCalledWith("/api/documents", {
      params: {
        query: {
          q: "8300000000000012",
          date_from: "2026-11-01",
          date_to: "2026-11-30",
          direction: "Москва",
        },
      },
    });
  });

  it("успешная пустая выдача показывает понятное состояние", async () => {
    getMock.mockResolvedValue({ data: { total: 0, items: [] }, error: undefined } as never);

    await act(async () => findButton(host, "Найти").click());
    await settle();

    expect(host.textContent).toContain("Документы не найдены. Измените реквизиты поиска.");
    expect(host.textContent).toContain("Найдено документов: 0");
    expect(host.textContent).not.toContain("Печать не выполнена");
  });

  it("перевёрнутый диапазон дат не вызывает API и объясняет ошибку", async () => {
    getMock.mockClear();
    await act(async () => setInputValue(findInput(host, "Дата формирования с"), "2026-11-30"));
    await act(async () => setInputValue(findInput(host, "Дата формирования по"), "2026-11-01"));

    await act(async () => findButton(host, "Найти").click());
    await settle();

    expect(getMock).not.toHaveBeenCalled();
    expect(host.textContent).toContain("Дата начала не может быть позже даты окончания.");
  });

  it("повторная печать открывает именно выбранную сохранённую ф.23а", async () => {
    getMock.mockImplementation(async (path: string) => {
      if (path === "/api/documents/outgoing-invoice/{invoice_id}") {
        return {
          data: "<html><head><title>Накладная ф.23а 8300000000000012</title></head><body>копия</body></html>",
          error: undefined,
        };
      }
      return { data: { total: 1, items: [invoiceDocument] }, error: undefined };
    });

    await act(async () => findButton(host, "Повторная печать").click());
    await settle();

    expect(getMock).toHaveBeenCalledWith("/api/documents/outgoing-invoice/{invoice_id}", {
      params: { path: { invoice_id: 12 } },
      parseAs: "text",
    });
    const frame = host.querySelector("iframe");
    expect(frame).not.toBeNull();
    expect(frame?.getAttribute("srcdoc")).toContain("копия");
    expect(host.textContent).toContain("Накладная ф.23а 8300000000000012");
    expect(postMock).not.toHaveBeenCalled();
  });
});
