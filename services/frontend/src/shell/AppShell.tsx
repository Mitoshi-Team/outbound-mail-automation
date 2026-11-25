import { PageHeader, SearchBar, ShipmentCard, ContainerCard, WarningBanner } from "../ui";
import { useAppStore } from "../store/useAppStore";

type Props = {
  barcode: string;
  onBarcodeChange: (value: string) => void;
  onLookup: () => void;
};

/**
 * Каркас рабочего места оператора (единый экран):
 * сканер — глобальный вход; центр — карточка отправления;
 * правая колонка — ёмкости; нижняя панель — статусы вывоза.
 */
export function AppShell({ barcode, onBarcodeChange, onLookup }: Props) {
  const shipment = useAppStore((s) => s.shipment);
  const shipmentError = useAppStore((s) => s.shipmentError);
  const containers = useAppStore((s) => s.containers);

  return (
    <main style={{ maxWidth: 900, margin: "16px auto", padding: "0 12px" }}>
      <PageHeader
        title="Исходящая почта — рабочее место оператора"
        notice="Все данные в системе вымышленные (сгенерированы для хакатона)."
      />

      <section style={{ margin: "12px 0" }}>
        <SearchBar
          value={barcode}
          onChange={onBarcodeChange}
          onSubmit={onLookup}
          placeholder="Штриховой идентификатор отправления (скан или ручной ввод)"
        />
      </section>

      <div className="ui-layout">
        <div>
          {shipmentError && (
            <WarningBanner tone="error">
              {shipmentError} — отправление не попадает ни в одну ёмкость; можно повторить скан
              или перейти к ручному вводу.
            </WarningBanner>
          )}
          {shipment ? (
            <ShipmentCard shipment={shipment} />
          ) : (
            !shipmentError && <p>Отсканируйте ШИ отправления, чтобы начать обработку.</p>
          )}
        </div>

        <aside>
          <h2>Ёмкости исходящей почты</h2>
          {containers.length === 0 && <p>Ёмкостей пока нет.</p>}
          {containers.map((c) => (
            <ContainerCard key={c.id} container={c} />
          ))}
        </aside>
      </div>

      <footer style={{ marginTop: 16, color: "var(--color-muted)" }}>
        Статусы: найдено → проверено → вложено в ёмкость → ёмкость закрыта → документы
        сформированы → напечатаны → готовы к вывозу.
      </footer>
    </main>
  );
}
