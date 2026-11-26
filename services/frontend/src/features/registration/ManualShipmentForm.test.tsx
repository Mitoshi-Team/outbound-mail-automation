import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ManualShipmentForm, parseManualShipment } from "./ManualShipmentForm";

function formFields(mailKind: string, weightG: string) {
  const fields = new FormData();
  fields.set("mailKind", mailKind);
  fields.set("weightG", weightG);
  return fields;
}

describe("Ручной ввод данных отправления (SC-003)", () => {
  it("предзаполняет ШИ из поиска и позволяет ввести данные карточки", () => {
    const html = renderToStaticMarkup(<ManualShipmentForm barcode="IN999999999999" />);

    expect(html).toContain('value="IN999999999999"');
    expect(html).toContain("readonly");
    for (const field of ["mailKind", "weightG", "category", "deliveryMethod", "origin", "shortName"]) {
      expect(html).toContain(`name="${field}"`);
    }
    expect(html).toContain("Сохранить черновик");
  });

  it("сохраняет данные черновика и нормализует вес с пробелами", () => {
    const fields = formFields(" Посылка ", "10\u00a0000");
    fields.set("category", " Заказная ");
    fields.set("deliveryMethod", "Наземный");
    fields.set("origin", "Возврат");
    fields.set("shortName", " П/Ц ");

    expect(parseManualShipment(fields)).toEqual({
      ok: true,
      draft: {
        mailKind: "Посылка",
        weightG: 10000,
        category: "Заказная",
        deliveryMethod: "Наземный",
        origin: "Возврат",
        shortName: "П/Ц",
      },
    });
  });

  it("различает пустые обязательные поля и неверные значения", () => {
    expect(parseManualShipment(formFields("   ", "   "))).toEqual({
      ok: false,
      errors: { mailKind: "required", weightG: "required" },
    });
  });

  it.each(["0", "-12", "1.2", "1e3", "1 2", "12 34", "масса", "9007199254740992"])(
    "не принимает вес «%s»",
    (weight) => {
      expect(parseManualShipment(formFields("Письмо", weight))).toEqual({
        ok: false,
        errors: { weightG: "invalid" },
      });
    },
  );
});
