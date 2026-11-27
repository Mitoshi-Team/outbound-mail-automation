import { useState } from "react";
import { SHIPMENT_SEARCH_FOCUS_KEY } from "../../shared/constants";
import { t } from "../../shared/i18n";
import { shipmentPipelineStatus } from "../../shared/pipelineStatus";
import { useAppStore } from "../../store/useAppStore";
import { Button, SearchBar, ShipmentCard, StatusChip, WarningBanner } from "../../ui";
import { DemoLabel } from "./DemoLabel";
import { lookupShipment } from "./lookupShipment";
import { ManualShipmentForm } from "./ManualShipmentForm";
import "./registration.css";

export function Registration() {
  const [barcode, setBarcode] = useState("");
  const [manualOpen, setManualOpen] = useState(false);
  const { shipment, containers, shipmentError, shipmentErrorKind, shipmentLoading, setShipment } =
    useAppStore();
  const notFound = shipmentErrorKind === "not_found";
  // Единый статус конвейера (issue #12): найдено → вложено → документы готовы
  const pipelineStatus = shipment ? shipmentPipelineStatus(shipment, containers) : null;

  function edit(value: string) {
    setBarcode(value);
    setManualOpen(false);
    setShipment(null);
  }

  function scan(code: string) {
    if (useAppStore.getState().shipmentLoading) return;
    setBarcode(code);
    setManualOpen(false);
    void lookupShipment(code);
  }

  return (
    <section className="registration" aria-labelledby="registration-title">
      <div className="scan-console">
        <h2 id="registration-title">Регистрация отправления</h2>
        <p className="scan-instruction">Отсканируйте этикетку или введите ШИ вручную.</p>
        <SearchBar value={barcode} onChange={edit} onSubmit={() => scan(barcode)}
          placeholder="Штриховой идентификатор" isLoading={shipmentLoading}
          disabled={shipmentLoading} invalid={shipmentErrorKind === "validation"}
          focusShortcut={manualOpen ? SHIPMENT_SEARCH_FOCUS_KEY : undefined}
          onClear={() => edit("")} />
      </div>
      <DemoLabel busy={shipmentLoading} onScan={scan} />
      <span role="status" className="sr-only">
        {shipment && pipelineStatus
          ? `Отправление ${shipment.barcode}: ${pipelineStatus}`
          : shipmentLoading
            ? "Идёт поиск"
            : ""}
      </span>
      {shipmentError && <div id="scan-error">
        <WarningBanner tone={shipmentErrorKind === "validation" ? "warning" : "error"}>
          {shipmentErrorKind === "error" ? "Сервис поиска недоступен. Повторите проверку." : shipmentError}
          {notFound && <>
            <StatusChip status={t("registration.notFound")} />
            <div>{t("registration.retryScan")}</div>
          </>}
        </WarningBanner>
        {notFound && (
          <Button
            className="manual-shipment-toggle"
            type="button"
            variant="secondary"
            aria-expanded={manualOpen}
            onClick={() => setManualOpen((open) => !open)}
          >
            {t(manualOpen ? "registration.manual.close" : "registration.manual.open")}
          </Button>
        )}
      </div>}
      {notFound && manualOpen && <ManualShipmentForm barcode={barcode.trim().toUpperCase()} />}
      {shipment && pipelineStatus && <ShipmentCard shipment={shipment} status={pipelineStatus} />}
    </section>
  );
}
