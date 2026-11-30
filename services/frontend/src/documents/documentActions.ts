import { api } from "../shared/api/client";
import { extractDetail } from "../shared/api/extractDetail";

// Действия способности «Документы и вывоз» (спека: openspec/specs/documents).
// Печатные формы — HTML от бэкенда (BR-011): превью в Modal, печать средствами
// браузера даёт PDF. Результат возвращается компоненте: состояние печати —
// локальный UI-статус панели, в store — только ёмкости (граница способностей).

export type PrintResult = { ok: true; html: string } | { ok: false; error: string };

/** Результат подтверждения вывоза (change #31): дата рейса и признак повтора. */
export type DispatchResult =
  | { ok: true; dispatchedAt: string | null; containersCount: number; alreadyDispatched: boolean }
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

/** Накладная ф.23а на всю исходящую почту — только количества (BR-010). */
export function loadOutgoingInvoice(): Promise<PrintResult> {
  return toPrintResult(() => api.GET("/api/documents/outgoing-invoice", { parseAs: "text" }));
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

/** Повторная печать ф.16 — водяной знак «не для печати» (BR-016). */
export function reprintF16(containerId: number): Promise<PrintResult> {
  return toPrintResult(() =>
    api.GET("/api/documents/containers/{container_id}/f16", {
      params: { path: { container_id: containerId } },
      parseAs: "text",
    }),
  );
}

/**
 * Передать почту водителю (change #31, BR-012): подтверждение вывоза.
 * Успех определяется ответом на POST (RS-020); обновление списка — отдельным
 * действием в панели, его ошибка не отменяет уже принятый вывоз.
 */
export async function dispatchShipments(): Promise<DispatchResult> {
  try {
    const { data, error } = await api.POST("/api/documents/dispatch", {});
    if (error === undefined && data) {
      return {
        ok: true,
        dispatchedAt: data.dispatched_at ?? null,
        containersCount: data.containers_count,
        alreadyDispatched: data.already_dispatched,
      };
    }
    return { ok: false, error: extractDetail(error) };
  } catch (err) {
    return { ok: false, error: extractDetail(err) };
  }
}
