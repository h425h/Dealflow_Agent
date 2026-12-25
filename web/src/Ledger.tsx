import { useState } from "react";
import { money, openRow } from "./lib.ts";
import type { Files, Report, Rung, Step } from "./types.ts";

const RUNGS: { rung: Rung; title: string; proof: string }[] = [
  { rung: "contracted", title: "Under a signed contract", proof: "contract" },
  { rung: "live", title: "Live and recurring", proof: "contract" },
  { rung: "billed", title: "Invoiced for the current period", proof: "invoice" },
  { rung: "paid", title: "Paid", proof: "bank" },
];

export function Ledger({ r, files }: { r: Report; files: Files }) {
  const steps = r.ladder.steps;
  const biggest = [...steps].sort((a, b) => b.amount - a.amount)[0]?.reason ?? null;
  const [picked, setPicked] = useState<string | null>(biggest);
  const step = steps.find((s) => s.reason === picked);
  const n = (v: number) => Math.round(v).toLocaleString("en-AU");

  return (
    <section className="ledger" aria-labelledby="ledger-title">
      <div className="sheet">
        <h2 id="ledger-title">From the claim to the bank</h2>
        <table>
          <thead><tr><th scope="col">Annual recurring revenue</th><th scope="col">Agreed to</th><th scope="col" className="num">{r.currency}</th></tr></thead>
          <tbody>
            <tr className="claim"><th scope="row">Claimed</th><td>deck</td><td className="num">{n(r.ladder.claimed)}</td></tr>
            {r.ladder.understated > 0 && <tr><th scope="row">Left out by the company</th><td /><td className="num">{n(r.ladder.understated)}</td></tr>}
          </tbody>
          {RUNGS.map(({ rung, title, proof }) => (
            <tbody key={rung}>
              {steps.filter((s) => s.rung === rung).map((s) => (
                <Row key={s.reason} s={s} files={files} currency={r.currency} on={picked === s.reason} pick={() => setPicked(picked === s.reason ? null : s.reason)} />
              ))}
              <tr className={rung === "paid" ? "total last" : "total"}>
                <th scope="row">{title}</th><td><Tick />{proof}</td><td className="num">{n(r.ladder[rung])}</td>
              </tr>
            </tbody>
          ))}
        </table>
      </div>
      <aside className="paper" aria-live="polite">
        {step ? <Workpaper s={step} files={files} currency={r.currency} ask={r.findings.find((f) => f.code === step.reason)?.ask} />
          : <p className="empty">{steps.length ? "Choose a line to see the customers and file rows behind it." : "Nothing dropped out. Every claimed dollar was paid."}</p>}
      </aside>
    </section>
  );
}

function Row({ s, on, pick, files, currency }: { s: Step; on: boolean; pick: () => void; files: Files; currency: string }) {
  return (
    <>
      <tr className={on ? "drop on" : "drop"}>
        <th scope="row"><button aria-expanded={on} onClick={pick}>{s.label}</button></th>
        <td>{s.items.length === 1 ? "1 item" : `${s.items.length} items`}</td>
        <td className="num">({Math.round(s.amount).toLocaleString("en-AU")})</td>
      </tr>
      {on && <tr className="inline"><td colSpan={3}><Workpaper s={s} files={files} currency={currency} /></td></tr>}
    </>
  );
}

function Tick() {
  return <svg className="tick" viewBox="0 0 14 14" aria-hidden="true"><path d="M2 8.2 5.2 12 12.4 1.8" /></svg>;
}

function Workpaper({ s, files, currency, ask }: { s: Step; files: Files; currency: string; ask?: string }) {
  return (
    <div>
      <h3>{s.label}</h3>
      <p>{s.meaning}</p>
      <ul className="items">
        {s.items.slice(0, 12).map((i) => (
          <li key={i.customer + i.contract}>
            <p className="who"><strong>{i.customer}</strong><span className="num">{money(i.amount, currency)}</span></p>
            <p>{i.detail}</p>
            {i.evidence.length > 0 && (
              <details>
                <summary>{i.evidence.length === 1 ? "Show the file row" : `Show ${i.evidence.length} file rows`}</summary>
                {i.evidence.slice(0, 8).map((ref) => {
                  const row = openRow(files, ref);
                  return row && (
                    <div className="row" key={ref}>
                      <p>{ref.replace(":", ", row ")}</p>
                      <dl>{row.cells.map(([k, v]) => <div key={k}><dt>{k.replaceAll("_", " ")}</dt><dd>{v}</dd></div>)}</dl>
                    </div>
                  );
                })}
              </details>
            )}
          </li>
        ))}
      </ul>
      {s.items.length > 12 && <p>and {s.items.length - 12} more</p>}
      {ask && <p className="ask"><strong>Ask the founder</strong> {ask}</p>}
    </div>
  );
}
