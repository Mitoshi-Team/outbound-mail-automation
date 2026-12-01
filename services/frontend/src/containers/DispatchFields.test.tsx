// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DispatchFields, EMPTY_CHOICE } from "./DispatchFields";

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("../shared/api/client", () => ({ api: { GET: get } }));

let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const route = { method: "Авиа", direction: "Пулково 196140" };

function Harness() {
  const [value, setValue] = useState(EMPTY_CHOICE);
  return <><DispatchFields value={value} onChange={setValue} /><output>{value.direction}</output></>;
}

async function select(label: string, value: string) {
  const control = Array.from(host.querySelectorAll("label"))
    .find(element => element.firstChild?.textContent === label)?.querySelector("select");
  if (!control) throw new Error(`Список «${label}» отсутствует`);
  await act(async () => {
    control.value = value;
    control.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  get.mockReset();
  get.mockImplementation(async (path, options) => {
    if (path.endsWith("/indices")) return { data: ["198261", "690001"] };
    if (!options) return { data: [route] };
    return { data: options.params.query.index === "198261" ? [route] : [] };
  });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => root.render(<Harness />));
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

describe("Выбор направления из плана", () => {
  it("Scenario: Направление подобрано по индексу — загружает варианты и сохраняет выбор", async () => {
    await select("Индекс назначения", "198261");
    await select("Способ пересылки", "Авиа");
    expect(get).toHaveBeenCalledWith("/api/dispatch-plan", { params: { query: { index: "198261", method: "Авиа" } } });
    await select("Направление", route.direction);
    expect(host.querySelector("output")?.textContent).toBe(route.direction);

    await select("Индекс назначения", "690001");
    expect(host.querySelector("output")?.textContent).toBe("");
    expect(host.querySelector("select:disabled")).not.toBeNull();
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("техподдержку");
  });

  it("Scenario: Сервис плана временно недоступен — повторяет поиск", async () => {
    await select("Индекс назначения", "198261");
    get.mockRejectedValueOnce(new Error("Сеть недоступна"));
    await select("Способ пересылки", "Авиа");
    expect(host.querySelector('[role="alert"]')?.textContent).toContain("Не удалось загрузить план");
    const retry = host.querySelector<HTMLButtonElement>("button");
    if (!retry) throw new Error("Кнопка повтора отсутствует");
    await act(async () => retry.click());
    expect(host.querySelector('[role="alert"]')).toBeNull();
    await select("Направление", route.direction);
    expect(host.querySelector("output")?.textContent).toBe(route.direction);
  });
});
