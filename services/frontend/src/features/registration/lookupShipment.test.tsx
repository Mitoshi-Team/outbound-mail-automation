import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "../../shared/api/client";
import { HTTP_STATUS_NOT_FOUND } from "../../shared/constants";
import type { Shipment } from "../../shared/types";
import { ShipmentCard, WarningBanner } from "../../ui";
import { useAppStore } from "../../store/useAppStore";
import { lookupShipment, validateShipmentBarcode } from "./lookupShipment";

vi.mock("../../shared/api/client", () => ({
  api: {
    GET: vi.fn(),
  },
}));

const sampleShipment: Shipment = {
  barcode: "99000011000017",
  mail_kind: "Письмо",
  weight_g: 19,
  short_name: "П/Ц",
  category: "С объявленной ценностью",
  delivery_method: "Наземный",
  data_source: "Тестовая БД (демо)",
  sendable: true,
  sendability_reason: null,
  available_from: null,
  origin_flag: "Возврат",
  oversize: false,
  status: "найдено",
};

beforeEach(() => {
  useAppStore.getState().reset();
  vi.mocked(api.GET).mockReset();
});

describe("Экран регистрации отправления (SC-001)", () => {
  it("SC-004: внутренний ШИ из 14 цифр запрашивается без потери ведущего нуля", async () => {
    const domesticShipment = { ...sampleShipment, barcode: "01234567890123" };
    vi.mocked(api.GET).mockResolvedValueOnce({
      data: domesticShipment,
      error: undefined,
      response: new Response(null, { status: 200 }),
    } as never);

    const result = await lookupShipment("  01234567890123  ");

    expect(api.GET).toHaveBeenCalledWith("/api/shipments/{barcode}", {
      params: { path: { barcode: "01234567890123" } },
    });
    expect(result).toEqual({ ok: true, shipment: domesticShipment });
    expect(useAppStore.getState().shipment).toEqual(domesticShipment);
    expect(useAppStore.getState().shipmentError).toBeNull();
  });

  it("SC-004: международный S10 из 13 символов ищется в верхнем регистре", async () => {
    const internationalShipment: Shipment = {
      ...sampleShipment,
      barcode: "RR123456785RU",
      data_source: "Тестовая БД (демо)",
      sendable: true,
      sendability_reason: null,
      available_from: null,
      origin_flag: "Досылка почты",
    };
    vi.mocked(api.GET).mockResolvedValueOnce({
      data: internationalShipment,
      error: undefined,
      response: new Response(null, { status: 200 }),
    } as never);

    const result = await lookupShipment("rr123456785ru");

    expect(api.GET).toHaveBeenCalledWith("/api/shipments/{barcode}", {
      params: { path: { barcode: "RR123456785RU" } },
    });
    expect(result).toEqual({ ok: true, shipment: internationalShipment });
    expect(useAppStore.getState().shipment?.origin_flag).toBe("Досылка почты");
  });

  it("SC-001: 404 — несуществующий ШИ сохраняет ошибку «не найдено» и не роняет приложение", async () => {
    vi.mocked(api.GET).mockResolvedValueOnce({
      data: undefined,
      error: { detail: "Отправление не найдено по ШИ" },
      response: new Response(null, { status: HTTP_STATUS_NOT_FOUND }),
    } as never);

    const result = await lookupShipment("99000011099991");

    expect(result).toEqual({ ok: false, error: "Отправление не найдено по ШИ" });
    expect(useAppStore.getState().shipment).toBeNull();
    expect(useAppStore.getState().shipmentError).toBe("Отправление не найдено по ШИ");
    expect(useAppStore.getState().shipmentErrorKind).toBe("not_found");
    expect(useAppStore.getState().shipmentLoading).toBe(false);
  });

  it("SC-001: сетевая ошибка при запросе перехватывается и отображается оператору", async () => {
    vi.mocked(api.GET).mockRejectedValueOnce(new Error("Network error"));

    const result = await lookupShipment("99000011000017");

    expect(result).toEqual({ ok: false, error: "Network error" });
    expect(useAppStore.getState().shipment).toBeNull();
    expect(useAppStore.getState().shipmentError).toBe("Network error");
    expect(useAppStore.getState().shipmentErrorKind).toBe("error");
    expect(useAppStore.getState().shipmentLoading).toBe(false);
  });

  it("SC-001: невалидная маска — пустая строка блокирует запрос до API", async () => {
    const result = await lookupShipment("   ");

    expect(api.GET).not.toHaveBeenCalled();
    expect(result.ok).toBe(false);
    expect(useAppStore.getState().shipment).toBeNull();
    expect(useAppStore.getState().shipmentError).toContain("Введите штриховой идентификатор");
    expect(useAppStore.getState().shipmentErrorKind).toBe("validation");
  });

  it.each(["12345", "AB123456789", "12345678901", "1234567890123", "IN261116000001", "RR123456785R7", "РР123456785RU"])(
    "SC-004: неверная маска %s блокирует запрос до API",
    async (barcode) => {
      const result = await lookupShipment(barcode);

      expect(api.GET).not.toHaveBeenCalled();
      expect(result.ok).toBe(false);
      expect(useAppStore.getState().shipmentError).toContain("14 цифр");
      expect(useAppStore.getState().shipmentError).toContain("S10");
    },
  );

  it("SC-001: невалидная маска — ШИ ёмкости (16 цифр) отклоняется до запроса", async () => {
    const result = await lookupShipment("1234567890123456");

    expect(api.GET).not.toHaveBeenCalled();
    expect(result.ok).toBe(false);
    expect(useAppStore.getState().shipmentError).toContain("16 цифр");
  });

  it("SC-001: невалидная маска — недопустимые символы при длине 14 отклоняются до запроса", () => {
    const validation = validateShipmentBarcode("АБ261116000001");

    expect(validation.valid).toBe(false);
  });

  it("SC-001: ShipmentCard отображает данные отправления, источник и StatusChip «найдено»", () => {
    const html = renderToStaticMarkup(<ShipmentCard shipment={sampleShipment} />);

    expect(html).toContain("99000011000017");
    expect(html).toContain("Письмо");
    expect(html).toContain("Возврат");
    expect(html).toContain("найдено");
    expect(html).toContain("Тестовая БД (демо)");
    expect(html).toContain("Подлежит отправке");
    expect(html).toContain("ui-status-chip");
  });

  it("Scenario: Принятое с неистёкшим сроком хранения — показывает причину и календарную дату", () => {
    const html = renderToStaticMarkup(<ShipmentCard shipment={{
      ...sampleShipment, sendable: false, sendability_reason: "Срок хранения ещё не истёк.",
      available_from: "2026-12-30", origin_flag: "Приём",
    }} />);
    expect(html).toContain("Не подлежит отправке");
    expect(html).toContain("Срок хранения ещё не истёк.");
    expect(html).toContain("30.12.2026");
  });

  it("SC-001: WarningBanner отображает сообщение «Отправление не найдено» с role=alert", () => {
    const html = renderToStaticMarkup(
      <WarningBanner tone="error">Отправление не найдено по ШИ</WarningBanner>,
    );

    expect(html).toContain("Отправление не найдено по ШИ");
    expect(html).toContain('role="alert"');
  });
});
