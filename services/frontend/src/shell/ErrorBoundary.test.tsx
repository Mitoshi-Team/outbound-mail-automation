import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ErrorFallback } from "./ErrorBoundary";

// DoD issue #12: «интерфейс не падает» — сбой рендера не оставляет белый экран.

describe("ErrorFallback — запасной экран границы ошибок (issue #12)", () => {
  it("баннер с причиной и кнопкой «Продолжить работу», role=alert", () => {
    const html = renderToStaticMarkup(
      <ErrorFallback message="Cannot read properties of undefined" onRetry={() => undefined} />,
    );

    expect(html).toContain("Ошибка интерфейса");
    expect(html).toContain("Cannot read properties of undefined");
    expect(html).toContain("Продолжить работу");
    expect(html).toContain('role="alert"');
  });

  it("без сообщения причины — только общий текст, без «: »", () => {
    const html = renderToStaticMarkup(<ErrorFallback message="" onRetry={() => undefined} />);

    expect(html).toContain("Ошибка интерфейса");
    expect(html).not.toContain(": ");
  });
});
