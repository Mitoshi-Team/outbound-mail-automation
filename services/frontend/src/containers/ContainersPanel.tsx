import { useState } from "react";

import { CONTAINER_STATUS } from "../shared/constants";
import { t } from "../shared/i18n";
import { useAppStore } from "../store/useAppStore";
import { Button, Card, ContainerCard, Input, WarningBanner } from "../ui";
import {
  addShipmentToContainer,
  closeContainer,
  createContainer,
} from "./containerActions";
import { suggestAlternativeContainer } from "./suggestAlternative";

// Справочники категорий и видов тары (BR-003, BR-005); полная матрица совместимости — change #10.
const CATEGORY_OPTIONS = ["заказная", "страховая", "EMS", "сборная", "простая"];
const KIND_OPTIONS = ["мешок", "мешок М", "ящик", "коробка", "газетная пачка", "контейнер", "паллета"];

/**
 * Правая колонка рабочего места (способность 2, change 9-containers-screen):
 * список ёмкостей с наполнением и составом, создание ёмкости, вложение
 * отправления, баннер с причиной отказа и подсказкой другой ёмкости (SC-005).
 */
export function ContainersPanel() {
  const containers = useAppStore((s) => s.containers);
  const shipment = useAppStore((s) => s.shipment);
  const warning = useAppStore((s) => s.containerWarning);

  const [category, setCategory] = useState(CATEGORY_OPTIONS[0]);
  const [kind, setKind] = useState(KIND_OPTIONS[2]); // ящик — самая ходовая тара (BR-001)
  const [taraModel, setTaraModel] = useState("");
  const [maxWeight, setMaxWeight] = useState("");

  const suggestion =
    warning && warning.containerId >= 0
      ? suggestAlternativeContainer(containers, warning.containerId, warning.itemWeightG)
      : null;

  const submitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = Number(maxWeight);
    const ok = await createContainer({
      category,
      container_kind: kind,
      ...(taraModel.trim() ? { tara_model: taraModel.trim() } : {}),
      ...(maxWeight.trim() && Number.isFinite(parsed) && parsed > 0
        ? { max_weight_g: parsed }
        : {}),
    });
    if (ok) {
      setTaraModel("");
      setMaxWeight("");
    }
  };

  return (
    <aside>
      <h2>{t("containers.panelTitle")}</h2>

      {warning && (
        <WarningBanner tone="warning">
          <div>{warning.message}</div>
          {warning.containerId >= 0 && (
            <div>
              {suggestion
                ? `${t("containers.overflow.suggestion")}: №${suggestion.id} — ${suggestion.container_kind} (${suggestion.weight_g}/${suggestion.max_weight_g ?? "∞"} г)`
                : t("containers.overflow.noSuggestion")}
            </div>
          )}
        </WarningBanner>
      )}

      {containers.length === 0 && <p>{t("containers.empty")}</p>}
      {containers.map((c) => {
        // Проверка на фронте дублирует бэкенд: закрытая ёмкость не принимает (DoD issue #9)
        const disabledReason = !shipment
          ? t("containers.noShipment")
          : c.status !== CONTAINER_STATUS.OPEN
            ? t("containers.closed")
          : null;
        return (
          <ContainerCard
            key={c.id}
            container={c}
            actions={
              <>
                <Button
                  type="button"
                  disabled={disabledReason !== null}
                  title={disabledReason ?? undefined}
                  onClick={() => void addShipmentToContainer(c.id)}
                >
                  {t("containers.addItem")}
                </Button>
                {c.status === CONTAINER_STATUS.OPEN && (
                  <Button type="button" variant="secondary" onClick={() => void closeContainer(c.id)}>
                    {t("containers.close")}
                  </Button>
                )}
              </>
            }
          />
        );
      })}

      <Card title={t("containers.createTitle")}>
        <form onSubmit={(e) => void submitCreate(e)}>
          <label>
            {t("containers.create.category")}
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              {CATEGORY_OPTIONS.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("containers.create.kind")}
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              {KIND_OPTIONS.map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("containers.create.taraModel")}
            <Input value={taraModel} onChange={(e) => setTaraModel(e.target.value)} />
          </label>
          <label>
            {t("containers.create.maxWeight")}
            <Input
              value={maxWeight}
              inputMode="numeric"
              onChange={(e) => setMaxWeight(e.target.value)}
            />
          </label>
          <Button type="submit">{t("containers.create.submit")}</Button>
        </form>
      </Card>
    </aside>
  );
}
