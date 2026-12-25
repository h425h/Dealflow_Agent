export type Files = Record<string, string>;

export interface Item { customer: string; contract: string; amount: number; detail: string; evidence: string[] }
export interface Step { reason: string; rung: Rung; label: string; meaning: string; amount: number; items: Item[] }
export type Rung = "contracted" | "live" | "billed" | "paid";

export interface Report {
  company: string; as_of: string; currency: string; synthetic: boolean;
  ladder: { claimed: number; understated: number; steps: Step[] } & Record<Rung, number>;
  customers: { customer: string; claimed: number; contracted: number; live: number; billed: number; paid: number; unfamiliar_payer: boolean;
    reasons: { reason: string; amount: number; detail: string }[] }[];
  checks: { id: string; metric: string; label: string; claimed: number; found: number | null; unit: string;
    verdict: "matches" | "overstated" | "understated" | "no_records"; quote: string; source: string; looser_definition: string; basis: string }[];
  findings: { code: string; severity: "high" | "medium" | "low"; title: string; detail: string; ask: string; amount: number; customers: string[]; evidence: string[] }[];
  matching: { receipts_matched: number; receipts_unmatched: number; by_rule: Record<string, { count: number; meaning: string }> };
  monthly: { month: string; arr: number; customers: number }[];
  price?: { pre_money: number; investment: number };
  facts: Record<string, { value: unknown; text: string; source: string }>;
  memo_draft: string; founder_questions: string; issues: string[]; renamed: Record<string, string>;
}
