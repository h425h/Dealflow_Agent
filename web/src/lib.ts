import type { Files, Report } from "./types.ts";

const SIGN: Record<string, string> = { AUD: "A$", USD: "US$", NZD: "NZ$", GBP: "£", EUR: "€", SGD: "S$" };

export function money(v: number, currency: string): string {
  return `${v < 0 ? "-" : ""}${SIGN[currency] ?? `${currency} `}${Math.abs(Math.round(v)).toLocaleString("en-AU")}`;
}

export function short(v: number, currency: string): string {
  const s = SIGN[currency] ?? `${currency} `;
  const a = Math.abs(v);
  if (a >= 1e9) return `${s}${(v / 1e9).toFixed(2)}bn`;
  if (a >= 1e6) return `${s}${(v / 1e6).toFixed(2)}m`;
  if (a >= 1e3) return `${s}${Math.round(v / 1e3)}k`;
  return `${s}${Math.round(v)}`;
}

export function withUnit(v: number, unit: string, currency: string): string {
  if (unit === "money") return short(v, currency);
  if (unit === "percent") return `${v}%`;
  if (unit === "months") return `${v} months`;
  return String(v);
}

export function day(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-AU", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

/** Split CSV text into rows. Handles quoted cells, which may contain commas and line breaks. */
export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [], cell = "", quoted = false;
  const s = text.replace(/^\uFEFF/, "");
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (quoted) {
      if (c === '"' && s[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && s[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

const cache = new WeakMap<Files, Map<string, string[][]>>();

/** The file row behind a reference such as "bank.csv:212", without its blank cells. */
export function openRow(files: Files, ref: string): { ref: string; cells: [string, string][] } | null {
  const m = /^([a-z_]+\.csv):(\d+)$/.exec(ref);
  if (!m || !(m[1] in files)) return null;
  let parsed = cache.get(files);
  if (!parsed) cache.set(files, (parsed = new Map()));
  if (!parsed.has(m[1])) parsed.set(m[1], parseCsv(files[m[1]]));
  const rows = parsed.get(m[1])!;
  const row = rows[Number(m[2]) - 1];
  if (!row) return null;
  return { ref, cells: rows[0].map((h, i) => [h, row[i] ?? ""] as [string, string]).filter(([, v]) => v !== "") };
}

export type Piece = { text: string; bold?: boolean; source?: string };

/** Turn a memo draft into pieces, each figure carrying where it came from. */
export function memoPieces(line: string, facts: Report["facts"]): Piece[] {
  const out: Piece[] = [];
  let bold = false;
  for (const part of line.split(/(\*\*|\{\{\s*[a-z0-9_.]+\s*\}\})/)) {
    if (!part) continue;
    if (part === "**") { bold = !bold; continue; }
    const m = /^\{\{\s*([a-z0-9_.]+)\s*\}\}$/.exec(part);
    const fact = m && facts[m[1]];
    // Definitions are facts too, but they are our words, not a figure from the records.
    if (fact) out.push({ text: fact.text, bold, source: /\d/.test(fact.text) && !/\.(meaning|basis|looser)$/.test(m![1]) ? fact.source : undefined });
    else out.push({ text: part, bold });
  }
  return out;
}

export interface FundInputs { pre: number; invest: number; fund: number; dilution: number; share: number }

/** Mirrors tieout/deal.py. tests/lib.test.mjs checks the two agree. */
export function dealView(i: FundInputs, claimed: number, paid: number) {
  const ownership = i.invest / (i.pre + i.invest);
  const atExit = ownership * (1 - i.dilution);
  return {
    ownership, atExit,
    onClaimed: claimed > 0 ? i.pre / claimed : null,
    onPaid: paid > 0 ? i.pre / paid : null,
    samePre: claimed > 0 ? (i.pre * paid) / claimed : null,
    exitNeeded: atExit > 0 ? (i.fund * i.share) / atExit : null,
  };
}
