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
  const [containerError, setContainerError] = useState<string | null>(null);
  const setContainers = useAppStore((s) => s.setContainers);

  const refreshContainers = async () => {
    const { data, error } = await api.GET("/api/containers");
    if (error === undefined && data) {
      setContainers(data.containers);
      return;
    }
    setContainerError(extractDetail(error ?? "Не удалось получить ёмкости"));
  };

  useEffect(() => {
    void refreshContainers().catch(() => setContainerError("Не удалось загрузить ёмкости"));
    // Загрузка ёмкостей при монтировании рабочего места — один раз
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return <AppShell containerError={containerError} />;
}
