import { useState } from "react";

import {
  CONTAINER_KIND_RPO_GROUP,
  CONTAINER_CATEGORY_OPTIONS as CATEGORY_OPTIONS,
  CONTAINER_CONTENT_KIND_OPTIONS as CONTENT_KIND_OPTIONS,
  CONTAINER_KIND_OPTIONS as KIND_OPTIONS,
} from "../shared/constants";
import { t } from "../shared/i18n";
import type { Container } from "../shared/types";
import { Button, Input, Modal, WarningBanner } from "../ui";
import { saveContainerDetails } from "./containerActions";
import { defaultMaxWeightG } from "./kindLimits";
import { missingRequisites } from "./requisites";

import { DispatchFields, type DispatchChoice } from "./DispatchFields";

type Props = {
  container: Container;
  /** Причина открытия модалки: перечень недостающих реквизитов либо null */
  warning: string | null;
  /** Режим просмотра: закрытая ёмкость не редактируется (RS-012 в UI) */
  readOnly?: boolean;
  onClose: () => void;
};

/** Черновик реквизитов, влияющих на очистку состава (issue #23). */
export interface DetailsDraft {
  contentKind: string;
  kind: string;
  taraModel: string;
}

export interface ClearItemsWarning {
  itemsCount: number;
  itemsWeightG: number;
  /** Справочный лимит нового вида тары; null — вид вне справочника (BR-003) */
  newLimitG: number | null;
}

/**
 * Issue #23 (руководство СИП 3.1.2): смена вида вложения / вида ёмкости /
 * модели тары у непустой ёмкости исключит все вложения — предупреждение до
 * сохранения. Сравнение нормализованных значений повторяет бэкенд (_clean_str).
 */
export function clearItemsWarning(
  container: Container,
  draft: DetailsDraft,
): ClearItemsWarning | null {
  const contentChanged = (draft.contentKind || null) !== (container.content_kind ?? null);
  const kindChanged = draft.kind !== container.container_kind;
  const taraModelChanged = (draft.taraModel.trim() || null) !== (container.tara_model ?? null);
  if ((!contentChanged && !kindChanged && !taraModelChanged) || container.items.length === 0) {
    return null;
  }
  return {
    itemsCount: container.items.length,
    itemsWeightG: container.items.reduce((sum, item) => sum + item.weight_g, 0),
    newLimitG: defaultMaxWeightG(draft.kind) ?? null,
  };
}

/** Текст предупреждения: i18n + подстановка значений (RS-009). */
export function clearItemsWarningText(warning: ClearItemsWarning): string {
  const base = t("containers.details.clearItems")
    .replace("{count}", String(warning.itemsCount))
    .replace("{weight}", String(warning.itemsWeightG));
  if (warning.newLimitG !== null && warning.newLimitG < warning.itemsWeightG) {
    // RS-015: новый лимит меньше текущего веса вложений — предупреждаем отдельно
    return `${base} ${t("containers.details.clearItemsLimit")
      .replace("{limit}", String(warning.newLimitG))
      .replace("{weight}", String(warning.itemsWeightG))}`;
  }
  return base;
}

/**
 * Modal реквизитов ёмкости (спека containers, «Реквизиты ёмкости», change #10):
 * направление из плана, вид вложения и ёмкости, модель/номер тары, пломба, масса тары.
 * Сохранение — PUT /api/containers/{id}/details; ошибки API — баннер в модалке.
 */
export function ContainerDetailsModal({ container, warning, readOnly = false, onClose }: Props) {
  const group = container.container_kind === CONTAINER_KIND_RPO_GROUP;
  const [route, setRoute] = useState<DispatchChoice>({ destination_index: container.destination_index ?? null, delivery_method: container.delivery_method ?? null, direction: container.direction ?? null });
  const [routeTouched, setRouteTouched] = useState(false);
  const [contentKind, setContentKind] = useState(container.content_kind ?? "");
  const [category, setCategory] = useState(container.category ?? "");
  const [categoryTouched, setCategoryTouched] = useState(false);
  const [kind, setKind] = useState(container.container_kind);
  const [taraModel, setTaraModel] = useState(container.tara_model ?? "");
  const [taraNumber, setTaraNumber] = useState(container.tara_number ?? "");
  const [sealNumber, setSealNumber] = useState(container.seal_number ?? "");
  const [taraWeight, setTaraWeight] = useState(
    container.tara_weight_g > 0 ? String(container.tara_weight_g) : "",
  );
  const [error, setError] = useState<string | null>(warning);
  const [saving, setSaving] = useState(false);
  // Issue #23: предупреждение о смене параметров и очистке вложений
  const [confirmingClear, setConfirmingClear] = useState(false);
  const pendingClear = readOnly
    ? null
    : clearItemsWarning(container, { contentKind, kind, taraModel });
  const showClearConfirm = confirmingClear && pendingClear !== null;

  const persist = async (confirmClear: boolean) => {
    setSaving(true);
    const failure = await saveContainerDetails(container.id, {
      ...(routeTouched ? { route } : {}),
      content_kind: contentKind || null,
      // Без явного выбора не перезаписываем авто-категорию её старым отображением.
      ...(categoryTouched ? { category: category || null } : {}),
      container_kind: kind,
      tara_model: taraModel.trim() || null,
      tara_number: taraNumber.trim() || null,
      seal_number: sealNumber.trim() || null,
      tara_weight_raw: taraWeight,
      confirm_clear_items: confirmClear,
    });
    setSaving(false);
    if (failure === null) {
      onClose();
      return;
    }
    setError(failure);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (showClearConfirm) {
      // Ревью PR #30 (п.2): Enter в поле не подтверждает очистку — только
      // явный клик по «Сменить» (опасное действие не срабатывает неявно).
      return;
    }
    if (pendingClear !== null && !confirmingClear) {
      // Первое сохранение — только предупреждение; состав не меняется
      setError(null);
      setConfirmingClear(true);
      return;
    }
    await persist(confirmingClear && pendingClear !== null);
  };

  return (
    <Modal
      open
      title={`${t("containers.details.title")} №${container.id}${readOnly ? ` — ${t("containers.details.readOnly")}` : ""}`}
      onClose={onClose}
    >
      {!readOnly && error && (
        <WarningBanner tone={warning === error ? "warning" : "error"}>
          <div>{error}</div>
        </WarningBanner>
      )}
      {!readOnly && showClearConfirm && pendingClear && (
        <WarningBanner tone="warning">
          <div>{clearItemsWarningText(pendingClear)}</div>
          <div className="ui-modal__footer">
            <Button type="button" disabled={saving} onClick={() => void persist(true)}>
              {t("containers.details.clearItemsConfirm")}
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={saving}
              onClick={() => setConfirmingClear(false)}
            >
              {t("containers.details.clearItemsCancel")}
            </Button>
          </div>
        </WarningBanner>
      )}
      <form className="ui-form" onSubmit={(e) => void submit(e)}>
        <DispatchFields value={route} readOnly={readOnly} onChange={next => { setRoute(next); setRouteTouched(true); }} />
        {!group && <>
        <label>
          {t("containers.details.contentKind")}
          <select value={contentKind} disabled={readOnly} onChange={(e) => setContentKind(e.target.value)}>
            <option value="">{t("containers.direction.unset")}</option>
            {CONTENT_KIND_OPTIONS.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("containers.details.category")}
          <select
            value={category}
            disabled={readOnly}
            onChange={(e) => {
              setCategory(e.target.value);
              setCategoryTouched(true);
            }}
          >
            <option value="">{t("containers.category.auto")}</option>
            {CATEGORY_OPTIONS.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("containers.details.kind")}
          <select value={kind} disabled={readOnly} onChange={(e) => setKind(e.target.value)}>
            {KIND_OPTIONS.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("containers.details.taraModel")}
          <Input value={taraModel} disabled={readOnly} onChange={(e) => setTaraModel(e.target.value)} />
        </label>
        <label>
          {t("containers.details.taraNumber")}
          <Input value={taraNumber} disabled={readOnly} onChange={(e) => setTaraNumber(e.target.value)} />
        </label>
        <label>
          {t("containers.details.sealNumber")}
          <Input value={sealNumber} disabled={readOnly} onChange={(e) => setSealNumber(e.target.value)} />
        </label>
        <label>
          {t("containers.details.taraWeight")}
          <Input
            value={taraWeight}
            inputMode="numeric"
            disabled={readOnly}
            onChange={(e) => setTaraWeight(e.target.value)}
          />
        </label>
        </>}
        {!readOnly && !showClearConfirm && (
          <Button type="submit" disabled={saving}>
            {t("containers.details.save")}
          </Button>
        )}
      </form>
    </Modal>
  );
}

/** Заголовок предупреждения о неполных реквизитах — общий для кнопки закрытия и модалки. */
export function incompleteRequisitesMessage(container: Container): string | null {
  const missing = missingRequisites(container);
  if (missing.length === 0) return null;
  return `${t("containers.details.incomplete")}: ${missing.join(", ")}`;
}
