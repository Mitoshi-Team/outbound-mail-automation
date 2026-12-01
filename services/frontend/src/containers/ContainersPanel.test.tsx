import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { Container, Shipment } from "../shared/types";
import { AttachSuccessView, ContainersPanel, ContainerActionsView } from "./ContainersPanel";

// Замечание ревью PR #19 (RS-012 в UI): действия панели следуют фактическому
// состоянию ёмкости — закрытая не предлагает повторное закрытие, у группы РПО
// доступны выбор направления и закрытие. Чистая вьюха рендерится из пропсов (node-рендер, RT-009).

const noop = () => undefined;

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
  status: "найдено",
};

function containerFixture(partial: Partial<Container> & Pick<Container, "id">): Container {
  return {
    category: "заказная",
    container_kind: "ящик",
    barcode: "8200000000000001",
    direction: null,
    label_printed: false,
    content_kind: "С рег. отправлениями",
    tara_model: "П-II-01",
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

function renderActions(container: Container, current: Shipment | null = shipment, attached = false): string {
  return renderToStaticMarkup(
    <ContainerActionsView
      container={container}
      shipment={current}
      attached={attached}
      onAdd={noop}
      onClose={noop}
      onDetails={noop}
      onRemove={noop}
    />,
  );
}

describe("ContainerActionsView — действия по состоянию ёмкости (RS-012)", () => {
  it("открытая ёмкость — вложение, закрытие и реквизиты доступны", () => {
    const html = renderActions(containerFixture({ id: 1 }));

    expect(html).toContain("Вложить отправление");
    expect(html).toContain("Закрыть ёмкость");
    expect(html).toContain("Реквизиты");
  });

  it("регрессия ревью PR #19: закрытая ёмкость — «Закрыть» скрыт, реквизиты остаются (просмотр)", () => {
    const html = renderActions(containerFixture({ id: 2, status: "closed" }));

    expect(html).not.toContain("Закрыть ёмкость");
    expect(html).toContain("Вложить отправление"); // кнопка видна, но заблокирована с пояснением
    expect(html).toContain("Ёмкость закрыта — состав менять нельзя");
    expect(html).toContain("Реквизиты");
  });

  it("issue #31: после вывоза состав заблокирован, «Вернуть из ёмкости» скрыто (BR-028)", () => {
    const html = renderActions(
      containerFixture({
        id: 6,
        status: "dispatched",
        items: [{ barcode: shipment.barcode, weight_g: shipment.weight_g }],
      }),
      shipment,
      true,
    );

    expect(html).toContain("Почта передана водителю");
    expect(html).not.toContain("Вернуть из ёмкости");
    expect(html).not.toContain("Закрыть ёмкость");
    expect(html).toContain("Реквизиты");
  });

  it("Scenario: Группы РПО разделяются по направлению — выбор направления и закрытие: ф.16 печатается в панели документов (BR-004)", () => {
    const html = renderActions(containerFixture({ id: 3, container_kind: "группа РПО" }));

    expect(html).toContain("Направление");
    expect(html).toContain("Закрыть ёмкость");
  });

  it("Scenario SC-009: блокирует вложение при отказе кладовой", () => {
    const html = renderActions(containerFixture({ id: 1 }), {
      ...shipment, sendable: false, sendability_reason: "Кладовая отказала.",
    });
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*title="Кладовая отказала\."[^>]*>Вложить отправление/);
  });

  it("без проверенного отправления вложение заблокировано с подсказкой (SC-001)", () => {
    const html = renderActions(containerFixture({ id: 4 }), null);

    expect(html).toContain("Сначала отсканируйте отправление");
  });

  it("отправление в этой ёмкости — доступна кнопка «Вернуть из ёмкости» (issue #12)", () => {
    const container = containerFixture({
      id: 6,
      items: [{ barcode: shipment.barcode, weight_g: 19 }],
    });
    const html = renderActions(container);

    expect(html).toContain("Вернуть из ёмкости");
  });

  it("в закрытой ёмкости состав менять можно — «Вернуть» доступна, вложение заблокировано", () => {
    const container = containerFixture({
      id: 7,
      status: "closed",
      label_printed: true,
      items: [{ barcode: shipment.barcode, weight_g: 19 }],
    });
    const html = renderActions(container);

    // Спека containers: изменение состава закрытой ёмкости возможно —
    // бэкенд пересчитает вес и сбросит «ярлык напечатан» (перепечатка)
    expect(html).toContain("Вернуть из ёмкости");
    expect(html).toContain("Ёмкость закрыта — состав менять нельзя");
  });

  it("отправление уже в другой ёмкости — вложение блокируется (решение issue #12)", () => {
    const html = renderActions(
      containerFixture({ id: 5 }),
      shipment,
      true, // attached: ШИ уже в какой-то ёмкости
    );

    expect(html).toContain("Отправление уже вложено в другую ёмкость");
  });
});

describe("ContainerActionsView — предварительная матрица BR-005/006", () => {
  it.each(["С ТМЦ", "С порожней тарой", "С печатью"])(
    "для вида «%s» кнопка disabled, причина видима",
    (contentKind) => {
      const html = renderActions(containerFixture({ id: 8, content_kind: contentKind }));

      expect(html).toContain("disabled=\"\"");
      expect(html).toContain("role=\"note\"");
      expect(html).toContain(`В ёмкость «${contentKind}» вложения запрещены (BR-005)`);
    },
  );

  it("редактируемая категория EMS не блокирует вложение: состав проверит сервер", () => {
    const html = renderActions(containerFixture({ id: 9, category: "EMS" }));

    expect(html).not.toContain("disabled=\"\"");
    expect(html).not.toContain("В ёмкость EMS вкладываются только отправления EMS (BR-005)");
  });

  it("второй EMS не блокируется вручную изменённой категорией «сборная»", () => {
    const emsShipment = {
      ...shipment,
      barcode: "ED8503401893RU",
      mail_kind: "Отправление EMS",
    };
    const html = renderActions(
      containerFixture({
        id: 12,
        category: "сборная",
        items: [{ barcode: "ED8503401892RU", weight_g: shipment.weight_g }],
      }),
      emsShipment,
    );

    // Регрессия ревью PR #27: редактируемая категория не описывает фактический
    // состав. Разрешённый EMS должен дойти до сервера, который пересчитает категорию.
    expect(html).not.toContain("disabled=\"\"");
    expect(html).not.toContain("role=\"note\"");
    expect(html).not.toContain("В ёмкость EMS вкладываются только отправления EMS (BR-005)");
  });

  it("в мешок М нельзя вложить отправление другого вида", () => {
    const html = renderActions(containerFixture({ id: 10, container_kind: "мешок М" }));

    expect(html).toContain("disabled=\"\"");
    expect(html).toContain("role=\"note\"");
    expect(html).toContain("только отправление вида «Мешок М»");
  });

  it("в мешок М нельзя вложить второе отправление", () => {
    const meshokShipment = { ...shipment, barcode: "IN261116000002", mail_kind: "Мешок М" };
    const html = renderActions(
      containerFixture({
        id: 11,
        container_kind: "мешок М",
        items: [{ barcode: shipment.barcode, weight_g: shipment.weight_g }],
      }),
      meshokShipment,
    );

    expect(html).toContain("disabled=\"\"");
    expect(html).toContain("role=\"note\"");
    expect(html).toContain("Мешок М уже содержит одно отправление");
  });
});

describe("AttachSuccessView — фидбек «что дальше» после вложения (issue #12)", () => {
  it("баннер с ёмкостью, ШИ и подсказкой следующего шага", () => {
    const html = renderToStaticMarkup(
      <AttachSuccessView info={{ barcode: "IN261116000001", containerId: 2 }} />,
    );

    expect(html).toContain("Отправление вложено в ёмкость №2 (IN261116000001)");
    expect(html).toContain("Дальше: заполните реквизиты и закройте ёмкость");
    expect(html).toContain('role="alert"');
  });

  it("без успешного вложения баннер не рендерится", () => {
    const html = renderToStaticMarkup(<AttachSuccessView info={null} />);

    expect(html).toBe("");
  });
});

describe("ContainersPanel — создание ёмкости в модалке (issue #12)", () => {
  it("по умолчанию на странице только список и кнопка «+», формы нет", () => {
    const html = renderToStaticMarkup(<ContainersPanel />);

    // Кнопка «+» с aria-label есть, сама форма создания скрыта в модалке
    expect(html).toContain('aria-label="Новая ёмкость"');
    expect(html).not.toContain("Лимит массы");
  });
});
