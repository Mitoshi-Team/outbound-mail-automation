import { useEffect, useState } from "react";
import { getShipment, listContainers } from "./api";
import type { Container, Shipment } from "./types";

export default function App() {
  const [barcode, setBarcode] = useState("");
  const [shipment, setShipment] = useState<Shipment | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [containers, setContainers] = useState<Container[]>([]);

  const refreshContainers = () => {
    listContainers()
      .then((r) => setContainers(r.containers))
      .catch((e: Error) => setError(e.message));
  };

  useEffect(refreshContainers, []);

  const lookup = async () => {
    setError(null);
    setShipment(null);
    if (!barcode.trim()) return;
    try {
      setShipment(await getShipment(barcode.trim()));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <main>
      <h1>Исходящая почта — рабочее место оператора</h1>
      <p>
        <em>Все данные в системе вымышленные (сгенерированы для хакатона).</em>
      </p>

      <section>
        <h2>Сканер / ввод ШИ</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void lookup();
          }}
        >
          <input
            value={barcode}
            onChange={(e) => setBarcode(e.target.value)}
            placeholder="Штриховой идентификатор отправления"
            autoFocus
          />
          <button type="submit">Проверить</button>
        </form>
      </section>

      {error && <p role="alert" className="error">Ошибка: {error}</p>}

      {shipment && (
        <section>
          <h2>Отправление {shipment.barcode}</h2>
          <dl>
            <dt>Тип</dt>
            <dd>{shipment.mail_kind}</dd>
            <dt>Вес, г</dt>
            <dd>{shipment.weight_g}</dd>
            <dt>Категория</dt>
            <dd>{shipment.category ?? "—"}</dd>
            <dt>Статус</dt>
            <dd>{shipment.status}</dd>
          </dl>
        </section>
      )}

      <section>
        <h2>Ёмкости исходящей почты</h2>
        {containers.length === 0 && <p>Ёмкостей пока нет.</p>}
        <ul>
          {containers.map((c: Container) => (
            <li key={c.id}>
              №{c.id} — {c.container_kind} ({c.category}), вес {c.weight_g} г
              {c.max_weight_g != null ? ` / ${c.max_weight_g} г` : ""} — {c.status}
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
