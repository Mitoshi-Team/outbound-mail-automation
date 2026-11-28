import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

// API-клиент замокан: сеть в unit-тестах не используется (RT-009)
vi.mock("../shared/api/client", () => ({
  api: {
    GET: vi.fn().mockResolvedValue({ data: { containers: [], total: 0 } }),
    POST: vi.fn().mockResolvedValue({}),
    PUT: vi.fn().mockResolvedValue({}),
  },
}));

import type { Container } from "../shared/types";
import { ContainerDetailsModal, incompleteRequisitesMessage } from "./ContainerDetailsModal";
import { missingRequisites } from "./requisites";

// Сценарии спеки openspec/specs/containers: «Сохранение реквизитов»,
// «Неполные реквизиты» (change #10, DoD issue #10)

function containerFixture(partial: Partial<Container> & Pick<Container, "id">): Container {
  return {
    category: "заказная",
    container_kind: "ящик",
    barcode: "8200000000000001",
    direction: "Москва 101000", destination_index: "101000", delivery_method: "Наземный",
    label_printed: false,
    content_kind: "С рег. отправлениями",
    tara_model: "П-II-01",
    tara_number: null,
    seal_number: null,
    tara_weight_g: 500,
    weight_g: 4_500,
    max_weight_g: 10_000,
    status: "open",
    items: [],
    ...partial,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("missingRequisites (спека containers, «Неполные реквизиты»)", () => {
  it("Scenario: Направление отсутствует в плане — без выбранного направления закрытие блокируется с подсказкой", () => {
    expect(incompleteRequisitesMessage(containerFixture({ id: 1, direction: null }))).toContain("техподдержку");
  });

  it("полные реквизиты — закрытие не блокируется", () => {
    expect(missingRequisites(containerFixture({ id: 1 }))).toEqual([]);
    expect(incompleteRequisitesMessage(containerFixture({ id: 1 }))).toBeNull();
  });

  it("нет вида вложения и модели тары — перечень недостающих полей", () => {
    const missing = missingRequisites(
      containerFixture({ id: 2, content_kind: null, tara_model: null }),
    );
    expect(missing).toEqual(["вид вложения", "модель тары"]);
    expect(incompleteRequisitesMessage(containerFixture({ id: 2, content_kind: null, tara_model: null })))
      .toContain("вид вложения, модель тары");
  });
});

describe("ContainerDetailsModal — форма реквизитов (change #10)", () => {
  it("Scenario: Ручной ввод направления запрещён — индекс, способ и направление доступны только как списки", () => {
    const html = renderToStaticMarkup(<ContainerDetailsModal container={containerFixture({ id: 7 })}
      warning={null} onClose={() => undefined} />);
    for (const title of ["Индекс назначения", "Способ пересылки", "Направление"]) {
      expect(html).toContain(title + "<select");
    }
  });

  it("показывает текущие реквизиты ёмкости", () => {
    const html = renderToStaticMarkup(
      <ContainerDetailsModal container={containerFixture({ id: 3 })} warning={null} onClose={() => undefined} />,
    );

    expect(html).toContain("Реквизиты ёмкости");
    expect(html).toContain("С рег. отправлениями");
    expect(html).toContain("П-II-01");
    expect(html).toContain("500"); // масса тары
  });

  it("открытие из-за неполных реквизитов — предупреждение с перечнем полей", () => {
    const html = renderToStaticMarkup(
      <ContainerDetailsModal
        container={containerFixture({ id: 4, content_kind: null, tara_model: null })}
        warning={incompleteRequisitesMessage(
          containerFixture({ id: 4, content_kind: null, tara_model: null }),
        )}
        onClose={() => undefined}
      />,
    );

    expect(html).toContain("Закрытие заблокировано");
    expect(html).toContain("вид вложения, модель тары");
  });

  it("пустая категория отображается как автоматическая; доступен полный справочник BR-024", () => {
    const html = renderToStaticMarkup(
      <ContainerDetailsModal
        container={containerFixture({ id: 6, category: null })}
        warning={null}
        onClose={() => undefined}
      />,
    );

    expect(html).toContain("— авто по BR-024 —");
    expect(html).toContain("страховая");
    expect(html).toContain("с порожней тарой");
    expect(html).toContain("со счетами и ДМ");
  });

  it("регрессия ревью PR #19: закрытая ёмкость — режим просмотра, сохранения нет (RS-012)", () => {
    const html = renderToStaticMarkup(
      <ContainerDetailsModal
        container={containerFixture({ id: 5, status: "closed" })}
        warning={null}
        readOnly
        onClose={() => undefined}
      />,
    );

    expect(html).toContain("просмотр — ёмкость закрыта");
    expect(html).not.toContain("Сохранить реквизиты");
    expect(html).toContain("disabled");
    // Полем с предупреждением о недостающих реквизитах закрытая ёмкость не тревожится
    expect(html).not.toContain("Закрытие заблокировано");
  });
});
