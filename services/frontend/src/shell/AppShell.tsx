import { ContainersPanel } from "../containers/ContainersPanel";
import { DocumentsPanel } from "../documents/DocumentsPanel";
import { t } from "../shared/i18n";
import { shipmentPipelineStatus } from "../shared/pipelineStatus";
import { SHIPMENT_STATUS, type Container, type Shipment } from "../shared/types";
import type { BackendState, AppModule } from "../store/useAppStore";
import { useAppStore } from "../store/useAppStore";
import { Button, PageHeader, WarningBanner } from "../ui";
import { Registration } from "../features/registration/Registration";
import { retryBackendConnection } from "./healthActions";
import "./shell.css";

/** Шаги маршрута оператора SC-001 (issue #12): скан → карточка → ёмкость → документы. */
const MODULE_STEPS: { id: AppModule; labelKey: "shell.step.registration" | "shell.step.containers" | "shell.step.documents" }[] = [
  { id: "registration", labelKey: "shell.step.registration" },
  { id: "containers", labelKey: "shell.step.containers" },
  { id: "documents", labelKey: "shell.step.documents" },
];

/**
 * Рекомендуемый шаг по состоянию конвейера (SC-001): не проверено → регистрация;
 * найдено/вложено → работа с ёмкостью; документы ёмкости готовы → документы.
 * Переключение — выбор оператора, подсказка не перехватывает управление.
 */
export function recommendedModule(
  shipment: Shipment | null,
  containers: Container[],
): AppModule {
  if (!shipment) return "registration";
  return shipmentPipelineStatus(shipment, containers) === SHIPMENT_STATUS.DOCS_READY
    ? "documents"
    : "containers";
}

type AppShellViewProps = {
  activeModule: AppModule;
  backendState: BackendState;
  backendReason: string | null;
  recommended: AppModule;
  onSelect: (module: AppModule) => void;
  onRetryConnection: () => void;
};

/**
 * Чистая вьюха каркаса из пропсов (node-рендер, RT-009 — как DocumentsView):
 * шаги-вкладки над тремя модулями способностей; неактивные модули остаются
 * смонтированными (hidden) — переключение без потери состояния формы и store.
 * Баннер недоступности бэкенда — общий для всех модулей (ошибка на стыках).
 */
export function AppShellView({
  activeModule,
  backendState,
  backendReason,
  recommended,
  onSelect,
  onRetryConnection,
}: AppShellViewProps) {
  return (
    <div className="shell-page">
      <main style={{ maxWidth: 900, margin: "24px auto", padding: "0 16px", width: "100%" }}>
      <PageHeader title="Обработка исходящей почты - Панель оператора" />

      {backendState === "down" && (
        <WarningBanner tone="error">
          <div>{backendReason ?? t("shell.health.down")}</div>
          <div>
            <Button type="button" onClick={onRetryConnection}>
              {t("shell.health.retry")}
            </Button>
          </div>
        </WarningBanner>
      )}

      <nav aria-label={t("shell.stepsNav")} className="shell-steps">
        {MODULE_STEPS.map((step) => (
          <button
            key={step.id}
            type="button"
            className={`shell-step${activeModule === step.id ? " shell-step--active" : ""}`}
            aria-current={activeModule === step.id ? "step" : undefined}
            onClick={() => onSelect(step.id)}
          >
            {t(step.labelKey)}
            {recommended === step.id && activeModule !== step.id && (
              <span className="ui-status-chip ui-status-chip--progress">
                {t("shell.step.recommended")}
              </span>
            )}
          </button>
        ))}
      </nav>

      {/* Модули остаются смонтированными: скрытие через hidden сохраняет
          локальное состояние форм и модалок при переключении шагов (issue #12) */}
      <div hidden={activeModule !== "registration"}>
        <Registration />
      </div>
      <div hidden={activeModule !== "containers"}>
        <ContainersPanel />
      </div>
      <div hidden={activeModule !== "documents"}>
        <DocumentsPanel />
      </div>

      <footer style={{ marginTop: 16, color: "var(--color-muted)" }}>
        Статусы конвейера: {SHIPMENT_STATUS.FOUND} → {SHIPMENT_STATUS.ATTACHED} →{" "}
        {SHIPMENT_STATUS.DOCS_READY}.
      </footer>
      </main>

      {/* Узкий футер, притянутый к низу экрана: фон выделен (issue #12) */}
      <footer className="shell-footer">
        <p className="shell-disclaimer">
          Все данные в системе вымышленные (сгенерированы для хакатона).
        </p>
      </footer>
    </div>
  );
}

/**
 * Store-обёртка каркаса: активный шаг и состояние бэкенда — из store
 * (единственный источник правды, openspec/project.md), подсказка шага
 * вычисляется из состояния конвейера.
 */
export function AppShell() {
  const activeModule = useAppStore((s) => s.activeModule);
  const backendState = useAppStore((s) => s.backendState);
  const backendReason = useAppStore((s) => s.backendReason);
  const shipment = useAppStore((s) => s.shipment);
  const containers = useAppStore((s) => s.containers);

  return (
    <AppShellView
      activeModule={activeModule}
      backendState={backendState}
      backendReason={backendReason}
      recommended={recommendedModule(shipment, containers)}
      onSelect={(module) => useAppStore.getState().setActiveModule(module)}
      onRetryConnection={() => void retryBackendConnection()}
    />
  );
}
