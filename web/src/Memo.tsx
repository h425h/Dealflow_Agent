import { useState } from "react";
import { memoPieces } from "./lib.ts";
import type { Report } from "./types.ts";

function plain(draft: string, facts: Report["facts"]) {
  return draft.replace(/\{\{\s*([a-z0-9_.]+)\s*\}\}/g, (_, k) => facts[k]?.text ?? "");
}

export function Memo({ r }: { r: Report }) {
  return (
    <section className="memo" aria-labelledby="memo-title">
      <div>
        <div className="head"><h2 id="memo-title">Memo section</h2><Copy text={plain(r.memo_draft, r.facts)} label="Copy memo" /></div>
        <p className="how">Nobody typed the underlined figures. They're filled in from the records, and a draft that types its own is refused. Point at one to see its source.</p>
        <article>{r.memo_draft.split("\n\n").slice(1).map((block) => <Block key={block} text={block} facts={r.facts} />)}</article>
      </div>
      <div>
        <div className="head"><h2>Message to the founder</h2><Copy text={r.founder_questions} label="Copy message" /></div>
        <p className="how">A draft. It asks, and it doesn't accuse.</p>
        <article className="letter">{r.founder_questions.trim()}</article>
      </div>
    </section>
  );
}

function Block({ text, facts }: { text: string; facts: Report["facts"] }) {
  const inline = (line: string) => memoPieces(line, facts).map((p, i) => {
    const body = p.source ? <span className="fact" tabIndex={0} title={`From ${p.source}`} aria-label={`${p.text}, from ${p.source}`}>{p.text}</span> : p.text;
    return p.bold ? <strong key={i}>{body}</strong> : <span key={i}>{body}</span>;
  });
  if (text.startsWith("## ")) return <h3>{text.slice(3)}</h3>;
  if (text.startsWith("- ")) return <ul>{text.split("\n").map((l) => <li key={l}>{inline(l.slice(2))}</li>)}</ul>;
  return <p>{inline(text)}</p>;
}

export function Copy({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<"" | "Copied" | "Couldn't copy">("");
  return (
    <button className="quiet" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setState("Copied"); } catch { setState("Couldn't copy"); }
      setTimeout(() => setState(""), 1800);
    }}><span role="status">{state || label}</span></button>
  );
}
