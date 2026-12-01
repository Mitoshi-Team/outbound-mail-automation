import { Component, type ReactNode } from "react";

import { t } from "../shared/i18n";
import { Button, WarningBanner } from "../ui";

// DoD issue #12: «интерфейс не падает» — ошибка рендера модуля не оставляет
// белый экран, а показывает баннер с причиной и кнопкой повтора.

type Props = { children: ReactNode };

interface State {
  error: Error | null;
}

/** Чистая вьюха запасного экрана — отдельно для node-рендера (RT-009). */
export function ErrorFallback({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <WarningBanner tone="error">
      <div>
        {t("shell.errorBoundary")}
        {message ? `: ${message}` : ""}
      </div>
      <div>
        <Button type="button" onClick={onRetry}>
          {t("shell.errorBoundary.retry")}
        </Button>
      </div>
    </WarningBanner>
  );
}

/** Граница ошибок вокруг рабочего места: ловит сбой рендера, не кладёт страницу. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <ErrorFallback
          message={this.state.error.message}
          onRetry={() => this.setState({ error: null })}
        />
      );
    }
    return this.props.children;
  }
}
