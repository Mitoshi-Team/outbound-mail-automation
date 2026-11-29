import { useEffect, useState } from "react";
import { t } from "../shared/i18n";
import { api } from "../shared/api/client";
import { WarningBanner } from "../ui";

export interface DispatchChoice {
  destination_index: string | null;
  delivery_method: string | null;
  direction: string | null;
}

export const EMPTY_CHOICE: DispatchChoice = { destination_index: null, delivery_method: null, direction: null };


type Props = { value: DispatchChoice; onChange: (value: DispatchChoice) => void; readOnly?: boolean; lockCriteria?: boolean };

export function DispatchFields({ value, onChange, readOnly, lockCriteria = false }: Props) {
  const [indices, setIndices] = useState<string[]>([]);
  const [methods, setMethods] = useState<string[]>([]);
  const [options, setOptions] = useState<string[] | null>(null);
  const [catalogError, setCatalogError] = useState(false);
  const [lookupError, setLookupError] = useState(false);
  const [retry, setRetry] = useState(0);
  const { destination_index: index, delivery_method: method, direction } = value;
  useEffect(() => {
    if (readOnly) return;
    let active = true;
    setCatalogError(false);
    Promise.all([api.GET("/api/dispatch-plan/indices"), api.GET("/api/dispatch-plan")])
      .then(([addresses, plan]) => {
        if (!active) return;
        if (!Array.isArray(addresses.data) || !Array.isArray(plan.data)) throw new Error(t("dispatch.error"));
        setIndices(addresses.data);
        setMethods([...new Set(plan.data.map(row => row.method))]);
      }).catch(() => { if (active) setCatalogError(true); });
    return () => { active = false; };
  }, [readOnly, retry]);
  useEffect(() => {
    let active = true;
    setOptions(null);
    setLookupError(false);
    if (!readOnly && index && method) {
      api.GET("/api/dispatch-plan", { params: { query: { index, method } } })
        .then(result => {
          if (!active) return;
          if (!Array.isArray(result.data)) throw new Error(t("dispatch.error"));
          setOptions([...new Set(result.data.map(row => row.direction))]);
        }).catch(() => { if (active) setLookupError(true); });
    }
    return () => { active = false; };
  }, [index, method, readOnly, retry]);

  if (readOnly) return <p>{t("dispatch.direction")}: {direction ?? "—"} · {index ?? "—"} · {method ?? "—"}</p>;
  return <fieldset><legend>{t("dispatch.title")}</legend>
    <small>{t("dispatch.demo")}</small>
    <label>{t("dispatch.index")}<select disabled={lockCriteria} value={index ?? ""} onChange={e => {
      setOptions(null); onChange({ ...value, destination_index: e.target.value || null, direction: null });
    }}><option value="">{t("dispatch.chooseIndex")}</option>
      {[...new Set([...(index ? [index] : []), ...indices])].map(i => <option key={i}>{i}</option>)}
    </select></label>
    <label>{t("dispatch.method")}<select disabled={lockCriteria} value={method ?? ""} onChange={e => {
      setOptions(null); onChange({ ...value, delivery_method: e.target.value || null, direction: null });
    }}><option value="">{t("dispatch.chooseMethod")}</option>
      {[...new Set([...(method ? [method] : []), ...methods])].map(m => <option key={m}>{m}</option>)}
    </select></label>
    <label>{t("dispatch.direction")}<select value={direction ?? ""} disabled={!options?.length}
      onChange={e => onChange({ ...value, direction: e.target.value || null })}>
      <option value="">{t("dispatch.chooseDirection")}</option>
      {options?.map(name => <option key={name}>{name}</option>)}
    </select></label>
    {options?.length === 0 && <WarningBanner>{t("dispatch.missing")}</WarningBanner>}
    {(catalogError || lookupError) && <WarningBanner>{t("dispatch.error")} <button type="button" onClick={() => setRetry(n => n + 1)}>{t("dispatch.retry")}</button></WarningBanner>}
  </fieldset>;
}
