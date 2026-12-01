import { beforeEach, describe, expect, it, vi } from "vitest";

// API-клиент замокан: тесты проверяют, ЧТО ушло бы в POST, без сети (RT-009)
vi.mock("../shared/api/client", () => ({
  api: {
    GET: vi.fn().mockResolvedValue({ data: { containers: [], total: 0 } }),
    POST: vi.fn().mockResolvedValue({}),
    PUT: vi.fn().mockResolvedValue({}),
    DELETE: vi.fn().mockResolvedValue({}),
  },
}));

import { api } from "../shared/api/client";
import { useAppStore } from "../store/useAppStore";
import {
  addItemToContainer,
  createContainer,
  removeShipmentFromContainer,
  saveContainerDetails,
  sendToRpoGroup,
} from "./containerActions";

// Регрессия по замечанию ревью PR #13 (RT-004): опечатка «10 000» не должна
// молча создавать ёмкость без лимита; мусорный ввод — ошибка до запроса.
// Спека: openspec/specs/containers, «Реквизиты ёмкости» (вес/лимит).

const getMock = vi.mocked(api.GET);
const postMock = vi.mocked(api.POST);
const putMock = vi.mocked(api.PUT);
const deleteMock = vi.mocked(api.DELETE);

beforeEach(() => {
  useAppStore.getState().reset();
  vi.clearAllMocks();
});

describe("createContainer — автоматическая категория и лимит массы (BR-024, RS-011)", () => {
  it("корректный ввод «10 000» уходит в POST без категории, с видом вложения", async () => {
    const ok = await createContainer({
      content_kind: "С рег. отправлениями",
      container_kind: "ящик",
      max_weight_raw: "10 000",
    });

    expect(ok).toBe(true);
    expect(postMock).toHaveBeenCalledWith("/api/containers", {
      body: {
        content_kind: "С рег. отправлениями",
        container_kind: "ящик",
        tara_weight_g: 0,
        max_weight_g: 10_000,
      },
    });
  });

  it("пустой лимит не отправляется; ручная категория в теле отсутствует (BR-003/024)", async () => {
    const ok = await createContainer({
      content_kind: "С рег. отправлениями",
      container_kind: "мешок",
      max_weight_raw: "   ",
    });

    expect(ok).toBe(true);
    // mock.calls типизируется как never из-за перегруженной сигнатуры openapi-fetch — приводим явно
    const calls = postMock.mock.calls as unknown as [string, { body: Record<string, unknown> }][];
    expect(calls[0][1].body).not.toHaveProperty("max_weight_g");
    expect(calls[0][1].body).not.toHaveProperty("category");
    expect(calls[0][1].body.content_kind).toBe("С рег. отправлениями");
  });

  it.each(["abc", "10кг", "1.5", "-100"])(
    "мусорный ввод «%s» — предупреждение оператору, запрос не отправляется",
    async (raw) => {
      const ok = await createContainer({
        content_kind: "С рег. отправлениями",
        container_kind: "ящик",
        max_weight_raw: raw,
      });

      expect(ok).toBe(false);
      expect(postMock).not.toHaveBeenCalled();
      expect(useAppStore.getState().containerWarning?.message).toContain("Лимит массы");
    },
  );
});

describe("addItemToContainer — причина отказа матрицы (BR-005/006)", () => {
  it("409 detail показывается оператору и привязывается к ёмкости", async () => {
    postMock.mockResolvedValueOnce({
      data: undefined,
      error: { detail: "В ёмкость EMS вкладываются только отправления EMS" },
    } as never);
    const current = {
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
      status: "найдено",
    };

    const ok = await addItemToContainer(7, current);

    expect(ok).toBe(false);
    expect(useAppStore.getState().containerWarning).toEqual({
      message: "В ёмкость EMS вкладываются только отправления EMS",
      containerId: 7,
      itemWeightG: 19,
    });
  });
});

describe("saveContainerDetails — реквизиты ёмкости (change #10, RS-011)", () => {
  const details = {
    content_kind: "С рег. отправлениями",
    category: "заказная",
    container_kind: "ящик",
    tara_model: "П-II-01",
    tara_number: "00417731",
    seal_number: "543210",
  };

  it("полные реквизиты с массой тары уходят в PUT details", async () => {
    const failure = await saveContainerDetails(3, { ...details, tara_weight_raw: "500" });

    expect(failure).toBeNull();
    expect(putMock).toHaveBeenCalledWith("/api/containers/{container_id}/details", {
      params: { path: { container_id: 3 } },
      body: { ...details, tara_weight_g: 500, confirm_clear_items: false },
    });
  });

  it("подтверждение очистки вложений уходит в PUT (issue #23)", async () => {
    await saveContainerDetails(3, {
      ...details,
      tara_weight_raw: "500",
      confirm_clear_items: true,
    });

    expect(putMock).toHaveBeenCalledWith("/api/containers/{container_id}/details", {
      params: { path: { container_id: 3 } },
      body: { ...details, tara_weight_g: 500, confirm_clear_items: true },
    });
  });

  it("пустая масса тары — поле не отправляется (не менять)", async () => {
    await saveContainerDetails(3, { ...details, tara_weight_raw: " " });

    const calls = putMock.mock.calls as unknown as [string, { body: Record<string, unknown> }][];
    expect(calls[0][1].body).not.toHaveProperty("tara_weight_g");
  });

  it.each(["abc", "1.5", "-100"])(
    "мусорная масса тары «%s» — ошибка до запроса (RS-011)",
    async (raw) => {
      const failure = await saveContainerDetails(3, { ...details, tara_weight_raw: raw });

      expect(failure).toContain("Масса тары");
      expect(putMock).not.toHaveBeenCalled();
    },
  );

  it("отказ бэкенда возвращается текстом для баннера в модалке", async () => {
    putMock.mockResolvedValueOnce({
      data: undefined,
      error: { detail: "Ёмкость закрыта — состав менять нельзя" },
    } as never);

    const failure = await saveContainerDetails(3, { ...details, tara_weight_raw: "500" });
    expect(failure).toBe("Ёмкость закрыта — состав менять нельзя");
  });
});

const rpoRoute = { destination_index: "101000", delivery_method: "Наземный", direction: "Москва 101000" };

describe("sendToRpoGroup — негабарит в виртуальную группу (BR-004, SC-010)", () => {
  const shipment = {
    barcode: "IN261116000001",
    mail_kind: "Посылка",
    weight_g: 503_000,
    short_name: null,
    category: null,
    delivery_method: null,
    data_source: "Тестовая БД (демо)",
    sendable: true,
    sendability_reason: null,
    available_from: null,
    origin_flag: null,
    oversize: true,
    status: "найдено",
  };

  function mockOpenGroup() {
    postMock.mockResolvedValueOnce({ data: { id: 5 }, error: undefined } as never);
    useAppStore.getState().setShipment(shipment);
  }

  it("Scenario: Группы РПО разделяются по направлению — успешно вкладывает отправление", async () => {
    mockOpenGroup();
    postMock.mockResolvedValueOnce({ data: {}, error: undefined } as never);

    expect(await sendToRpoGroup(rpoRoute)).toBe(true);
    expect(useAppStore.getState().containerWarning).toBeNull();

    const posts = postMock.mock.calls as unknown as [string, unknown][];
    expect(posts[0]).toEqual([
      "/api/containers/rpo-group",
      { body: { ...rpoRoute, confirm_clear_items: false } },
    ]);
    expect(posts[1][0]).toBe("/api/containers/{container_id}/items");
  });

  it("Scenario: Группы РПО разделяются по направлению — возвращает отказ вложения", async () => {
    mockOpenGroup();
    postMock.mockResolvedValueOnce({ error: { detail: "Отправление имеет другое направление" } } as never);

    expect(await sendToRpoGroup(rpoRoute)).toBe(false);
    expect(useAppStore.getState().containerWarning?.message).toBe("Отправление имеет другое направление");
    expect(useAppStore.getState().attachSuccess).toBeNull();
    expect(getMock).not.toHaveBeenCalled();
  });

  it.each(["ответ API с ошибкой", "обрыв соединения"])(
    "Scenario: Список ёмкостей недоступен после вложения в группу — %s",
    async (failure) => {
      mockOpenGroup();
      postMock.mockResolvedValueOnce({ data: {}, error: undefined } as never);
      if (failure === "ответ API с ошибкой") {
        getMock.mockResolvedValueOnce({ error: { detail: "Сервис недоступен" } } as never);
      } else {
        getMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
      }

      expect(await sendToRpoGroup(rpoRoute)).toBe(true);
      expect(useAppStore.getState().containerWarning?.message).toContain("Не удалось получить ёмкости");
      expect(useAppStore.getState().attachSuccess).toEqual({ barcode: shipment.barcode, containerId: 5 });
    },
  );

  it("без проверенного отправления — ничего не отправляется", async () => {
    await sendToRpoGroup(rpoRoute);
    expect(postMock).not.toHaveBeenCalled();
  });

  it("регрессия ревью PR #19 (RS-014): скан нового ШИ, пока создаётся группа, не подменяет вложение", async () => {
    // Ответ группы задержан — в этот промежуток оператор сканирует следующее отправление
    let releaseGroup!: (value: unknown) => void;
    postMock.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          releaseGroup = resolve;
        }) as never,
    );
    postMock.mockResolvedValueOnce({ data: {}, error: undefined } as never);

    const original = {
      barcode: "IN261116000001",
      mail_kind: "Посылка",
      weight_g: 503_000,
      short_name: null,
      category: null,
      delivery_method: null,
      data_source: "Тестовая БД (демо)",
      sendable: true,
      sendability_reason: null,
      available_from: null,
      origin_flag: null,
      oversize: true,
      status: "найдено",
    };
    useAppStore.getState().setShipment(original);

    const pending = sendToRpoGroup(rpoRoute);
    useAppStore.getState().setShipment({
      ...original,
      barcode: "IN261116000002",
      weight_g: 19,
      oversize: false,
    });
    releaseGroup({ data: { id: 5, container_kind: "группа РПО", items: [] }, error: undefined });
    await pending;

    // В группу вложено ИСХОДНОЕ отправление, а не отсканированное следом
    const posts = postMock.mock.calls as unknown as [string, { body: Record<string, unknown> }][];
    expect(posts[1][1].body).toEqual({
      shipment_barcode: "IN261116000001",
      weight_g: 503_000,
    });
  });
});

describe("removeShipmentFromContainer — «Вернуть из ёмкости» (issue #12)", () => {
  it("DELETE уходит с ШИ отправления, фидбек вложения сбрасывается", async () => {
    deleteMock.mockResolvedValueOnce({ data: { status: "убрано" }, error: undefined } as never);
    useAppStore.getState().setAttachSuccess({ barcode: "IN261116000001", containerId: 3 });

    const ok = await removeShipmentFromContainer(3, "IN261116000001");

    expect(ok).toBe(true);
    expect(deleteMock).toHaveBeenCalledWith(
      "/api/containers/{container_id}/items/{shipment_barcode}",
      { params: { path: { container_id: 3, shipment_barcode: "IN261116000001" } } },
    );
    expect(useAppStore.getState().attachSuccess).toBeNull();
    expect(useAppStore.getState().containerWarning).toBeNull();
  });

  it("ошибка бэкенда — предупреждение с причиной (RT-008)", async () => {
    deleteMock.mockResolvedValueOnce({
      data: undefined,
      error: { detail: "Отправление IN261116000001 не найдено в ёмкости №3" },
    } as never);

    const ok = await removeShipmentFromContainer(3, "IN261116000001");

    expect(ok).toBe(false);
    expect(useAppStore.getState().containerWarning?.message).toContain("не найдено в ёмкости №3");
  });
});
