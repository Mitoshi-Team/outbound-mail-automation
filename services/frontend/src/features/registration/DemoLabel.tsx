import { useState } from "react";
import { t } from "../../shared/i18n";

const examples = [
  { flow: "Возврат", code: "99000011000017" },
  { flow: "Досылка", code: "RR123456785RU" },
  { flow: "Приём", code: "99000011002196" },
];

export function DemoLabel({ busy, onScan }: { busy: boolean; onScan: (code: string) => void }) {
  const [code, setCode] = useState(examples[0].code);
  return <div className="demo-label">
    <label>{t("registration.label.title")}
      <select value={code} onChange={event => setCode(event.target.value)} disabled={busy}>
        {examples.map(example => <option value={example.code} key={example.code}>{example.flow}</option>)}
      </select>
    </label>
    <button className="demo-code" type="button" disabled={busy} onClick={() => onScan(code)}
      title={t("registration.label.scan")}>
      <img src={`/registration-labels/${code}.svg`} alt="" width="210" height="38" />
      <span>{code}</span>
    </button>
  </div>;
}
