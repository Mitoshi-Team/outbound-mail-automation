import { useEffect, useState } from "react";

import { api } from "./shared/api/client";
import { useAppStore } from "./store/useAppStore";
import { AppShell } from "./shell/AppShell";

// Тело ошибки FastAPI: { detail: string } — текст показываем оператору как есть (BR-008)
function extractDetail(error: unknown): string {
  if (typeof error === "string") return error;
  if (error && typeof error === "object" && "detail" in error) {
    return String((error as { detail: unknown }).detail);
  }
  return String(error);
}

export default function App() {
  const [barcode, setBarcode] = useState("");
  const setShipment = useAppStore((s) => s.setShipment);
  const setShipmentError = useAppStore((s) => s.setShipmentError);
  const setContainers = useAppStore((s) => s.setContainers);

  const refreshContainers = async () => {
    const { data, error } = await api.GET("/api/containers");
    if (error === undefined && data) {
      setContainers(data.containers);
      return;
    }
    setShipmentError(extractDetail(error ?? "Не удалось получить ёмкости"));
  };

  useEffect(() => {
    void refreshContainers();
    // Загрузка ёмкостей при монтировании рабочего места — один раз
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const lookup = async () => {
    setShipmentError(null);
    setShipment(null);
    const value = barcode.trim();
    if (!value) return;

    const { data, error } = await api.GET("/api/shipments/{barcode}", {
      params: { path: { barcode: value } },
    });
    if (error === undefined && data) {
      setShipment(data);
      return;
    }
    setShipmentError(extractDetail(error ?? "Отправление не найдено"));
  };

  return (
    <AppShell barcode={barcode} onBarcodeChange={setBarcode} onLookup={() => void lookup()} />
  );
}
