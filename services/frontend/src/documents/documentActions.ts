import { api } from "../shared/api/client";
import { extractDetail } from "../shared/api/extractDetail";
import { DOCUMENTS_PAGE_SIZE } from "../shared/constants";
import type { DocumentItem } from "../shared/types";

// Действия способности «Документы и вывоз» (спека: openspec/specs/documents).
// Печатные формы — HTML от бэкенда (BR-011): превью в Modal, печать средствами
// браузера даёт PDF. Состояние поиска и печати локально для панели документов.

export type PrintResult = { ok: true; html: string } | { ok: false; error: string };

export type DocumentSearchFilters = {
  q?: string;
  date_from?: string;
  date_to?: string;
  direction?: string;
  limit?: number;
  offset?: number;
};

export type DocumentSearchResult =
  | { ok: true; total: number; items: DocumentItem[] }
  | { ok: false; error: string };

type RawResponse = { data?: unknown; error?: unknown };

/** Минимальное раскодирование сущностей в тексте <title> (escape бэкенда). */
function decodeHtmlEntities(text: string): string {
  return text
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'");
}

/**
 * Титул печатной формы из HTML бэкенда (<title>…</title>) — база предлагаемого
 * имени файла при «Сохранить как PDF» (issue #12, #21). Нет титула — пустая строка.
 */
export function documentTitleFromHtml(html: string): string {
  const match = /<title>([\s\S]*?)<\/title>/i.exec(html);
  return match ? decodeHtmlEntities(match[1].trim()) : "";
}

/**
 * Нормализует ответ API к PrintResult: HTML-документ или причина ошибки.
 * Сетевые сбои тоже перехватываются — печать деградирует в предупреждение
 * с повтором (SC-008), а не в падение панели (RT-008).
 */
async function toPrintResult(call: () => Promise<RawResponse>): Promise<PrintResult> {
  try {
    const { data, error } = await call();
    if (error === undefined && typeof data === "string") return { ok: true, html: data };
    return { ok: false, error: extractDetail(error) };
  } catch (err) {
    return { ok: false, error: extractDetail(err) };
  }
}

/** Поиск документов по реквизитам; пустая выдача — успешный результат (SC-006/SC-007). */
export async function searchDocuments(
  filters: DocumentSearchFilters,
): Promise<DocumentSearchResult> {
  try {
    const { data, error } = await api.GET("/api/documents", {
      params: {
        query: {
          q: filters.q?.trim() || undefined,
          date_from: filters.date_from || undefined,
          date_to: filters.date_to || undefined,
          direction: filters.direction?.trim() || undefined,
          limit: filters.limit ?? DOCUMENTS_PAGE_SIZE,
          offset: filters.offset ?? 0,
        },
      },
    });
    if (error === undefined && data) {
      return { ok: true, total: data.total, items: data.items };
    }
    return { ok: false, error: extractDetail(error) };
  } catch (error) {
    return { ok: false, error: extractDetail(error) };
  }
}

/** Первичная печать ярлыка: POST фиксирует «ярлык напечатан» (спека documents). */
export function printContainerLabel(containerId: number): Promise<PrintResult> {
  return toPrintResult(() =>
    api.POST("/api/documents/containers/{container_id}/label", {
      params: { path: { container_id: containerId } },
      parseAs: "text",
    }),
  );
}

/** Повторная печать ярлыка (SC-006): GET того же шаблона, с водяным знаком (BR-016). */
export function reprintContainerLabel(containerId: number): Promise<PrintResult> {
  return toPrintResult(() =>
    api.GET("/api/documents/containers/{container_id}/label", {
      params: { path: { container_id: containerId } },
      parseAs: "text",
    }),
  );
}

/** Live-preview ф.23а без записи истории — совместимый исходный GET. */
export function loadOutgoingInvoice(): Promise<PrintResult> {
  return toPrintResult(() => api.GET("/api/documents/outgoing-invoice", { parseAs: "text" }));
}

/** Первичная печать ф.23а: POST сохраняет номер, дату и снимок версии (SC-007). */
export function printOutgoingInvoice(): Promise<PrintResult> {
  return toPrintResult(() => api.POST("/api/documents/outgoing-invoice", { parseAs: "text" }));
}

/** Открытие/повторная печать сохранённой ф.23а из истории (SC-007, BR-016). */
export function reprintOutgoingInvoice(invoiceId: number): Promise<PrintResult> {
  return toPrintResult(() =>
    api.GET("/api/documents/outgoing-invoice/{invoice_id}", {
      params: { path: { invoice_id: invoiceId } },
      parseAs: "text",
    }),
  );
}

/** Первичная печать ф.16 на группу РПО (BR-004, SC-010). */
export function printF16(containerId: number): Promise<PrintResult> {
  return toPrintResult(() =>
    api.POST("/api/documents/containers/{container_id}/f16", {
      params: { path: { container_id: containerId } },
      parseAs: "text",
    }),
  );
}

/** Повторная печать ф.16 — водяной знак «копия · повторная печать» (BR-016). */
export function reprintF16(containerId: number): Promise<PrintResult> {
  return toPrintResult(() =>
    api.GET("/api/documents/containers/{container_id}/f16", {
      params: { path: { container_id: containerId } },
      parseAs: "text",
    }),
  );
}

export async function dispatchShipments() {
  try {
    const { data, error } = await api.POST("/api/documents/dispatch", {});
    return error === undefined && data
      ? { ok: true as const, data }
      : { ok: false as const, error: extractDetail(error) };
  } catch (error) {
    return { ok: false as const, error: extractDetail(error) };
  }
}
