"""Score the engine on data rooms with known mistakes.

    python -m bench.run --cases 300
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from decimal import Decimal

from bench.generate import FAULTS, make
from tieout.arr import build_ladder, key
from tieout.findings import circular_cash
from tieout.ingest import load
from tieout.recon import reconcile


def score(case) -> dict:
    room = load(case.files)
    recon = reconcile(room)
    ladder = build_ladder(room, recon)
    want = {(d["reason"], key(d["customer"])): d["amount"] for d in case.truth.drops}
    got = defaultdict(float)
    for d in ladder.drops:
        got[(d.reason, key(d.customer))] += float(d.amount)
    for c in case.truth.circular:
        want[("circular_cash", key(c))] = None
    for f in circular_cash(room, recon):
        got[("circular_cash", key(f.customers[0]))] = None
    hits = [k for k in want if k in got and (want[k] is None or abs(want[k] - got[k]) <= max(1, want[k] * 0.005))]
    return dict(case=case.name, want=want, got=dict(got), hits=hits,
                missed=[k for k in want if k not in hits], extra=[k for k in got if k not in want],
                error=float(ladder.paid) - case.truth.paid, paid=case.truth.paid, claimed=case.truth.claimed,
                exact=ladder.claimed + ladder.understated - sum((d.amount for d in ladder.drops), Decimal(0)) == ladder.paid)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=300)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--json", help="write the results here")
    ap.add_argument("--messy", action="store_true", help="untidy exports: typos, blanks, odd payers, missing receipts")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    seeds = range(a.start, a.start + a.cases)
    rows = [score(make(s, messy=a.messy)) for s in seeds]
    clean = [score(make(s, faults=[], messy=a.messy)) for s in seeds]
    per = {}
    for f in FAULTS:
        planted = sum(1 for r in rows for k in r["want"] if k[0] == f)
        found = sum(1 for r in rows for k in r["hits"] if k[0] == f)
        false = sum(1 for r in rows + clean for k in r["extra"] if k[0] == f)
        per[f] = dict(planted=planted, found=found, false=false)
    planted = sum(p["planted"] for p in per.values())
    found = sum(p["found"] for p in per.values())
    extra = [(r["case"], k) for r in rows + clean for k in r["extra"]]
    out = dict(cases=len(rows), clean_cases=len(clean), planted=planted, found=found,
               false_alarms=len(extra), clean_with_false_alarm=sum(1 for r in clean if r["extra"]),
               paid_arr_exact=sum(1 for r in rows + clean if abs(r["error"]) < 1),
               paid_arr_within_2pct=sum(1 for r in rows + clean if abs(r["error"]) <= r["paid"] * 0.02),
               too_high=sum(1 for r in rows + clean if r["error"] >= 1),
               too_low=sum(1 for r in rows + clean if r["error"] <= -1),
               worst_error_pct=round(max(abs(r["error"]) / max(r["paid"], 1) for r in rows + clean) * 100, 2),
               bridges_exact=all(r["exact"] for r in rows + clean),
               mean_overstatement_pct=round(sum(r["claimed"] / r["paid"] - 1 for r in rows) / len(rows) * 100, 1),
               by_type=per)
    if a.v:
        for r in rows + clean:
            if r["missed"] or r["extra"] or abs(r["error"]) >= 1:
                print(r["case"], "missed", [(k, r["want"][k], r["got"].get(k)) for k in r["missed"]],
                      "extra", [(k, r["got"][k]) for k in r["extra"]], "err", round(r["error"], 2))
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(out, fh, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
