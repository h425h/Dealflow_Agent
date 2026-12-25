import { useId, useState } from "react";
import { check } from "./engine.ts";
import { parseCsv } from "./lib.ts";
import type { Files, Report } from "./types.ts";

const WANTED: { name: string; title: string; why: string; need: boolean }[] = [
  { name: "contracts.csv", title: "Contracts", why: "One row each: customer, type, dates, yearly value", need: true },
  { name: "invoices.csv", title: "Invoices", why: "Last 25 months, with the service period", need: true },
  { name: "bank.csv", title: "Bank transactions", why: "Date, description, amount. Without it nothing counts as paid", need: false },
  { name: "arr_schedule.csv", title: "ARR schedule", why: "The company's own list of customers and ARR", need: false },
  { name: "costs.csv", title: "Costs", why: "Monthly, for gross margin", need: false },
];
const CLAIMS = [
  ["arr", "ARR", "money"], ["nrr", "Net revenue retention, %", "percent"], ["gross_margin", "Gross margin, %", "percent"],
  ["customers", "Customers", "count"], ["runway_months", "Runway, months", "months"],
] as const;

export function Upload({ example, onDone }: { example: Files; onDone: (r: Report, f: Files) => void }) {
  const [files, setFiles] = useState<Files>({});
  const [form, setForm] = useState<Record<string, string>>({ currency: "AUD" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const id = useId();
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  async function take(list: FileList | null, as?: string) {
    setError("");
    const next = { ...files };
    const odd: string[] = [];
    for (const f of Array.from(list ?? [])) {
      const name = as ?? WANTED.find((w) => w.name === f.name.toLowerCase())?.name ?? (f.name.toLowerCase() === "company.json" ? "company.json" : "");
      if (f.size > 20_000_000) { setError(`${f.name} is larger than 20 MB. Export only the last 25 months.`); continue; }
      if (name) next[name] = await f.text(); else odd.push(f.name);
    }
    setFiles(next);
    if (odd.length) setError(`We couldn't tell what ${odd.join(", ")} is. Use the button next to the file it should be.`);
  }

  async function run(e: React.FormEvent) {
    e.preventDefault();
    const fx: Record<string, string> = {};
    for (const part of (form.fx ?? "").split(/[,;]/).filter((p) => p.trim())) {
      const m = /^\s*([A-Za-z]{3})\s*[=: ]\s*(\d+(?:\.\d+)?)\s*$/.exec(part);
      if (!m) return setError(`Write exchange rates like "USD 1.50, EUR 1.63". We couldn't read "${part.trim()}".`);
      fx[m[1].toUpperCase()] = m[2];
    }
    setBusy(true);
    setError("");
    const all = { ...files };
    all["company.json"] ??= JSON.stringify({
      company: form.company, as_of: form.as_of, currency: form.currency, fx, opening_cash: money(form.opening),
      claims: CLAIMS.filter(([k]) => form[k]?.trim()).map(([k, , unit]) => ({ id: k, metric: k, value: form[k], unit, quote: "", source: "deck" })),
      round: money(form.pre) && money(form.invest) ? { pre_money: money(form.pre), investment: money(form.invest) } : {},
    });
    try { onDone(await check(all), all); } catch (err) { setError(err instanceof Error ? err.message : "The check failed."); } finally { setBusy(false); }
  }

  const money = (v?: string) => v?.replace(/[,\s$]/g, "") || undefined;
  const ready = files["contracts.csv"] && files["invoices.csv"];
  const own = !files["company.json"];
  const input = (k: string, label: string, extra: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label key={k}>{label}<input name={k} value={form[k] ?? ""} onChange={set(k)} {...extra} /></label>
  );

  return (
    <form className="upload" onSubmit={run} aria-label="Check your own files">
      <fieldset onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); void take(e.dataTransfer.files); }}>
        <legend>Files</legend>
        <p>Drop CSV files here or choose them one by one. They're read inside this tab and never uploaded.</p>
        <ul>
          {WANTED.map((w) => (
            <li key={w.name}>
              <div><strong>{w.title}{w.need ? "" : " (optional)"}</strong><span>{files[w.name] ? `${parseCsv(files[w.name]).length - 1} rows` : w.why}</span></div>
              <a download={w.name} href={`data:text/csv;charset=utf-8,${encodeURIComponent(example[w.name].split("\n").slice(0, 4).join("\n"))}`}>Example</a>
              <label className="pick" htmlFor={id + w.name}>{files[w.name] ? "Replace" : "Choose"}</label>
              <input id={id + w.name} className="hide" type="file" accept=".csv,text/csv" onChange={(e) => void take(e.target.files, w.name)} />
            </li>
          ))}
        </ul>
      </fieldset>
      {own && (
        <fieldset>
          <legend>What the company says</legend>
          <div className="grid">
            {input("company", "Company", { required: true })}
            {input("as_of", "Reporting date", { required: true, type: "date" })}
            {input("currency", "Currency", { required: true, pattern: "[A-Za-z]{3}", maxLength: 3, title: "Three letters, such as AUD" })}
            {CLAIMS.map(([k, label]) => input(k, label, { inputMode: "decimal", required: k === "arr" && !files["arr_schedule.csv"] }))}
            {input("fx", `Exchange rates into ${form.currency || "that currency"}`, { placeholder: "USD 1.50, EUR 1.63" })}
            {input("opening", "Bank balance before the first row", { inputMode: "decimal" })}
            {input("pre", "Pre-money (optional)", { inputMode: "decimal" })}
            {input("invest", "Round size (optional)", { inputMode: "decimal" })}
          </div>
        </fieldset>
      )}
      <div className="go">
        <button className="main" disabled={!ready || busy}>{busy ? "Checking…" : "Check these files"}</button>
        <p role="status">{error ? <span className="bad">{error}</span> : busy ? "The first check takes a few seconds while Python loads in your browser." : ready ? "" : "Contracts and invoices are needed before we can start."}</p>
      </div>
    </form>
  );
}
