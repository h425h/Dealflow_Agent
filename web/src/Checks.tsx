import { withUnit } from "./lib.ts";
import type { Report } from "./types.ts";

export function Checks({ r }: { r: Report }) {
  const rows = r.checks.filter((c) => c.metric !== "arr");
  const others = r.findings.filter((f) => !r.ladder.steps.some((s) => s.reason === f.code) && !f.code.startsWith("claim_"));
  if (!rows.length && !others.length) return null;
  return (
    <section className="checks" aria-labelledby="checks-title">
      <h2 id="checks-title">The other numbers on the slides</h2>
      {rows.length > 0 && (
        <div className="scroll">
          <table>
            <thead><tr><th scope="col">Metric</th><th scope="col">Deck</th><th scope="col">Records</th><th scope="col">What explains it</th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className={c.verdict}>
                  <th scope="row">{c.label}<small>{c.source}</small></th>
                  <td data-label="Deck">{withUnit(c.claimed, c.unit, r.currency)}</td>
                  <td data-label="Records">{c.found === null ? "No records" : withUnit(c.found, c.unit, r.currency)}</td>
                  <td>{c.verdict === "matches" ? "They agree." : c.verdict === "no_records" ? "The files don't cover this." :
                    c.looser_definition ? <>The deck's figure fits a looser definition: <em>{c.looser_definition}</em>. Ours uses {c.basis}.</> :
                      <>We couldn't reproduce the deck's figure. Ours uses {c.basis}.</>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {others.length > 0 && (
        <ul className="also">
          {others.map((f) => <li key={f.code + f.title}><h3>{f.title}</h3><p>{f.detail}</p><p className="ask"><strong>Ask the founder</strong> {f.ask}</p></li>)}
        </ul>
      )}
    </section>
  );
}
