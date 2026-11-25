import type { Container } from "../shared/types";
import { StatusChip } from "./StatusChip";

type Props = {
  container: Container;
};

/** Карточка ёмкости: наполнение относительно лимита, состав, статус. */
export function ContainerCard({ container }: Props) {
  const pct =
    container.max_weight_g && container.max_weight_g > 0
      ? Math.min(100, Math.round((container.weight_g / container.max_weight_g) * 100))
      : 0;

  return (
    <div className="ui-container-card">
      <strong>
        №{container.id} — {container.container_kind}
      </strong>{" "}
      ({container.category}) <StatusChip status={container.status} />
      <div className="ui-container-card__progress" title={`${container.weight_g} г`}>
        <div className="ui-container-card__progress-bar" style={{ width: `${pct}%` }} />
      </div>
      <div>
        вес {container.weight_g} г
        {container.max_weight_g != null ? ` / лимит ${container.max_weight_g} г` : ""}
      </div>
      <div className="ui-container-card__items">
        отправлений: {container.items.length}
        {container.items.length > 0 && (
          <> · {container.items.map((i) => i.barcode).slice(0, 3).join(", ")}
            {container.items.length > 3 ? "…" : ""}</>
        )}
      </div>
    </div>
  );
}
