import { loadContainers } from "../containers/containerActions";
import { t } from "../shared/i18n";
import { useAppStore } from "../store/useAppStore";

// Ошибки на стыках модулей (issue #12, задача 3): недоступен бэкенд →
// WarningBanner с повтором запроса, не белый экран. Проверка — GET /health:
// backend отвечает даже при незавершённой миграции (schema=not_ready).

interface HealthBody {
  status?: string;
  schema?: "unknown" | "ready" | "not_ready";
}

/**
 * Проверить доступность бэкенда и записать результат в store.
 * Возвращает true, если запросы к API имеют смысл (можно загружать данные).
 */
export async function checkBackendHealth(): Promise<boolean> {
  const { setBackendState } = useAppStore.getState();
  try {
    const res = await fetch("/api/health", { headers: { Accept: "application/json" } });
    if (!res.ok) {
      setBackendState("down", `${t("shell.health.down")} (HTTP ${res.status})`);
      return false;
    }
    const body = (await res.json()) as HealthBody;
    if (body.schema === "not_ready") {
      // Бэкенд жив, но схема БД не готова — данные всё равно не получить
      setBackendState("down", t("shell.health.db"));
      return false;
    }
    setBackendState("ok");
    return true;
  } catch {
    // Сеть недоступна / бэкенд остановлен (DoD issue #12)
    setBackendState("down", t("shell.health.down"));
    return false;
  }
}

/**
 * Повтор проверки по кнопке в баннере: при успехе — перезагрузить данные
 * модулей (ёмкости), чтобы интерфейс вернулся в рабочее состояние.
 */
export async function retryBackendConnection(): Promise<void> {
  const ok = await checkBackendHealth();
  if (ok) await loadContainers();
}
