// Тело ошибки FastAPI: { detail: string } — текст показываем оператору как есть (BR-008).
// Вынесено из App.tsx, чтобы переиспользовать во всех модулях способностей (RS-002).
export function extractDetail(error: unknown): string {
  if (typeof error === "string") return error;
  if (error && typeof error === "object" && "detail" in error) {
    return String((error as { detail: unknown }).detail);
  }
  return String(error);
}
