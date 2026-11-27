import { useState } from "react";

import { t } from "../shared/i18n";
import type { Container } from "../shared/types";
import { Button, Input, Modal, WarningBanner } from "../ui";
import { saveContainerDetails } from "./containerActions";
import { missingRequisites } from "./requisites";

// Справочники формы (RS-010): значения — как в бэкенде (app/reference.py),
// меняются только вместе с контрактом. Ручной ввод вида вложения исключён (RSec-003).
const CONTENT_KIND_OPTIONS = [
  "С рег. отправлениями",
  "Простая ёмкость",
  "С ТМЦ",
  "С порожней тарой",
  "С печатью",
  "Со счетами и ДМ",
];
const CATEGORY_OPTIONS = ["заказная", "страховая", "EMS", "сборная", "простая"];
const KIND_OPTIONS = ["мешок", "мешок М", "ящик", "коробка", "газетная пачка", "контейнер", "паллета"];

type Props = {
  container: Container;
  /** Причина открытия модалки: перечень недостающих реквизитов либо null */
  warning: string | null;
  /** Режим просмотра: закрытая ёмкость не редактируется (RS-012 в UI) */
  readOnly?: boolean;
  onClose: () => void;
};

/**
 * Modal реквизитов ёмкости (спека containers, «Реквизиты ёмкости», change #10):
 * вид вложения, вид ёмкости, модель/номер тары, пломба, масса тары.
 * Сохранение — PUT /api/containers/{id}/details; ошибки API — баннер в модалке.
 */
export function ContainerDetailsModal({ container, warning, readOnly = false, onClose }: Props) {
  const [contentKind, setContentKind] = useState(container.content_kind ?? "");
  const [category, setCategory] = useState(container.category);
  const [kind, setKind] = useState(container.container_kind);
  const [taraModel, setTaraModel] = useState(container.tara_model ?? "");
  const [taraNumber, setTaraNumber] = useState(container.tara_number ?? "");
  const [sealNumber, setSealNumber] = useState(container.seal_number ?? "");
  const [taraWeight, setTaraWeight] = useState(
    container.tara_weight_g > 0 ? String(container.tara_weight_g) : "",
  );
  const [error, setError] = useState<string | null>(warning);
  const [saving, setSaving] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    const failure = await saveContainerDetails(container.id, {
      content_kind: contentKind || null,
      category,
      container_kind: kind,
      tara_model: taraModel.trim() || null,
      tara_number: taraNumber.trim() || null,
      seal_number: sealNumber.trim() || null,
      tara_weight_raw: taraWeight,
    });
    setSaving(false);
    if (failure === null) {
      onClose();
      return;
    }
    setError(failure);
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
      <form className="ui-form" onSubmit={(e) => void submit(e)}>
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
          <select value={category} disabled={readOnly} onChange={(e) => setCategory(e.target.value)}>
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
        {!readOnly && (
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
