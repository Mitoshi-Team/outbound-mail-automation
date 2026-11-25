import { useEffect } from "react";

import { loadContainers } from "./containers/containerActions";
import { AppShell } from "./shell/AppShell";

export default function App() {
  useEffect(() => {
    // Загрузка ёмкостей при монтировании рабочего места — один раз;
    // ошибка попадает в store.containerWarning и показывается панелью ёмкостей
    void loadContainers();
  }, []);

  return <AppShell />;
}
