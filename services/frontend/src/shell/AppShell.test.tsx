import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { SHIPMENT_STATUS, type Container, type Shipment } from "../shared/types";
import { AppShellView, recommendedModule } from "./AppShell";

// DoD issue #12: маршрут оператора (скан → карточка → ёмкость → документы),
// переключение модулей без потери состояния, баннер при недоступном бэкенде.

const shipment: Shipment = {
  barcode: "IN261116000001",
  mail_kind: "Письмо",
  weight_g: 19,
  short_name: null,
  category: null,
  delivery_method: null,
  data_source: "Тестовая БД (демо)",
  sendable: true,
  sendability_reason: null,
  available_from: null,
  origin_flag: null,
  oversize: false,
  status: SHIPMENT_STATUS.FOUND,
};

function containerFixture(partial: Partial<Container> & Pick<Container, "id">): Container {
  return {
    category: "заказная",
    container_kind: "ящик",
    barcode: "8200000000000001",
    direction: null,
    label_printed: false,
    content_kind: "С рег. отправлениями",
    tara_model: null,
    tara_number: null,
    seal_number: null,
    tara_weight_g: 0,
    weight_g: 0,
    max_weight_g: 10_000,
    status: "open",
    items: [],
    ...partial,
  };
}

const noop = () => undefined;

function renderShell(overrides: {
  activeModule?: "registration" | "containers" | "documents";
  backendState?: "unknown" | "ok" | "down";
  backendReason?: string | null;
  recommended?: "registration" | "containers" | "documents";
}): string {
  return renderToStaticMarkup(
    <AppShellView
      activeModule={overrides.activeModule ?? "registration"}
      backendState={overrides.backendState ?? "ok"}
      backendReason={overrides.backendReason ?? null}
      recommended={overrides.recommended ?? "registration"}
      onSelect={noop}
      onRetryConnection={noop}
    />,
  );
}

describe("recommendedModule — подсказка шага по состоянию конвейера (SC-001)", () => {
  it("нет проверенного отправления — шаг 1 (регистрация)", () => {
    expect(recommendedModule(null, [])).toBe("registration");
  });

  it("найдено — шаг 2 (ёмкости и вложение)", () => {
    expect(recommendedModule(shipment, [])).toBe("containers");
  });

  it("вложено в открытую ёмкость — шаг 2 (закрыть и напечатать)", () => {
    const containers = [
      containerFixture({ id: 1, items: [{ barcode: shipment.barcode, weight_g: 19 }] }),
    ];
    expect(recommendedModule(shipment, containers)).toBe("containers");
  });

  it("документы ёмкости готовы — шаг 3 (документы и вывоз)", () => {
    const containers = [
      containerFixture({
        id: 2,
        status: "closed",
        label_printed: true,
        items: [{ barcode: shipment.barcode, weight_g: 19 }],
      }),
    ];
    expect(recommendedModule(shipment, containers)).toBe("documents");
  });
});

describe("AppShellView — шаги маршрута и баннер недоступности (issue #12)", () => {
  it("по умолчанию активен шаг 1; остальные модули скрыты, но смонтированы", () => {
    const html = renderShell({});

    expect(html).toContain("Шаг 1. Регистрация и проверка");
    expect(html).toContain("Шаг 2. Ёмкости и вложение");
    expect(html).toContain("Шаг 3. Документы и вывоз");
    expect(html).toContain('aria-current="step"');
    // Переключение без потери состояния: неактивные модули в разметке (hidden)
    expect(html).toContain('hidden=""');
    expect(html).toContain("Маршрут оператора");
  });

  it("активный шаг 2 — панель ёмкостей видна, регистрация скрыта", () => {
    const html = renderShell({ activeModule: "containers" });

    expect(html).toContain('aria-current="step">Шаг 2');
    expect(html).toContain("Ёмкости исходящей почты");
    // Регистрация остаётся в разметке под hidden (переключение без потери состояния)
    expect(html).toContain('<div hidden=""><section class="registration"');
  });

  it("подсказка «текущий шаг» стоит на рекомендуемом шаге, если он не активен", () => {
    const html = renderShell({ recommended: "containers" });

    expect(html).toContain("текущий шаг");
  });

  it("подсказка шага пропадает, когда рекомендуемый шаг активен", () => {
    const html = renderShell({ activeModule: "containers", recommended: "containers" });

    expect(html).not.toContain("текущий шаг");
  });

  it("бэкенд недоступен — баннер с причиной и кнопкой повтора, интерфейс не падает", () => {
    const html = renderShell({
      backendState: "down",
      backendReason: "Сервис недоступен — проверьте соединение",
    });

    expect(html).toContain("Сервис недоступен — проверьте соединение");
    expect(html).toContain("Повторить проверку");
    expect(html).toContain('role="alert"');
  });

  it("SC-001, BR-014: экран использует нейтральные подписи и явно помечает вымышленные данные", () => {
    const html = renderShell({});

    expect(html).toContain("Все данные в системе вымышленные (сгенерированы для хакатона).");
    expect(html).toContain("shell-disclaimer");
    expect(html).toContain("Этикетка отправления");
    expect(html).not.toMatch(/демо/iu);
  });
});
