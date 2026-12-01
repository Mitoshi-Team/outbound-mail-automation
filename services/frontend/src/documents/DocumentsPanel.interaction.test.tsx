// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// API-клиент замокан: сеть в unit-тестах не используется (RT-009)
vi.mock("../shared/api/client", () => ({
  api: { GET: vi.fn(), POST: vi.fn() },
}));
vi.mock("../containers/containerActions", () => ({
  loadContainers: vi.fn().mockResolvedValue(true),
}));

import { loadContainers } from "../containers/containerActions";
import { api } from "../shared/api/client";
import { useAppStore } from "../store/useAppStore";
import type { Container, DocumentItem } from "../shared/types";
import { DocumentsPanel } from "./DocumentsPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const getMock = vi.mocked(api.GET);
const postMock = vi.mocked(api.POST);
const loadContainersMock = vi.mocked(loadContainers);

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
    loadContainersMock.mockReset().mockResolvedValue(true);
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
          limit: 50,
          offset: 0,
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

  it("после задержанной печати обновляет последние отправленные фильтры", async () => {
    const currentInvoice = {
      ...invoiceDocument,
      invoice_id: 13,
      number: "8300000000000013",
    };
    const draftNumber = "8290000000000001";
    const draftInvoice = {
      ...invoiceDocument,
      invoice_id: 14,
      number: draftNumber,
    };
    let resolvePrint!: (value: { data: string; error?: undefined }) => void;
    const delayedPrint = new Promise<{ data: string; error?: undefined }>((resolve) => {
      resolvePrint = resolve;
    });
    postMock.mockReturnValueOnce(delayedPrint as never);
    getMock.mockImplementation(async (path: string, options?: unknown) => {
      if (path !== "/api/documents") throw new Error("Неожиданный запрос");
      const { query } = (options as { params: { query: { q?: string } } }).params;
      return {
        data: query.q === currentInvoice.number
          ? { total: 1, items: [currentInvoice] }
          : query.q === draftNumber
            ? { total: 1, items: [draftInvoice] }
            : { total: 1, items: [invoiceDocument] },
        error: undefined,
      };
    });

    await act(async () => findButton(host, "Накладная ф.23а (вся исходящая почта)").click());
    expect(postMock).toHaveBeenCalledTimes(1);

    await act(async () => setInputValue(
      findInput(host, "ШИ ёмкости или номер накладной"),
      currentInvoice.number,
    ));
    await act(async () => findButton(host, "Найти").click());
    await settle();
    await act(async () => setInputValue(
      findInput(host, "ШИ ёмкости или номер накладной"),
      draftNumber,
    ));

    await act(async () => {
      resolvePrint({
        data: "<html><head><title>Накладная ф.23а</title></head><body>сохранено</body></html>",
      });
      await delayedPrint;
    });
    await settle();

    const searches = (getMock.mock.calls as unknown as Array<[string, unknown?]>).filter(([path]) => path === "/api/documents");
    const lastSearch = searches.at(-1);
    expect(lastSearch?.[1]).toMatchObject({
      params: { query: { q: currentInvoice.number, limit: 50, offset: 0 } },
    });
    expect(findInput(host, "ШИ ёмкости или номер накладной").value).toBe(draftNumber);
    const results = host.querySelector(".documents-grid")?.textContent ?? "";
    expect(results).toContain(currentInvoice.number);
    expect(results).not.toContain(invoiceDocument.number);
    expect(results).not.toContain(draftNumber);
  });

  it("загружает следующую страницу с теми же фильтрами", async () => {
    const nextInvoice = {
      ...invoiceDocument,
      invoice_id: 13,
      number: "8300000000000013",
    };
    getMock.mockClear();
    getMock.mockImplementation(async (path: string, options?: unknown) => {
      if (path !== "/api/documents") throw new Error("Неожиданный запрос");
      const { query } = (options as { params: { query: { offset?: number } } }).params;
      return {
        data: query.offset === 50
          ? { total: 51, items: [nextInvoice] }
          : { total: 51, items: [invoiceDocument] },
        error: undefined,
      };
    });

    await act(async () => findButton(host, "Найти").click());
    await settle();
    expect(findButton(host, "Назад").disabled).toBe(true);
    expect(findButton(host, "Вперёд").disabled).toBe(false);

    await act(async () => findButton(host, "Вперёд").click());
    await settle();

    const lastSearch = (getMock.mock.calls as unknown as Array<[string, unknown?]>).at(-1);
    expect(lastSearch?.[1]).toMatchObject({
      params: { query: { limit: 50, offset: 50 } },
    });
    expect(host.textContent).toContain(nextInvoice.number);
    expect(host.textContent).toContain("Показано: 51–51 из 51");
    expect(findButton(host, "Назад").disabled).toBe(false);
    expect(findButton(host, "Вперёд").disabled).toBe(true);
  });

  it("переключает страницу с фильтрами последнего отправленного поиска", async () => {
    // Scenario: поиск ранее сформированных документов — редактирование поля ещё не является новым поиском.
    const submittedNumber = "8300000000000012";
    const editedNumber = "8290000000000001";
    const nextInvoice = {
      ...invoiceDocument,
      invoice_id: 13,
      number: "8300000000000013",
    };
    getMock.mockClear();
    getMock.mockImplementation(async (path: string, options?: unknown) => {
      if (path !== "/api/documents") throw new Error("Неожиданный запрос");
      const { query } = (options as { params: { query: { offset?: number } } }).params;
      return {
        data: {
          total: 51,
          items: query.offset === 50 ? [nextInvoice] : [invoiceDocument],
        },
        error: undefined,
      };
    });

    await act(async () => setInputValue(
      findInput(host, "ШИ ёмкости или номер накладной"),
      submittedNumber,
    ));
    await act(async () => findButton(host, "Найти").click());
    await settle();
    await act(async () => setInputValue(
      findInput(host, "ШИ ёмкости или номер накладной"),
      editedNumber,
    ));
    await act(async () => findButton(host, "Вперёд").click());
    await settle();

    const lastSearch = (getMock.mock.calls as unknown as Array<[string, unknown?]>).at(-1);
    expect(lastSearch?.[1]).toMatchObject({
      params: { query: { q: submittedNumber, limit: 50, offset: 50 } },
    });
    expect(findInput(host, "ШИ ёмкости или номер накладной").value).toBe(editedNumber);
    expect(host.textContent).toContain(nextInvoice.number);
  });

  it("при сокращении выдачи на второй странице загружает последнюю доступную", async () => {
    // Scenario: поиск ранее сформированных документов — пустой offset не скрывает существующие результаты.
    const nextInvoice = {
      ...invoiceDocument,
      invoice_id: 13,
      number: "8300000000000013",
    };
    let shortened = false;
    getMock.mockClear();
    getMock.mockImplementation(async (path: string, options?: unknown) => {
      if (path !== "/api/documents") throw new Error("Неожиданный запрос");
      const { query } = (options as { params: { query: { offset?: number } } }).params;
      if (shortened && query.offset === 50) {
        return { data: { total: 50, items: [] }, error: undefined };
      }
      return {
        data: {
          total: shortened ? 50 : 51,
          items: query.offset === 50 ? [nextInvoice] : [invoiceDocument],
        },
        error: undefined,
      };
    });

    await act(async () => findButton(host, "Найти").click());
    await settle();
    await act(async () => findButton(host, "Вперёд").click());
    await settle();
    expect(host.textContent).toContain("Показано: 51–51 из 51");

    shortened = true;
    postMock.mockResolvedValue({
      data: "<html><head><title>Накладная ф.23а</title></head><body>сохранено</body></html>",
      error: undefined,
    } as never);
    await act(async () => findButton(host, "Накладная ф.23а (вся исходящая почта)").click());
    await settle();

    const offsets = (getMock.mock.calls as unknown as Array<[string, {
      params: { query: { offset: number } };
    }?]>).map(([, options]) => options?.params.query.offset);
    expect(offsets).toEqual([0, 50, 50, 0]);
    expect(host.textContent).toContain("Найдено документов: 50");
    expect(host.textContent).toContain(invoiceDocument.number);
    expect(host.textContent).not.toContain("Документы не найдены");
  });

  it.each([
    { name: "первичной печати ф.23а", action: "invoice" },
    { name: "первичной печати ярлыка", action: "label" },
    { name: "первичной печати ф.16", action: "f16" },
    { name: "автообновления документов", action: "effect" },
  ] as const)("после $name сохраняет отправленный поиск при черновом ШИ", async ({ action }) => {
    // Scenario: поиск по реквизитам — обновление не применяет черновое поле без submit.
    const submittedNumber = "830000000000";
    const draftNumber = "8290000000000001";
    const documentType = action === "label" ? "label" : action === "f16" ? "f16" : "invoice";
    const firstPageDocument: DocumentItem = documentType === "invoice"
      ? invoiceDocument
      : {
        document_type: documentType,
        container_id: 101,
        container_kind: documentType === "f16" ? "группа РПО" : "ящик",
        barcode: "8290000000000101",
        direction: "Москва 101000",
        status: "closed",
        label_printed: false,
        formed_at: "2026-11-30T12:00:00Z",
      };
    const secondPageDocument: DocumentItem = documentType === "invoice"
      ? { ...invoiceDocument, invoice_id: 13, number: "8300000000000013" }
      : { ...firstPageDocument, container_id: 102, barcode: "8290000000000102" };
    const draftDocument: DocumentItem = {
      ...secondPageDocument,
      invoice_id: 14,
      container_id: 103,
      number: draftNumber,
      barcode: draftNumber,
    };
    getMock.mockClear();
    getMock.mockImplementation(async (path: string, options?: unknown) => {
      if (path !== "/api/documents") throw new Error("Неожиданный запрос");
      const { query } = (options as {
        params: { query: { q?: string; offset?: number } };
      }).params;
      return {
        data: query.q === draftNumber
          ? { total: 1, items: [draftDocument] }
          : {
            total: 51,
            items: [query.offset === 50 ? secondPageDocument : firstPageDocument],
          },
        error: undefined,
      };
    });

    await act(async () => setInputValue(
      findInput(host, "ШИ ёмкости или номер накладной"),
      submittedNumber,
    ));
    await act(async () => findButton(host, "Найти").click());
    await settle();
    await act(async () => findButton(host, "Вперёд").click());
    await settle();
    expect(host.textContent).toContain("Показано: 51–51 из 51");
    await act(async () => setInputValue(
      findInput(host, "ШИ ёмкости или номер накладной"),
      draftNumber,
    ));
    const actionStart = getMock.mock.calls.length;

    if (action === "effect") {
      await act(async () => useAppStore.getState().setActiveModule("containers"));
      await settle();
      await act(async () => useAppStore.getState().setActiveModule("documents"));
      await settle();
    } else {
      if (action === "label") {
        loadContainersMock.mockImplementation(async () => {
          useAppStore.getState().setContainers([]);
          return true;
        });
      }
      postMock.mockResolvedValue({
        data: "<html><head><title>Документ</title></head><body>сохранено</body></html>",
        error: undefined,
      } as never);
      const buttonLabel = action === "invoice"
        ? "Накладная ф.23а (вся исходящая почта)"
        : action === "label" ? "Печать ярлыка" : "Печать ф.16";
      await act(async () => findButton(host, buttonLabel).click());
      await settle();
      await settle();
      await act(async () => findButton(host, "Закрыть").click());
    }

    const refreshSearches = (getMock.mock.calls.slice(actionStart) as unknown as Array<[
      string,
      unknown?,
    ]>).filter(([path]) => path === "/api/documents");
    expect(refreshSearches.length).toBeGreaterThan(0);
    for (const [, options] of refreshSearches) {
      expect(options).toMatchObject({
        params: { query: { q: submittedNumber, limit: 50, offset: 50 } },
      });
    }
    expect(findInput(host, "ШИ ёмкости или номер накладной").value).toBe(draftNumber);
    const results = host.querySelector(".documents-grid")?.textContent ?? "";
    const secondPageIdentifier = secondPageDocument.number ?? secondPageDocument.barcode ?? "";
    expect(results).toContain(secondPageIdentifier);
    expect(results).not.toContain(draftNumber);
  });

  it("подтверждает вывоз один раз и разрешает следующий рейс после ошибки чтения", async () => {
    const ready: Container = {
      id: 7, container_kind: "ящик", status: "closed", label_printed: true,
      weight_g: 4000, tara_weight_g: 0, items: [],
    };
    await act(async () => useAppStore.getState().setContainers([ready]));
    loadContainersMock.mockResolvedValueOnce(false);
    postMock.mockResolvedValueOnce({
      data: {
        dispatched_at: "2026-11-30T10:00:00", containers_count: 1,
        already_dispatched: false, container_ids: [ready.id],
      },
      error: undefined,
    } as never);

    await act(async () => findButton(host, "Передать водителю").click());
    expect(postMock).not.toHaveBeenCalled();
    await act(async () => findButton(host, "Отменить").click());
    expect(postMock).not.toHaveBeenCalled();
    await act(async () => findButton(host, "Передать водителю").click());
    await act(async () => {
      const confirm = findButton(host, "Передать");
      confirm.click();
      confirm.click();
    });
    await settle();

    expect(postMock).toHaveBeenCalledTimes(1);
    expect(postMock).toHaveBeenCalledWith("/api/documents/dispatch", {});
    expect(useAppStore.getState().containers[0].status).toBe("dispatched");
    expect(host.textContent).toContain("Не удалось обновить список ёмкостей");
    expect(() => findButton(host, "Передать водителю")).toThrow();

    const [dispatched] = useAppStore.getState().containers;
    await act(async () => useAppStore.getState().setContainers([dispatched, { ...ready, id: 8 }]));
    expect(findButton(host, "Передать водителю")).toBeTruthy();
    expect(host.textContent).not.toContain("Не удалось обновить список ёмкостей");
  });
});
