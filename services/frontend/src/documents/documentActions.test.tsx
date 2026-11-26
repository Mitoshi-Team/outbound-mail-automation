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
import type { Container } from "../shared/types";
import { DocumentsView } from "./DocumentsPanel";
import {
  loadOutgoingInvoice,
  printContainerLabel,
  reprintContainerLabel,
} from "./documentActions";

const getMock = vi.mocked(api.GET);
const postMock = vi.mocked(api.POST);

const closedContainer = {
  id: 7,
  barcode: "82000000000000007",
  direction: "Москва 101000",
  category: "заказная",
  container_kind: "ящик",
  tara_model: null,
  tara_number: null,
  seal_number: null,
  weight_g: 4000,
  max_weight_g: 10000,
  status: "closed",
  label_printed: false,
  items: [],
} as unknown as Container;

beforeEach(() => {
  vi.clearAllMocks();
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
    // Первая попытка — принтер недоступен
    postMock.mockResolvedValueOnce({ data: undefined, error: { detail: "принтер недоступен" } } as never);
    const failed = await printContainerLabel(7);
    expect(failed.ok).toBe(false);

    // Оператор жмёт «Повторить печать» — тот же вызов повторяется
    postMock.mockResolvedValueOnce({ data: "<html>Ярлык</html>", error: undefined } as never);
    const retried = await printContainerLabel(7);

    expect(retried).toEqual({ ok: true, html: "<html>Ярлык</html>" });
    expect(postMock).toHaveBeenCalledTimes(2);
  });

  it("накладная ф.23а — GET outgoing-invoice; ошибка отдаёт причину (SC-008)", async () => {
    getMock.mockResolvedValueOnce({ data: undefined, error: { detail: "БД недоступна" } } as never);
    const failed = await loadOutgoingInvoice();
    expect(failed).toEqual({ ok: false, error: "БД недоступна" });

    getMock.mockResolvedValueOnce({ data: "<html>ф.23а</html>", error: undefined } as never);
    const ok = await loadOutgoingInvoice();
    expect(ok).toEqual({ ok: true, html: "<html>ф.23а</html>" });
    expect(getMock).toHaveBeenCalledWith("/api/documents/outgoing-invoice", { parseAs: "text" });
  });
});

describe("Панель документов (рабочее место, SC-008)", () => {
  const noop = () => undefined;

  it("для закрытой ёмкости доступна печать ярлыка; накладная — всегда", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[closedContainer]}
        preview={null}
        printError={null}
        onPrintLabel={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Документы и вывоз");
    expect(html).toContain("Накладная ф.23а");
    expect(html).toContain("Печать ярлыка");
    expect(html).toContain("Москва 101000");
  });

  it("нет закрытых ёмкостей — подсказка вместо пустой панели", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[]}
        preview={null}
        printError={null}
        onPrintLabel={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Закрытых ёмкостей нет");
  });

  it("напечатанный ярлык — кнопка «Повторная печать» (SC-006)", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[{ ...closedContainer, label_printed: true } as unknown as Container]}
        preview={null}
        printError={null}
        onPrintLabel={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Повторная печать ярлыка");
  });

  it("сбой печати — предупреждение с причиной и кнопкой «Повторить печать» (SC-008)", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[closedContainer]}
        preview={null}
        printError={{
          message: "принтер недоступен",
          target: { kind: "label", containerId: 7, reprint: false },
        }}
        onPrintLabel={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Печать не выполнена");
    expect(html).toContain("принтер недоступен");
    expect(html).toContain("Повторить печать");
    // Документ не потерян: цель печати (ёмкость) по-прежнему в панели
    expect(html).toContain("№7");
  });
});
