import type { Shipment } from "./types";

// Ошибки API возвращают detail с причиной (BR-003, BR-008) — показываем оператору как есть
async function request<T>(url: string): Promise<T> {
  const res = await fetch(url);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error((body as { detail?: string }).detail ?? `HTTP ${res.status}`);
  }
  return body as T;
}

export const getShipment = (barcode: string) =>
  request<Shipment>(`/api/shipments/${encodeURIComponent(barcode)}`);

export const listContainers = () =>
  request<{ total: number; containers: import("./types").Container[] }>("/api/containers");
