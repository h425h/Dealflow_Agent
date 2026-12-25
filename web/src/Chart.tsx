import { useState } from "react";
import { short } from "./lib.ts";
import type { Report } from "./types.ts";

const W = 560, H = 250, L = 8, R = 116, T = 26, B = 30;

function month(iso: string, year = true) {
  const [y, m] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-AU", { month: "short", ...(year && { year: "numeric" }), timeZone: "UTC" });
}

export function Chart({ r }: { r: Report }) {
  const data = r.monthly.filter((m, i) => m.arr > 0 || r.monthly.slice(0, i).some((p) => p.arr > 0));
  const [at, setAt] = useState<number | null>(null);
  if (data.length < 3) return null;
  const top = Math.max(r.ladder.claimed, ...data.map((d) => d.arr)) * 1.06;
  const x = (i: number) => L + (i / (data.length - 1)) * (W - L - R);
  const y = (v: number) => T + (1 - v / top) * (H - T - B);
  const last = data.length - 1;
  const seen = data[at ?? last];
  const line = data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(d.arr).toFixed(1)}`).join("");
  const far = Math.abs(y(r.ladder.claimed) - y(data[last].arr)) > 34;

  function move(e: React.PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W;
    setAt(Math.max(0, Math.min(last, Math.round(((px - L) / (W - L - R)) * last))));
  }

  return (
    <section className="chart" aria-labelledby="chart-title">
      <h2 id="chart-title">What was invoiced, month by month</h2>
      <p>Recurring invoices, as a yearly rate. {at === null ? "" : `${month(seen.month)}: ${short(seen.arr, r.currency)} from ${seen.customers} customers.`}</p>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" onPointerMove={move} onPointerLeave={() => setAt(null)}
        aria-label={`Invoiced recurring revenue went from ${short(data[0].arr, r.currency)} in ${month(data[0].month)} to ${short(data[last].arr, r.currency)} in ${month(data[last].month)}. The company claims ${short(r.ladder.claimed, r.currency)}.`}>
        <line className="axis" x1={L} x2={W - R} y1={y(0)} y2={y(0)} />
        <path className="trend" d={line} />
        <line className="gap" x1={x(last)} x2={x(last)} y1={y(data[last].arr) - 6} y2={y(r.ladder.claimed) + 7} />
        <circle className="said" cx={x(last)} cy={y(r.ladder.claimed)} r="5" />
        <text x={x(last) + 12} y={y(r.ladder.claimed) + 4}>{short(r.ladder.claimed, r.currency)}</text>
        {far && <text className="soft" x={x(last) + 12} y={y(r.ladder.claimed) + 21}>claimed</text>}
        <circle className="was" cx={x(at ?? last)} cy={y(seen.arr)} r="4.5" />
        <text x={x(last) + 12} y={y(data[last].arr) + 4}>{short(data[last].arr, r.currency)}</text>
        {far && <text className="soft" x={x(last) + 12} y={y(data[last].arr) + 21}>invoiced</text>}
        <text className="soft" x={L} y={H - 8}>{month(data[0].month)}</text>
        <text className="soft" x={x(last)} y={H - 8} textAnchor="end">{month(data[last].month)}</text>
      </svg>
    </section>
  );
}
