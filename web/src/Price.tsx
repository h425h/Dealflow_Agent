import { useId, useState } from "react";
import { dealView, short } from "./lib.ts";
import type { Report } from "./types.ts";

export function Price({ r }: { r: Report }) {
  const cur = r.currency;
  const [i, set] = useState({
    pre: (r.price?.pre_money ?? r.ladder.claimed * 10) / 1e6, invest: (r.price?.investment ?? r.ladder.claimed * 2.5) / 1e6,
    fund: 300, dilution: 40, share: 33,
  });
  const v = dealView({ pre: i.pre * 1e6, invest: i.invest * 1e6, fund: i.fund * 1e6, dilution: i.dilution / 100, share: i.share / 100 },
    r.ladder.claimed, r.ladder.paid);
  const x = (n: number | null) => (n === null ? "n/a" : `${n.toFixed(1)}x`);
  const field = (k: keyof typeof i, label: string, unit: string, max?: number) => (
    <Field label={label} unit={unit} value={i[k]} max={max} onChange={(n) => set({ ...i, [k]: n })} />
  );
  return (
    <section className="price" aria-labelledby="price-title">
      <h2 id="price-title">What that does to the price</h2>
      <div className="fields">
        {field("pre", "Pre-money", "m")}{field("invest", "Your cheque", "m")}{field("fund", "Fund size", "m")}
        {field("dilution", "Later dilution", "%", 99)}{field("share", "Share of fund to return", "%", 1000)}
      </div>
      <dl className="results">
        <div><dt>Multiple of claimed ARR</dt><dd>{x(v.onClaimed)}</dd></div>
        <div><dt>Multiple of paid ARR</dt><dd>{x(v.onPaid)}</dd></div>
        <div><dt>Pre-money at the claimed multiple, on paid ARR</dt><dd>{v.samePre === null ? "n/a" : short(v.samePre, cur)}</dd></div>
        <div><dt>You own now, then at exit</dt><dd>{(v.ownership * 100).toFixed(1)}%, {(v.atExit * 100).toFixed(1)}%</dd></div>
        <div><dt>Sale price that returns {i.share}% of the fund</dt><dd>{v.exitNeeded === null ? "n/a" : short(v.exitNeeded, cur)}</dd></div>
      </dl>
    </section>
  );
}

function Field({ label, unit, value, onChange, max }: { label: string; unit: string; value: number; onChange: (n: number) => void; max?: number }) {
  const id = useId();
  const [text, setText] = useState(String(Number(value.toFixed(2))));
  const n = Number(text);
  const bad = text.trim() === "" || !Number.isFinite(n) || n < 0 || (max !== undefined && n > max) || (unit === "m" && n === 0);
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <span><input id={id} inputMode="decimal" value={text} aria-invalid={bad} onChange={(e) => {
        setText(e.target.value);
        const next = Number(e.target.value);
        if (e.target.value.trim() && Number.isFinite(next) && next >= 0 && (max === undefined || next <= max) && !(unit === "m" && next === 0)) onChange(next);
      }} />{unit}</span>
    </div>
  );
}
