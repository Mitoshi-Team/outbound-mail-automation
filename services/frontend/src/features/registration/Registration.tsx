import { useState } from "react";
import { useAppStore } from "../../store/useAppStore";
import { SearchBar, ShipmentCard, WarningBanner } from "../../ui";
import { DemoLabel } from "./DemoLabel";
import { lookupShipment } from "./lookupShipment";
import "./registration.css";

export function Registration() {
  const [barcode, setBarcode] = useState("");
  const { shipment, shipmentError, shipmentErrorKind, shipmentLoading, setShipment } = useAppStore();

  function edit(value: string) {
    setBarcode(value);
    setShipment(null);
  }

  function scan(code: string) {
    if (useAppStore.getState().shipmentLoading) return;
    setBarcode(code);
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
          onClear={() => edit("")} />
      </div>
      <DemoLabel busy={shipmentLoading} onScan={scan} />
      <span role="status" className="sr-only">
        {shipment ? `Отправление ${shipment.barcode}: ${shipment.status}` : shipmentLoading ? "Идёт поиск" : ""}
      </span>
      {shipmentError && <div id="scan-error">
        <WarningBanner tone={shipmentErrorKind === "validation" ? "warning" : "error"}>
          {shipmentErrorKind === "error" ? "Сервис поиска недоступен. Повторите проверку." : shipmentError}
          {shipmentErrorKind === "not_found" && <div>Проверьте номер на этикетке и повторите скан.</div>}
        </WarningBanner>
      </div>}
      {shipment && <ShipmentCard shipment={shipment} />}
    </section>
  );
}
