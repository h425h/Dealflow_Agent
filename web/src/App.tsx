import { useEffect, useRef, useState } from "react";
import { Ask } from "./Ask.tsx";
import { Chart } from "./Chart.tsx";
import { Checks } from "./Checks.tsx";
import { Ledger } from "./Ledger.tsx";
import { Memo } from "./Memo.tsx";
import { Price } from "./Price.tsx";
import { Upload } from "./Upload.tsx";
import { day, short } from "./lib.ts";
import type { Files, Report } from "./types.ts";

type Deal = { report: Report; files: Files; demo: boolean };

export function App() {
  const [deal, setDeal] = useState<Deal | null>(null);
  const [demo, setDemo] = useState<Deal | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const top = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    fetch("/demo.json").then((r) => r.json()).then((d) => {
      const it = { ...d, demo: true } as Deal;
      setDemo(it);
      setDeal((now) => now ?? it);
    }).catch(() => setFailed(true));
  }, []);

  function show(next: Deal) {
    setDeal(next);
    setOpen(false);
    requestAnimationFrame(() => { window.scrollTo(0, 0); top.current?.focus({ preventScroll: true }); });
  }

  return (
    <>
      <header className="bar">
        <a className="mark" href="/">Tieout</a>
        <p>Checks a startup's claimed ARR against its own contracts, invoices and bank statements.</p>
        {deal && !deal.demo && demo && <button className="quiet" onClick={() => show(demo)}>Show the example</button>}
        <button className="main" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Close" : "Check your own files"}</button>
      </header>

      {open && demo && <Upload example={demo.files} onDone={(report, files) => show({ report, files, demo: false })} />}

      <main>
        {failed && <p className="note">The example didn't load. You can still check your own files.</p>}
        {!deal && !failed && <p className="note" role="status">Loading the example…</p>}
        {deal && <Deal key={deal.report.company + deal.report.as_of + deal.demo} {...deal} head={top} />}
      </main>

      <footer>
        <p>The check runs in this browser tab. Your files are not uploaded.</p>
        <p>A gap is a question for the founder. It doesn't show intent, and nothing here is investment advice.</p>
        <p><a href="https://github.com/h425h/Dealflow_Agent">Source code</a>, by Harsh Mishra</p>
      </footer>
    </>
  );
}

function Deal({ report: r, files, demo, head }: Deal & { head: React.Ref<HTMLHeadingElement> }) {
  const cur = r.currency;
  const same = Math.abs(r.ladder.claimed - r.ladder.paid) < r.ladder.claimed * 0.01;
  return (
    <>
      <section className="open">
        <h1 ref={head} tabIndex={-1}>
          {r.company} reports {short(r.ladder.claimed, cur)} of ARR. Its records {same ? "support that." : `support ${short(r.ladder.paid, cur)}.`}
        </h1>
        <p>
          At {day(r.as_of)}. {r.matching.receipts_matched} bank receipts matched to invoices, {r.matching.receipts_unmatched} left over.
          {demo && " Lintel is a made-up company, and every name and number here was generated."}
        </p>
      </section>
      {r.issues.length > 0 && (
        <details className="issues">
          <summary>{r.issues.length} {r.issues.length === 1 ? "row was" : "rows were"} skipped because we couldn't read {r.issues.length === 1 ? "it" : "them"}</summary>
          <ul>{r.issues.slice(0, 50).map((i) => <li key={i}>{i}</li>)}</ul>
        </details>
      )}
      <Ledger r={r} files={files} />
      <div className="pair">
        <Chart r={r} />
        <Price r={r} />
      </div>
      <Checks r={r} />
      <Memo r={r} />
      <Ask files={files} />
    </>
  );
}
