import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

// API-клиент замокан: сети в unit-тестах нет (RT-009)
vi.mock("../shared/api/client", () => ({
  api: { GET: vi.fn(), POST: vi.fn() },
}));
// Панель синхронизирует флаг «ярлык напечатан» через действие ёмкостей — глушим
vi.mock("../containers/containerActions", () => ({
  loadContainers: vi.fn().mockResolvedValue(undefined),
}));

import { api } from "../shared/api/client";
import type { DocumentItem } from "../shared/types";
import { DocumentsView } from "./DocumentsPanel";
import {
  documentTitleFromHtml,
  loadOutgoingInvoice,
  printContainerLabel,
  printF16,
  printOutgoingInvoice,
  reprintContainerLabel,
  reprintF16,
  reprintOutgoingInvoice,
  searchDocuments,
} from "./documentActions";
import { applyPageTitle } from "./pageTitle";

const getMock = vi.mocked(api.GET);
const postMock = vi.mocked(api.POST);

const labelDocument: DocumentItem = {
  document_type: "label",
  container_id: 7,
  barcode: "8200000000000007",
  direction: "Москва 101000",
  container_kind: "ящик",
  status: "closed",
  label_printed: false,
  formed_at: "2026-11-30T10:00:00Z",
};

const f16Document: DocumentItem = {
  document_type: "f16",
  container_id: 9,
  barcode: "8200000000000009",
  direction: "Екатеринбург 620000",
  container_kind: "группа РПО",
  status: "open",
  label_printed: false,
  formed_at: "2026-11-30T11:00:00Z",
};

const invoiceDocument: DocumentItem = {
  document_type: "invoice",
  invoice_id: 12,
  number: "8300000000000012",
  direction: "Москва 101000",
  label_printed: false,
  formed_at: "2026-11-30T12:00:00Z",
};

beforeEach(() => {
  vi.clearAllMocks();
});

describe("Поиск ранее сформированных документов (issue #32)", () => {
  it("передаёт ШИ/номер, обе даты, направление и первую страницу в GET /api/documents", async () => {
    getMock.mockResolvedValueOnce({
      data: { total: 1, items: [labelDocument] },
      error: undefined,
    } as never);

    const result = await searchDocuments({
      q: " 8200000000000007 ",
      date_from: "2026-11-01",
      date_to: "2026-11-30",
      direction: " Москва ",
    });

    expect(result).toEqual({ ok: true, total: 1, items: [labelDocument] });
    expect(getMock).toHaveBeenCalledWith("/api/documents", {
      params: {
        query: {
          q: "8200000000000007",
          date_from: "2026-11-01",
          date_to: "2026-11-30",
          direction: "Москва",
          limit: 50,
          offset: 0,
        },
      },
    });
  });

  it("пустые реквизиты не отправляет; пустая выдача — успешный результат", async () => {
    getMock.mockResolvedValueOnce({ data: { total: 0, items: [] }, error: undefined } as never);

    const result = await searchDocuments({ q: " ", date_from: "", date_to: "", direction: " " });

    expect(result).toEqual({ ok: true, total: 0, items: [] });
    expect(getMock).toHaveBeenCalledWith("/api/documents", {
      params: {
        query: {
          q: undefined,
          date_from: undefined,
          date_to: undefined,
          direction: undefined,
          limit: 50,
          offset: 0,
        },
      },
    });
  });
});

describe("Печать ярлыка ёмкости (спека documents, SC-006)", () => {
  it("первичная печать — POST label, возвращает HTML печатной формы", async () => {
    postMock.mockResolvedValueOnce({ data: "<html>Ярлык</html>", error: undefined } as never);

    const result = await printContainerLabel(7);

    expect(result).toEqual({ ok: true, html: "<html>Ярлык</html>" });
    expect(postMock).toHaveBeenCalledWith("/api/documents/containers/{container_id}/label", {
      params: { path: { container_id: 7 } },
      parseAs: "text",
    });
  });

  it("повторная печать — GET того же endpoint (SC-006, BR-016)", async () => {
    getMock.mockResolvedValueOnce({ data: "<html>Ярлык</html>", error: undefined } as never);

    const result = await reprintContainerLabel(7);

    expect(result).toEqual({ ok: true, html: "<html>Ярлык</html>" });
    expect(getMock).toHaveBeenCalledWith("/api/documents/containers/{container_id}/label", {
      params: { path: { container_id: 7 } },
      parseAs: "text",
    });
  });
});

describe("Ошибка печати — документ не теряется (SC-008)", () => {
  it("отказ бэкенда → PrintResult с причиной, без HTML", async () => {
    postMock.mockResolvedValueOnce({
      data: undefined,
      error: { detail: "Ёмкость не найдена" },
    } as never);

    const result = await printContainerLabel(7);

    expect(result).toEqual({ ok: false, error: "Ёмкость не найдена" });
  });

  it("сетевой сбой → причина из исключения, панель не падает", async () => {
    postMock.mockRejectedValueOnce(new Error("Network error"));

    const result = await printContainerLabel(7);

    expect(result.ok).toBe(false);
  });

  it("повтор печати после сбоя завершается успехом (SC-008: печать перезапускается)", async () => {
    postMock.mockResolvedValueOnce({ data: undefined, error: { detail: "принтер недоступен" } } as never);
    const failed = await printContainerLabel(7);
    expect(failed.ok).toBe(false);

    postMock.mockResolvedValueOnce({ data: "<html>Ярлык</html>", error: undefined } as never);
    const retried = await printContainerLabel(7);

    expect(retried).toEqual({ ok: true, html: "<html>Ярлык</html>" });
    expect(postMock).toHaveBeenCalledTimes(2);
  });

  it("live-preview ф.23а — исходный GET; ошибка отдаёт причину (SC-008)", async () => {
    getMock.mockResolvedValueOnce({ data: undefined, error: { detail: "БД недоступна" } } as never);
    const failed = await loadOutgoingInvoice();
    expect(failed).toEqual({ ok: false, error: "БД недоступна" });

    getMock.mockResolvedValueOnce({ data: "<html>ф.23а</html>", error: undefined } as never);
    const ok = await loadOutgoingInvoice();
    expect(ok).toEqual({ ok: true, html: "<html>ф.23а</html>" });
    expect(getMock).toHaveBeenCalledWith("/api/documents/outgoing-invoice", { parseAs: "text" });
  });
});

describe("Ф.23а: первичная печать и сохранённые версии (issue #32)", () => {
  it("первичная печать — POST и сохранение снимка накладной", async () => {
    postMock.mockResolvedValueOnce({ data: "<html>ф.23а</html>", error: undefined } as never);

    const result = await printOutgoingInvoice();

    expect(result).toEqual({ ok: true, html: "<html>ф.23а</html>" });
    expect(postMock).toHaveBeenCalledWith("/api/documents/outgoing-invoice", { parseAs: "text" });
  });

  it("открытие и повторная печать — GET конкретной сохранённой версии", async () => {
    getMock.mockResolvedValueOnce({ data: "<html>ф.23а · копия</html>", error: undefined } as never);

    const result = await reprintOutgoingInvoice(12);

    expect(result).toEqual({ ok: true, html: "<html>ф.23а · копия</html>" });
    expect(getMock).toHaveBeenCalledWith("/api/documents/outgoing-invoice/{invoice_id}", {
      params: { path: { invoice_id: 12 } },
      parseAs: "text",
    });
  });
});

describe("Ф.16 на группу РПО (спека containers, BR-004, SC-010)", () => {
  it("первичная печать — POST f16, повторная — GET с водяным знаком", async () => {
    postMock.mockResolvedValueOnce({ data: "<html>ф.16</html>", error: undefined } as never);
    const first = await printF16(9);
    expect(first).toEqual({ ok: true, html: "<html>ф.16</html>" });
    expect(postMock).toHaveBeenCalledWith("/api/documents/containers/{container_id}/f16", {
      params: { path: { container_id: 9 } },
      parseAs: "text",
    });

    getMock.mockResolvedValueOnce({ data: "<html>ф.16 повтор</html>", error: undefined } as never);
    const reprint = await reprintF16(9);
    expect(reprint).toEqual({ ok: true, html: "<html>ф.16 повтор</html>" });
    expect(getMock).toHaveBeenCalledWith("/api/documents/containers/{container_id}/f16", {
      params: { path: { container_id: 9 } },
      parseAs: "text",
    });
  });

  it("отказ ф.16 отдаёт причину — документ не теряется (SC-008)", async () => {
    postMock.mockResolvedValueOnce({ data: undefined, error: { detail: "нет вложений" } } as never);
    const failed = await printF16(9);
    expect(failed).toEqual({ ok: false, error: "нет вложений" });
  });
});

describe("Имя файла «Сохранить как PDF» (issue #21: предлагается сразу, без ручного ввода)", () => {
  it("титул печатной формы извлекается из HTML бэкенда (<title>)", () => {
    expect(documentTitleFromHtml("<html><head><title>Ярлык ёмкости 8200000000000006</title></head></html>"))
      .toBe("Ярлык ёмкости 8200000000000006");
    expect(documentTitleFromHtml("<title>Накладная ф.23а 29.11.2026</title><body/>"))
      .toBe("Накладная ф.23а 29.11.2026");
    expect(documentTitleFromHtml("<title>Накладная &amp; ведомость</title>"))
      .toBe("Накладная & ведомость");
    expect(documentTitleFromHtml("<html><body>без титула</body></html>")).toBe("");
  });

  it("пока превью открыто, титул страницы = титул формы; при закрытии — восстановлен", () => {
    const doc = { title: "Документы и вывоз" };

    const restore = applyPageTitle(doc, "Ярлык ёмкости 8200000000000006");
    expect(doc.title).toBe("Ярлык ёмкости 8200000000000006");

    restore();
    expect(doc.title).toBe("Документы и вывоз");
  });
});

describe("Панель документов (рабочее место, SC-006/SC-007/SC-008)", () => {
  const noop = () => undefined;
  const filters = { q: "", date_from: "", date_to: "", direction: "" };
  const baseProps: Parameters<typeof DocumentsView>[0] = {
    items: [],
    total: 0,
    offset: 0,
    filters,
    isLoading: false,
    loadError: null,
    preview: null,
    printError: null,
    onFiltersChange: noop,
    onSearch: noop,
    onClearQuery: noop,
    onResetFilters: noop,
    onPageChange: noop,
    onOpenDocument: noop,
    onPrintDocument: noop,
    onPrintInvoice: noop,
    onRetry: noop,
    onClosePreview: noop,
  };
  const renderDocuments = (overrides: Partial<Parameters<typeof DocumentsView>[0]> = {}) =>
    renderToStaticMarkup(<DocumentsView {...baseProps} {...overrides} />);

  it("карточка закрытой ёмкости содержит реквизиты и печать ярлыка", () => {
    const html = renderDocuments({ items: [labelDocument], total: 1 });

    expect(html).toContain("Документы и вывоз");
    expect(html).toContain("Накладная ф.23а (вся исходящая почта)");
    expect(html).toContain("Печать ярлыка");
    expect(html).toContain("Москва 101000");
    expect(html).toContain("8200000000000007");
    expect(html).toContain("document-card__actions");
  });

  it("пустая выдача — понятное состояние вместо пустой панели", () => {
    const html = renderDocuments();

    expect(html).toContain("Документы не найдены. Измените реквизиты поиска.");
    expect(html).toContain("Найдено документов");
  });

  it("напечатанный ярлык — кнопка «Повторная печать ярлыка» (SC-006)", () => {
    const html = renderDocuments({
      items: [{ ...labelDocument, label_printed: true }],
      total: 1,
    });

    expect(html).toContain("Повторная печать ярлыка");
    expect(html).toContain("ярлык напечатан");
  });

  it("сбой печати — предупреждение с причиной, повтором и сохранённой карточкой (SC-008)", () => {
    const html = renderDocuments({
      items: [labelDocument],
      total: 1,
      printError: {
        message: "принтер недоступен",
        target: { kind: "label", containerId: 7, reprint: false },
      },
    });

    expect(html).toContain("Печать не выполнена");
    expect(html).toContain("принтер недоступен");
    expect(html).toContain("Повторить печать");
    expect(html).toContain("8200000000000007");
  });

  it("группа РПО — открытие, первичная и повторная печать ф.16 доступны без закрытия", () => {
    const html = renderDocuments({ items: [f16Document], total: 1 });

    expect(html).toContain("группа РПО");
    expect(html).toContain("Открыть");
    expect(html).toContain("Печать ф.16");
    expect(html).toContain("Повторная печать");
    expect(html).not.toContain("disabled");
  });

  it("сохранённая ф.23а показывает номер, дату и действия открытия/повтора", () => {
    const html = renderDocuments({ items: [invoiceDocument], total: 1 });

    expect(html).toContain("Накладная ф.23а · 8300000000000012");
    expect(html).toContain("накладная сохранена");
    expect(html).toContain("Открыть");
    expect(html).toContain("Повторная печать");
  });
});
