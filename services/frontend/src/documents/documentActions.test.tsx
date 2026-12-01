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
  dispatchShipments,
  documentTitleFromHtml,
  loadOutgoingInvoice,
  printContainerLabel,
  printF16,
  reprintContainerLabel,
  reprintF16,
} from "./documentActions";
import { applyPageTitle } from "./pageTitle";

const getMock = vi.mocked(api.GET);
const postMock = vi.mocked(api.POST);

const closedContainer = {
  id: 7,
  barcode: "8200000000000007",
  direction: "Москва 101000",
  category: "заказная",
  container_kind: "ящик",
  content_kind: "С рег. отправлениями",
  tara_model: null,
  tara_number: null,
  seal_number: null,
  tara_weight_g: 0,
  weight_g: 4000,
  max_weight_g: 10000,
  status: "closed",
  label_printed: false,
  items: [],
} as unknown as Container;

// BR-004: виртуальная группа РПО — ф.16 доступна и без закрытия
const rpoGroup = {
  id: 9,
  barcode: "8200000000000009",
  direction: null,
  category: "сборная",
  container_kind: "группа РПО",
  content_kind: "С рег. отправлениями",
  tara_model: "Без тары",
  tara_number: null,
  seal_number: null,
  tara_weight_g: 0,
  weight_g: 503_000,
  max_weight_g: null,
  status: "open",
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

describe("Передача водителю (issue #31, BR-012)", () => {
  it("успешный POST возвращает дату рейса и признак повтора", async () => {
    postMock.mockResolvedValueOnce({
      data: { dispatched_at: "2026-11-30T10:00:00", containers_count: 2, already_dispatched: false },
      error: undefined,
    } as never);

    const result = await dispatchShipments();
    expect(postMock).toHaveBeenCalledWith("/api/documents/dispatch", {});
    expect(result).toEqual({
      ok: true,
      dispatchedAt: "2026-11-30T10:00:00",
      containersCount: 2,
      alreadyDispatched: false,
    });
  });

  it("ошибка API — причина без изменения состояния", async () => {
    postMock.mockResolvedValueOnce({
      data: undefined,
      error: { status: 409, detail: "нет сформированной почты" },
    } as never);
    const result = await dispatchShipments();
    expect(result).toEqual({ ok: false, error: "нет сформированной почты" });
  });
});

describe("Панель документов (рабочее место, SC-008)", () => {
  const noop = () => undefined;

  it("для закрытой ёмкости доступна печать ярлыка; накладная — всегда", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[closedContainer]}
        preview={null}
        rpoGroups={[]}
        printError={null}
        candidatesCount={0}
        allDispatched={false}
        dispatchState={{ confirming: false, error: null, dispatchedAt: null }}
        dispatching={false}
        refreshFailedAfterDispatch={false}
        onDispatch={noop}
        onDispatchConfirm={noop}
        onDispatchCancel={noop}
        onPrintLabel={noop}
        onPrintF16={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Документы и вывоз");
    expect(html).toContain("Накладная ф.23а");
    expect(html).toContain("Печать ярлыка");
    expect(html).toContain("Москва 101000");
    // Кнопки документа — отдельной строкой-футером карточки, не «после текста»
    expect(html).toContain("document-card__actions");
  });

  it("нет закрытых ёмкостей — подсказка вместо пустой панели", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[]}
        preview={null}
        rpoGroups={[]}
        printError={null}
        candidatesCount={0}
        allDispatched={false}
        dispatchState={{ confirming: false, error: null, dispatchedAt: null }}
        dispatching={false}
        refreshFailedAfterDispatch={false}
        onDispatch={noop}
        onDispatchConfirm={noop}
        onDispatchCancel={noop}
        onPrintLabel={noop}
        onPrintF16={noop}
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
        rpoGroups={[]}
        printError={null}
        candidatesCount={0}
        allDispatched={false}
        dispatchState={{ confirming: false, error: null, dispatchedAt: null }}
        dispatching={false}
        refreshFailedAfterDispatch={false}
        onDispatch={noop}
        onDispatchConfirm={noop}
        onDispatchCancel={noop}
        onPrintLabel={noop}
        onPrintF16={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Повторная печать ярлыка");
    expect(html).toContain("ярлык напечатан");
  });

  it("сбой печати — предупреждение с причиной и кнопкой «Повторить печать» (SC-008)", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[closedContainer]}
        preview={null}
        rpoGroups={[]}
        printError={{
          message: "принтер недоступен",
          target: { kind: "label", containerId: 7, reprint: false },
        }}
        candidatesCount={0}
        allDispatched={false}
        dispatchState={{ confirming: false, error: null, dispatchedAt: null }}
        dispatching={false}
        refreshFailedAfterDispatch={false}
        onDispatch={noop}
        onDispatchConfirm={noop}
        onDispatchCancel={noop}
        onPrintLabel={noop}
        onPrintF16={noop}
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

  it("группа РПО — ф.16 доступна без закрытия (BR-004: группа уезжает открытой)", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[]}
        rpoGroups={[rpoGroup]}
        preview={null}
        printError={null}
        candidatesCount={0}
        allDispatched={false}
        dispatchState={{ confirming: false, error: null, dispatchedAt: null }}
        dispatching={false}
        refreshFailedAfterDispatch={false}
        onDispatch={noop}
        onDispatchConfirm={noop}
        onDispatchCancel={noop}
        onPrintLabel={noop}
        onPrintF16={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Группы РПО");
    expect(html).toContain("Печать ф.16");
    expect(html).toContain("Повторная печать ф.16");
  });

  it("подтверждение вывоза — предупреждение с отдельными кнопками (issue #31)", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[{ ...closedContainer, label_printed: true } as unknown as Container]}
        preview={null}
        rpoGroups={[]}
        printError={null}
        candidatesCount={1}
        allDispatched={false}
        dispatchState={{ confirming: true, error: null, dispatchedAt: null }}
        dispatching={false}
        refreshFailedAfterDispatch={false}
        onDispatch={noop}
        onDispatchConfirm={noop}
        onDispatchCancel={noop}
        onPrintLabel={noop}
        onPrintF16={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Передать всю сформированную почту");
    expect(html).toContain("Передать</button>");
    expect(html).toContain("Отменить");
  });

  it("после вывоза карточка и накладная показывают «Отправлено» (issue #31)", () => {
    const html = renderToStaticMarkup(
      <DocumentsView
        closed={[{ ...closedContainer, status: "dispatched", label_printed: true } as unknown as Container]}
        preview={null}
        rpoGroups={[]}
        printError={null}
        candidatesCount={1}
        allDispatched
        dispatchState={{ confirming: false, error: null, dispatchedAt: "2026-11-30T10:00:00" }}
        dispatching={false}
        refreshFailedAfterDispatch={false}
        onDispatch={noop}
        onDispatchConfirm={noop}
        onDispatchCancel={noop}
        onPrintLabel={noop}
        onPrintF16={noop}
        onPrintInvoice={noop}
        onRetry={noop}
        onClosePreview={noop}
      />,
    );

    expect(html).toContain("Отправлено");
    expect(html).not.toContain("Передать водителю");
  });
});
