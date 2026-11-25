import { useState } from "react";

const examples = [
  { flow: "Возврат", code: "IN261116000001" },
  { flow: "Досылка", code: "IN261116000004" },
  { flow: "Приём", code: "IN261116000219" },
];

export function DemoLabel({ busy, onScan }: { busy: boolean; onScan: (code: string) => void }) {
  const [code, setCode] = useState(examples[0].code);
  return <div className="demo-label">
    <label>Демо-этикетка
      <select value={code} onChange={event => setCode(event.target.value)} disabled={busy}>
        {examples.map(example => <option value={example.code} key={example.code}>{example.flow}</option>)}
      </select>
    </label>
    <button className="demo-code" type="button" disabled={busy} onClick={() => onScan(code)}
      title="Считать демо-этикетку">
      <img src={`/registration-labels/${code}.png`} alt="" width="210" height="38" />
      <span>{code}</span>
    </button>
  </div>;
}
