type Props = {
  status: string;
};

/** Цвет чипа — по ключевым словам статуса (найдено/проверено/вложено/закрыто/готов). */
function toneFor(status: string): string {
  const s = status.toLowerCase();
  if (s.includes("готов") || s.includes("напечат")) return "ui-status-chip--ok";
  if (s.includes("влож") || s.includes("progress")) return "ui-status-chip--progress";
  if (s.includes("закрыт") || s.includes("не ") || s.includes("ошиб")) return "ui-status-chip--warn";
  return "";
}

export function StatusChip({ status }: Props) {
  return <span className={`ui-status-chip ${toneFor(status)}`}>{status}</span>;
}
