import { t } from "./i18n";
import type { Shipment } from "./types";

const dateFormat = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeZone: "UTC" });

export function sendabilityWarning(shipment: Shipment): string {
  const reason = shipment.sendability_reason ?? t("shipments.notSendable");
  if (!shipment.available_from) return reason;

  const availableDate = dateFormat.format(new Date(shipment.available_from));
  return `${reason} ${t("shipments.availableFrom")} ${availableDate}.`;
}
