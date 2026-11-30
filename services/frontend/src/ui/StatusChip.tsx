import { SHIPMENT_STATUS } from "../shared/types";

type Props = {
  status: string;
};

/**
 * Тон чипа: сначала единый словарь статусов конвейера (issue #12), затем
 * словарные статусы прочих сущностей (открыта/закрыта, не найдено) — точным
 * совпадением, не угадыванием по подстроке.
 */
const TONE_BY_STATUS: Record<string, string> = {
  [SHIPMENT_STATUS.FOUND]: "",
  [SHIPMENT_STATUS.ATTACHED]: "ui-status-chip--progress",
  [SHIPMENT_STATUS.DOCS_READY]: "ui-status-chip--ok",
  [SHIPMENT_STATUS.DISPATCHED]: "ui-status-chip--ok",
  "открыта": "",
  "закрыта": "ui-status-chip--progress",
  "не найдено": "ui-status-chip--warn",
};

function toneFor(status: string): string {
  const exact = TONE_BY_STATUS[status.trim().toLowerCase()];
  if (exact !== undefined) return exact;
  // Резерв для несловарных статусов бэкенда: тон по ключевым словам
  const s = status.toLowerCase();
  if (s.includes("готов") || s.includes("напечат")) return "ui-status-chip--ok";
  if (s.includes("влож") || s.includes("progress")) return "ui-status-chip--progress";
  if (s.includes("закрыт") || s.includes("не ") || s.includes("ошиб")) return "ui-status-chip--warn";
  return "";
}

export function StatusChip({ status }: Props) {
  return <span className={`ui-status-chip ${toneFor(status)}`}>{status}</span>;
}
