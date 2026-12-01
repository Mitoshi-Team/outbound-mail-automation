import type { Shipment } from "../shared/types";
import { t } from "../shared/i18n";
import { sendabilityWarning } from "../shared/sendability";
import { StatusChip } from "./StatusChip";

type Props = {
  shipment: Shipment;
  /**
   * Статус конвейера для чипа (issue #12): регистрация передаёт вычисленный
   * из store единый статус; по умолчанию — исходный статус бэкенда.
   */
  status?: string;
};

export function ShipmentCard({ shipment, status }: Props) {
  return (
    <section className="postal-ticket" aria-label="Карточка отправления">
      <header>
        <div><small>ШИ отправления</small><h3>{shipment.barcode}</h3></div>
        <StatusChip status={status ?? shipment.status} />
      </header>
      <dl className="ticket-facts">
        <div><dt>Вид отправления</dt><dd>{shipment.mail_kind}</dd></div>
        <div><dt>Масса</dt><dd>{shipment.weight_g.toLocaleString("ru-RU")} г</dd></div>
        <div><dt>Поток</dt><dd>{shipment.origin_flag ?? "—"}</dd></div>
      </dl>
      <dl className="ticket-details">
        <dt>{t("shipments.source")}</dt><dd>{shipment.data_source}</dd>
        <dt>Категория</dt><dd>{shipment.category ?? "—"}</dd>
        <dt>Пересылка</dt><dd>{shipment.delivery_method ?? "—"}</dd>
        <dt>Наименование</dt><dd>{shipment.short_name ?? "—"}</dd>
      </dl>
      <p role="status">
        <strong>{t(shipment.sendable ? "shipments.sendable" : "shipments.notSendable")}</strong>
        {!shipment.sendable && <><br />{sendabilityWarning(shipment)}</>}
      </p>
      {shipment.oversize && shipment.sendable && (
        <p role="note"><strong>{t("shipments.oversizeBadge")}</strong></p>
      )}
    </section>
  );
}
