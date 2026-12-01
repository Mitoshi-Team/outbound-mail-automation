// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// API-клиент замокан: сеть в unit-тестах не используется (RT-009)
vi.mock("../shared/api/client", () => ({
  api: {
    GET: vi.fn().mockImplementation(async (path: string) => ({
      data: path.startsWith("/api/dispatch-plan") ? [] : { containers: [], total: 0 },
    })),
    POST: vi.fn().mockResolvedValue({}),
    PUT: vi.fn().mockResolvedValue({}),
  },
}));

import { api } from "../shared/api/client";
import { useAppStore } from "../store/useAppStore";
import type { Container } from "../shared/types";
import { ContainerDetailsModal } from "./ContainerDetailsModal";

// Сценарии спеки-дельты 23-container-param-change: «Смена параметров
// с подтверждением» и «Отмена смены параметров» (issue #23, ревью PR #30).

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const putMock = vi.mocked(api.PUT);

function containerFixture(): Container {
  return {
    id: 7,
    category: "заказная",
    container_kind: "ящик",
    barcode: "8200000000000001",
    direction: null,
    label_printed: true,
    content_kind: "С рег. отправлениями",
    tara_model: "П-II-01",
    tara_number: null,
    seal_number: null,
    tara_weight_g: 500,
    weight_g: 1_500,
    max_weight_g: 10_000,
    status: "open",
    items: [{ barcode: "IN261116000001", weight_g: 1_000 }],
  };
}

function setSelectValue(select: HTMLSelectElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")?.set;
  setter?.call(select, value);
  select.dispatchEvent(new Event("change", { bubbles: true }));
}

function findSelect(host: HTMLElement, label: string): HTMLSelectElement {
  const select = [...host.querySelectorAll("label")]
    .find((element) => element.firstChild?.textContent === label)
    ?.querySelector("select");
  if (!select) throw new Error(`Список «${label}» не найден`);
  return select;
}

function findButton(host: HTMLElement, label: string): HTMLButtonElement {
  const button = [...host.querySelectorAll("button")].find(
    (candidate) => candidate.textContent === label,
  );
  if (!button) throw new Error(`Кнопка «${label}» не найдена`);
  return button;
}

async function settle(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("ContainerDetailsModal — подтверждение смены параметров (issue #23)", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(async () => {
    useAppStore.getState().reset();
    vi.clearAllMocks();
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => {
      root.render(
        <ContainerDetailsModal
          container={containerFixture()}
          warning={null}
          onClose={() => undefined}
        />,
      );
    });
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
  });

  it("первый submit показывает предупреждение без запроса; «Отменить» не меняет ёмкость", async () => {
    const form = host.querySelector("form");
    const contentKind = findSelect(host, "Вид вложения");
    if (!form) throw new Error("Форма реквизитов не найдена");

    await act(async () => setSelectValue(contentKind, "С ТМЦ"));
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });

    expect(putMock).not.toHaveBeenCalled();
    expect(host.textContent).toContain("исключит все вложения");

    await act(async () => findButton(host, "Отменить").click());
    await settle();

    expect(putMock).not.toHaveBeenCalled();
    expect(host.textContent).not.toContain("исключит все вложения");
  });

  it("Enter при предупреждении не подтверждает очистку — только явная «Сменить»", async () => {
    const form = host.querySelector("form");
    const contentKind = findSelect(host, "Вид вложения");
    if (!form) throw new Error("Форма реквизитов не найдена");

    await act(async () => setSelectValue(contentKind, "С ТМЦ"));
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(host.textContent).toContain("исключит все вложения");

    // Повторный submit — имитация Enter в поле формы
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    await settle();
    expect(putMock).not.toHaveBeenCalled();

    await act(async () => findButton(host, "Сменить").click());
    await settle();

    expect(putMock).toHaveBeenCalledTimes(1);
    expect(putMock.mock.calls[0][1]).toMatchObject({
      params: { path: { container_id: 7 } },
      body: { confirm_clear_items: true, content_kind: "С ТМЦ" },
    });
  });
});
