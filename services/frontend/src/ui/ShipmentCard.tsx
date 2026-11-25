import type { Shipment } from "../shared/types";
import { StatusChip } from "./StatusChip";

type Props = {
  shipment: Shipment;
};

/** Карточка отправления: автозаполненные данные + статус проверки. */
export function ShipmentCard({ shipment }: Props) {
  return (
    <section className="ui-card">
      <h2 className="ui-card__title">Отправление {shipment.barcode}</h2>
      <dl className="ui-fields">
        <dt>Тип</dt>
        <dd>{shipment.mail_kind}</dd>
        <dt>Вес, г</dt>
        <dd>{shipment.weight_g}</dd>
        <dt>Наименование</dt>
        <dd>{shipment.short_name ?? "—"}</dd>
        <dt>Категория</dt>
        <dd>{shipment.category ?? "—"}</dd>
        <dt>Способ пересылки</dt>
        <dd>{shipment.delivery_method ?? "—"}</dd>
        <dt>Признак происхождения</dt>
        <dd>{shipment.origin_flag ?? "—"}</dd>
        <dt>Статус</dt>
        <dd>
          <StatusChip status={shipment.status} />
        </dd>
      </dl>
    </section>
  );
}
