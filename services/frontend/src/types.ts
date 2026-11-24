// Контракты из openspec/specs (типы синхронизируются с OpenAPI схемой бэкенда)

export type ShipmentStatus = "найдено" | "проверено" | "вложено в ёмкость" | "ёмкость закрыта" | "документы сформированы" | "напечатаны" | "готовы к вывозу";

export interface Shipment {
  barcode: string;
  mail_kind: string;
  weight_g: number;
  short_name: string | null;
  category: string | null;
  delivery_method: string | null;
  origin_flag: string | null;
  status: string;
}

export interface ContainerItem {
  barcode: string;
  weight_g: number;
}

export interface Container {
  id: number;
  category: string;
  container_kind: string;
  tara_model: string | null;
  tara_number: string | null;
  seal_number: string | null;
  weight_g: number;
  max_weight_g: number | null;
  status: string;
  items: ContainerItem[];
}
