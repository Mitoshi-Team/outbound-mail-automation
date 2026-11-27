import { useEffect } from "react";

import { loadContainers } from "./containers/containerActions";
import { AppShell } from "./shell/AppShell";
import { ErrorBoundary } from "./shell/ErrorBoundary";
import { checkBackendHealth } from "./shell/healthActions";

export default function App() {
  useEffect(() => {
    // Стык фронт↔бэк (issue #12): сначала проверяем доступность /health,
    // данные грузим только если бэкенд жив — иначе общий баннер с повтором
    void (async () => {
      if (await checkBackendHealth()) await loadContainers();
    })();
  }, []);

  return (
    <ErrorBoundary>
      <AppShell />
    </ErrorBoundary>
  );
}
