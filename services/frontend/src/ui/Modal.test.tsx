import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { Modal } from "./Modal";

// Issue #12: в модалке — крестик закрытия справа сверху, aria-label из i18n.

describe("Modal — крестик закрытия (issue #12)", () => {
  it("открытая модалка: крестик с aria-label «Закрыть» справа, роль dialog", () => {
    const html = renderToStaticMarkup(
      <Modal open title="Реквизиты ёмкости" onClose={() => undefined}>
        <p>содержимое</p>
      </Modal>,
    );

    expect(html).toContain('role="dialog"');
    expect(html).toContain('aria-modal="true"');
    expect(html).toContain('aria-label="Закрыть"');
    expect(html).toContain("ui-modal__close");
    expect(html).toContain("ui-modal__header");
    expect(html).toContain("ui-modal__body");
    expect(html).toContain("Реквизиты ёмкости");
    expect(html).toContain("содержимое");
  });

  it("закрытая модалка не рендерится вовсе", () => {
    const html = renderToStaticMarkup(
      <Modal open={false} title="x" onClose={() => undefined}>
        <p>скрыто</p>
      </Modal>,
    );

    expect(html).toBe("");
  });
});
