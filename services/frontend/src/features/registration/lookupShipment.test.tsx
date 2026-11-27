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
  barcode: "IN261116000001",
  mail_kind: "Письмо",
  weight_g: 19,
  short_name: "П/Ц",
  category: "С объявленной ценностью",
  delivery_method: "Наземный",
  origin_flag: "Возврат",
  oversize: false,
  status: "найдено",
};

beforeEach(() => {
  useAppStore.getState().reset();
  vi.clearAllMocks();
});

describe("Экран регистрации отправления (SC-001)", () => {
  it("SC-001: happy path — скан существующего ШИ (14 символов) заполняет store и сбрасывает ошибку", async () => {
    vi.mocked(api.GET).mockResolvedValueOnce({
      data: sampleShipment,
      error: undefined,
      response: new Response(null, { status: 200 }),
    } as never);

    const result = await lookupShipment("  IN261116000001  ");

    expect(api.GET).toHaveBeenCalledWith("/api/shipments/{barcode}", {
      params: { path: { barcode: "IN261116000001" } },
    });
    expect(result).toEqual({ ok: true, shipment: sampleShipment });
    expect(useAppStore.getState().shipment).toEqual(sampleShipment);
    expect(useAppStore.getState().shipmentError).toBeNull();
  });

  it("SC-001: happy path — ШИ длиной 11 символов проходит валидацию и запрашивается в API", async () => {
    const shortBarcodeShipment: Shipment = {
      ...sampleShipment,
      barcode: "AB123456789",
      origin_flag: "Досылка почты",
    };
    vi.mocked(api.GET).mockResolvedValueOnce({
      data: shortBarcodeShipment,
      error: undefined,
      response: new Response(null, { status: 200 }),
    } as never);

    const result = await lookupShipment("AB123456789");

    expect(api.GET).toHaveBeenCalledTimes(1);
    expect(result).toEqual({ ok: true, shipment: shortBarcodeShipment });
    expect(useAppStore.getState().shipment?.origin_flag).toBe("Досылка почты");
  });

  it("SC-001: 404 — несуществующий ШИ сохраняет ошибку «не найдено» и не роняет приложение", async () => {
    vi.mocked(api.GET).mockResolvedValueOnce({
      data: undefined,
      error: { detail: "Отправление не найдено по ШИ" },
      response: new Response(null, { status: HTTP_STATUS_NOT_FOUND }),
    } as never);

    const result = await lookupShipment("IN999999999999");

    expect(result).toEqual({ ok: false, error: "Отправление не найдено по ШИ" });
    expect(useAppStore.getState().shipment).toBeNull();
    expect(useAppStore.getState().shipmentError).toBe("Отправление не найдено по ШИ");
    expect(useAppStore.getState().shipmentErrorKind).toBe("not_found");
    expect(useAppStore.getState().shipmentLoading).toBe(false);
  });

  it("SC-001: сетевая ошибка при запросе перехватывается и отображается оператору", async () => {
    vi.mocked(api.GET).mockRejectedValueOnce(new Error("Network error"));

    const result = await lookupShipment("IN261116000001");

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

  it("SC-001: невалидная маска — неверная длина ШИ блокирует запрос до API", async () => {
    const result = await lookupShipment("12345");

    expect(api.GET).not.toHaveBeenCalled();
    expect(result.ok).toBe(false);
    expect(useAppStore.getState().shipmentError).toContain("11 или 14 символов");
  });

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

    expect(html).toContain("IN261116000001");
    expect(html).toContain("Письмо");
    expect(html).toContain("Возврат");
    expect(html).toContain("найдено");
    expect(html).toContain("ui-status-chip");
  });

  it("SC-001: WarningBanner отображает сообщение «Отправление не найдено» с role=alert", () => {
    const html = renderToStaticMarkup(
      <WarningBanner tone="error">Отправление не найдено по ШИ</WarningBanner>,
    );

    expect(html).toContain("Отправление не найдено по ШИ");
    expect(html).toContain('role="alert"');
  });
});
