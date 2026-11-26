import { useId, useState, type FormEvent } from "react";

import { t } from "../../shared/i18n";
import { Button, Input } from "../../ui";

const shipmentFields = {
  mailKind: "registration.manual.mailKind",
  weightG: "registration.manual.weightG",
  category: "registration.manual.category",
  deliveryMethod: "registration.manual.deliveryMethod",
  origin: "registration.manual.origin",
  shortName: "registration.manual.shortName",
} as const;

type ShipmentField = keyof typeof shipmentFields;
type ManualShipmentDraft = Record<Exclude<ShipmentField, "weightG">, string> & { weightG: number };
type DraftErrors = Partial<Record<ShipmentField, "required" | "invalid">>;

export function parseManualShipment(fields: FormData):
  | { ok: true; draft: ManualShipmentDraft }
  | { ok: false; errors: DraftErrors } {
  const readField = (field: ShipmentField) => String(fields.get(field) ?? "").trim();
  const mailKind = readField("mailKind");
  const weightText = readField("weightG").replace(/\s/g, "");
  const weightG = Number(weightText);
  const errors: DraftErrors = {};
  if (!mailKind) errors.mailKind = "required";
  if (!weightText) errors.weightG = "required";
  else if (!/^\d+$/.test(weightText) || !Number.isSafeInteger(weightG) || weightG <= 0) {
    errors.weightG = "invalid";
  }
  if (errors.mailKind || errors.weightG) return { ok: false, errors };

  return {
    ok: true,
    draft: {
      mailKind,
      weightG,
      category: readField("category"),
      deliveryMethod: readField("deliveryMethod"),
      origin: readField("origin"),
      shortName: readField("shortName"),
    },
  };
}

export function ManualShipmentForm({ barcode }: { barcode: string }) {
  const titleId = useId();
  const [errors, setErrors] = useState<DraftErrors>({});
  const [draft, setDraft] = useState<ManualShipmentDraft | null>(null);
  const [editing, setEditing] = useState(true);
  const fields = Object.keys(shipmentFields) as ShipmentField[];

  function saveDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = parseManualShipment(new FormData(event.currentTarget));
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    // Черновик не является проверенным отправлением, поэтому не попадает в общий store.
    setDraft(result.draft);
    setErrors({});
    setEditing(false);
  }

  return (
    <section className="manual-shipment">
      <h3 id={titleId}>{t("registration.manual.title")}</h3>
      <p>{t("registration.manual.temporary")}</p>
      {editing || !draft ? (
        <form aria-labelledby={titleId} noValidate onSubmit={saveDraft}>
          <label>
            {t("registration.manual.barcode")}
            <Input value={barcode} readOnly />
          </label>
          {fields.map((field) => {
            const error = errors[field];
            const errorId = `${titleId}-${field}-error`;
            return (
              <div key={field} className="manual-shipment-field">
                <label>
                  {t(shipmentFields[field])}
                  <Input
                    name={field}
                    defaultValue={draft?.[field]}
                    autoFocus={field === "mailKind"}
                    inputMode={field === "weightG" ? "numeric" : undefined}
                    required={field === "mailKind" || field === "weightG"}
                    aria-invalid={error ? true : undefined}
                    aria-describedby={error ? errorId : undefined}
                  />
                </label>
                {error && (
                  <span id={errorId} role="alert">
                    {t(error === "required" ? "registration.manual.required" : "registration.manual.invalidWeight")}
                  </span>
                )}
              </div>
            );
          })}
          <Button type="submit">{t("registration.manual.save")}</Button>
        </form>
      ) : (
        <>
          <p role="status">{t("registration.manual.saved")}</p>
          <dl className="manual-shipment-summary">
            <div>
              <dt>{t("registration.manual.barcode")}</dt>
              <dd>{barcode}</dd>
            </div>
            {fields.filter((field) => draft[field] !== "").map((field) => (
              <div key={field}>
                <dt>{t(shipmentFields[field])}</dt>
                <dd>{draft[field]}</dd>
              </div>
            ))}
          </dl>
          <Button type="button" variant="secondary" onClick={() => setEditing(true)}>
            {t("registration.manual.edit")}
          </Button>
        </>
      )}
    </section>
  );
}
