import type { ReactNode } from "react";

import { CONTAINER_STATUS } from "../shared/constants";
import { t } from "../shared/i18n";
import type { Container, ContainerItem } from "../shared/types";
import { DataTable } from "./DataTable";
import { StatusChip } from "./StatusChip";

type Props = {
  container: Container;
  /** Действия по ёмкости (вложить/закрыть) — слот от модуля способности 2. */
  actions?: ReactNode;
};

const itemColumns = [
  { key: "barcode", header: t("containers.itemsTable.barcode") },
  { key: "weight_g", header: t("containers.itemsTable.weight") },
];

/** Карточка ёмкости: наполнение относительно лимита, состав (DataTable), статус. */
export function ContainerCard({ container, actions }: Props) {
  const pct =
    container.max_weight_g && container.max_weight_g > 0
      ? Math.min(100, Math.round((container.weight_g / container.max_weight_g) * 100))
      : 0;

  return (
    <div className="ui-container-card">
      <strong>
        №{container.id} — {container.container_kind}
      </strong>{" "}
      ({container.category ?? t("containers.category.pending")}){" "}
      <StatusChip
        status={
          container.status === CONTAINER_STATUS.DISPATCHED
            ? t("documents.dispatched")
            : container.status
        }
      />
      <div className="ui-container-card__progress" title={`${container.weight_g} г`}>
        <div className="ui-container-card__progress-bar" style={{ width: `${pct}%` }} />
      </div>
      <div>
        вес {container.weight_g} г
        {container.max_weight_g != null ? ` / лимит ${container.max_weight_g} г` : ""}
      </div>
      {container.items.length > 0 && (
        <DataTable<ContainerItem & Record<string, unknown>>
          columns={itemColumns}
          rows={container.items as (ContainerItem & Record<string, unknown>)[]}
        />
      )}
      {actions && <div style={{ marginTop: 8, display: "flex", gap: 8 }}>{actions}</div>}
    </div>
  );
}
