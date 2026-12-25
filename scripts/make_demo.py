"""Write demo/lintel: a made-up Series A data room with a believable mix of problems.

The claims on the slides are not random. Each one is a real definition someone might
use in good faith; it is just a looser one than an investor means.
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from bench.generate import Builder, _csv, shift  # noqa: E402
from tieout.ingest import load  # noqa: E402
from tieout.metrics import _runway_over, compute  # noqa: E402

OUT = Path(__file__).parent.parent / "demo" / "lintel"
b = Builder(2264)
first = date(b.as_of.year, b.as_of.month, 1)

b.value = lambda: b.r.choice([24, 36, 48, 60, 72, 84, 96, 120, 144, 180]) * 1000

for _ in range(19):
    b.good()
# Customers who renewed onto a bigger plan partway through the year.
for v, up in ((60000, 1.8), (84000, 1.6), (48000, 2.0), (96000, 1.5), (72000, 1.7), (120000, 1.4), (36000, 2.0)):
    c, s = b.new_name(), shift(first, -b.r.randint(16, 21))
    mid = shift(s, 12)
    b.bill(c, b.contract(c, v, s, end=(mid - timedelta(days=1)).isoformat()), v, s, 1, stop=mid - timedelta(days=1))
    big = round(v * up, -3)
    b.bill(c, b.contract(c, big, mid), big, mid, 1)
    b.claim(c, big)
    b.truth.paid += big
# Customers from last year who left. The company does not hide them; it just doesn't mention them.
for v, gone in ((84000, 7), (60000, 5), (96000, 9), (36000, 3)):
    c, s = b.new_name(), shift(first, -21)
    left = shift(first, -gone) - timedelta(days=1)
    b.bill(c, b.contract(c, v, s, terminated=left.isoformat()), v, s, 1, stop=left)
for f in ("pilot", "pilot", "pilot", "not_live", "not_live", "opt_out", "ramp", "ramp", "usage_peak",
          "churned", "one_off", "overdue", "circular_cash", "underbilled"):
    b.fault(f)

# Costs, and the bank lines that go with them.
costs = []
for i in range(24, -1, -1):
    m = shift(first, -i)
    grow = 1 + max(0, 24 - i) * 0.02 + max(0, 5 - i) * 0.07
    for cat, label, amt, stop in (
            ("cogs", "Hosting", 13500, None), ("cogs", "Customer support salaries", 24000, None),
            ("rnd", "Model API and inference", 17500, None), ("rnd", "Engineering salaries", 142000, None),
            ("sales", "Customer onboarding", 11000, None), ("sales", "Sales and marketing", 96000, None),
            ("ga", "Rent, legal and finance", 41000, None)):
        a = round(amt * grow * b.r.uniform(0.96, 1.04), 2)
        costs.append(dict(month=m.isoformat()[:7], category=cat, label=label, amount=a))
        b.bank.append(dict(date=(m + timedelta(days=b.r.randint(10, 26))).isoformat(),
                           description=f"PAYMENT {label.upper()}", amount=-a, category="", currency=""))
b.bank.append(dict(date=shift(first, -13).isoformat(), description="SEED ROUND SETTLEMENT", amount=8500000,
                   category="financing", currency=""))
b.bank.append(dict(date=shift(first, -5).isoformat(), description="ATO RND TAX INCENTIVE", amount=388120.55,
                   category="grant", currency=""))
b.noise = lambda: None
case = b.finish("Lintel")
files = dict(case.files)
files["costs.csv"] = _csv(costs, ["month", "category", "label", "amount"])

meta = json.loads(files["company.json"])
meta["opening_cash"] = 1150000
arr = meta["claims"][0]["value"]
files["company.json"] = json.dumps(meta)
m = compute(load(files))
assert float(__import__("tieout.arr", fromlist=["x"]).build_ladder(load(files)).paid) == case.truth.paid
lines = lambda name: list(csv.DictReader(files[name].splitlines()))  # noqa: E731
n = len(lines("arr_schedule.csv"))
nrr, gm = float(m.retention.nrr_survivors), float(m.margin.as_booked)
runway = float(_runway_over(m.cash, 12))
cash = float(m.cash.balance)
quotes = {
    "arr": f"${arr / 1e6:.2f}m ARR", "customers": f"{n} customers", "nrr": f"{nrr:.0f}% net revenue retention",
    "gross_margin": f"{gm:.0f}% gross margin", "runway_months": f"{runway:.0f} months of runway",
    "cash": f"${cash / 1e6:.2f}m in the bank",
}
meta["claims"] = [
    dict(id="arr", metric="arr", value=arr, unit="money", quote=quotes["arr"], source="deck p.3"),
    dict(id="customers", metric="customers", value=n, unit="count", quote=quotes["customers"], source="deck p.3"),
    dict(id="nrr", metric="nrr", value=round(nrr), unit="percent", quote=quotes["nrr"], source="deck p.4"),
    dict(id="gm", metric="gross_margin", value=round(gm), unit="percent", quote=quotes["gross_margin"], source="deck p.5"),
    dict(id="cash", metric="cash", value=round(cash, -4), unit="money", quote=quotes["cash"], source="deck p.6"),
    dict(id="runway", metric="runway_months", value=round(runway), unit="months", quote=quotes["runway_months"], source="deck p.6"),
]
meta["round"] = {"name": "Series A", "pre_money": "38000000", "investment": "9500000"}
files["company.json"] = json.dumps(meta, indent=1)
files["deck.txt"] = "\f".join([
    "Lintel\nJob dispatch that runs itself, for building maintenance firms.\n(Made-up company for testing.)",
    "The problem\nMaintenance firms still allocate jobs by phone and whiteboard. Dispatchers leave, and the knowledge leaves with them.",
    f"Traction\n{quotes['arr']} at 30 November 2026, across {quotes['customers']}.",
    f"Customers stay and grow\n{quotes['nrr']} over the last twelve months.",
    f"Unit economics\n{quotes['gross_margin']}.",
    f"The round\nRaising $9.5m at $38m pre-money. We have {quotes['cash']} and {quotes['runway_months']}.",
])
OUT.mkdir(parents=True, exist_ok=True)
for name, text in files.items():
    (OUT / name).write_text(text)
(OUT / "README.md").write_text(
    "# Lintel is a made-up company\n\nEvery name, number and payment here was generated by `scripts/make_demo.py`. "
    "Any likeness to a real business is a coincidence.\n")
(OUT / "answers.json").write_text(json.dumps(dict(paid=case.truth.paid, drops=case.truth.drops, circular=case.truth.circular), indent=1))
