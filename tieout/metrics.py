"""Retention, concentration, margin and runway, recomputed from invoices, costs and
the bank. Also: when a claimed figure does not match, which *other* definition of the
same metric would produce it. A founder who used a looser definition is a different
conversation from one whose number cannot be reproduced at all."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from .arr import annual_rate, build_ladder, key
from .model import DataRoom
from .money import ZERO, add_months, cents, month_end
from .recon import Reconciliation, reconcile

HUNDRED = Decimal(100)
# Costs that belong in cost of revenue for a software or AI company, wherever booked.
DELIVERY_WORDS = ("hosting", "cloud", "inference", "model api", "llm", "gpu", "support",
                  "payment processing", "onboarding", "data licence", "data license")


def _pct(a: Decimal, b: Decimal) -> Optional[Decimal]:
    return (a / b * HUNDRED).quantize(Decimal("0.1")) if b > ZERO else None


@dataclass
class Cube:
    """Recurring revenue run-rate per customer at each month end, from invoices."""
    months: List[date]
    rows: Dict[str, Dict[date, Decimal]]
    names: Dict[str, str]

    def total(self, m: date) -> Decimal:
        return sum((r.get(m, ZERO) for r in self.rows.values()), ZERO)


def build_cube(room: DataRoom, recon: Reconciliation, months: int = 25) -> Cube:
    recurring = {c.contract_id for c in room.contracts if c.kind in ("subscription", "usage")}
    end = month_end(room.as_of) if room.as_of == month_end(room.as_of) else month_end(add_months(room.as_of, -1))
    span = [month_end(add_months(date(end.year, end.month, 1), -i)) for i in range(months - 1, -1, -1)]
    rows: Dict[str, Dict[date, Decimal]] = defaultdict(dict)
    names: Dict[str, str] = {}
    known = bool(room.contracts)
    for i in room.invoices:
        if i.credits or not i.period_start or not i.period_end:
            continue
        if known and i.contract_id not in recurring:
            continue
        if recon.credited.get(i.invoice_id, ZERO) >= i.gross:
            continue
        rate = annual_rate(i)
        if rate is None:
            continue
        monthly = rate / 12 * room.rate(i.currency)
        k = key(i.customer)
        names.setdefault(k, i.customer)
        for m in span:
            if i.period_start <= m <= i.period_end:
                rows[k][m] = rows[k].get(m, ZERO) + monthly
    return Cube(span, dict(rows), names)


@dataclass
class Retention:
    start: date
    end: date
    opening: Decimal
    nrr: Optional[Decimal]
    grr: Optional[Decimal]
    logo: Optional[Decimal]
    nrr_survivors: Optional[Decimal]      # wrong: ignores customers who left
    nrr_with_new: Optional[Decimal]       # wrong: counts new customers as expansion
    lost: List[Tuple[str, Decimal]]       # customer, annual value lost
    customers: int


def retention(cube: Cube, end: Optional[date] = None, window: int = 12) -> Optional[Retention]:
    end = end or cube.months[-1]
    start = month_end(add_months(date(end.year, end.month, 1), -window))
    if start not in cube.months:
        return None
    base = {k: r[start] for k, r in cube.rows.items() if r.get(start, ZERO) > ZERO}
    if not base:
        return None
    now = {k: cube.rows[k].get(end, ZERO) for k in base}
    opening = sum(base.values(), ZERO)
    stayed = {k for k in base if now[k] > ZERO}
    return Retention(
        start, end, opening * 12,
        nrr=_pct(sum(now.values(), ZERO), opening),
        grr=_pct(sum((min(now[k], base[k]) for k in base), ZERO), opening),
        logo=_pct(Decimal(len(stayed)), Decimal(len(base))),
        nrr_survivors=_pct(sum((now[k] for k in stayed), ZERO), sum((base[k] for k in stayed), ZERO)),
        nrr_with_new=_pct(cube.total(end), opening),
        lost=sorted(((cube.names[k], cents(base[k] * 12)) for k in base if k not in stayed),
                    key=lambda p: -p[1]),
        customers=len(base),
    )


def cohorts(cube: Cube) -> List[dict]:
    """Quarterly cohorts: revenue kept, as a share of the first month, every 3 months."""
    first: Dict[str, date] = {}
    for k, r in cube.rows.items():
        live = [m for m in cube.months if r.get(m, ZERO) > ZERO]
        if live and live[0] != cube.months[0]:     # joined before the window: age unknown
            first[k] = live[0]
    groups: Dict[Tuple[int, int], List[str]] = defaultdict(list)
    for k, m in first.items():
        groups[(m.year, (m.month - 1) // 3 + 1)].append(k)
    out = []
    for (y, q), ks in sorted(groups.items()):
        points = []
        for age in range(0, 25, 3):
            base = kept = ZERO
            complete = True
            for k in ks:
                then = month_end(add_months(date(first[k].year, first[k].month, 1), age))
                if then > cube.months[-1]:
                    complete = False
                    break
                base += cube.rows[k][first[k]]
                kept += cube.rows[k].get(then, ZERO)
            if not complete:
                break
            points.append(_pct(kept, base))
        out.append({"cohort": f"{y} Q{q}", "customers": len(ks), "kept": points})
    return out


@dataclass
class Cash:
    balance: Optional[Decimal]
    months: List[Tuple[date, Decimal]]           # month end, net operating cash flow
    burn: Optional[Decimal]                      # average of the last 3 months, positive = burning
    runway: Optional[Decimal]                    # months
    financing: Decimal                           # money in that is not from customers


def cash_position(room: DataRoom) -> Cash:
    flows: Dict[date, Decimal] = defaultdict(lambda: ZERO)
    financing = ZERO
    for b in room.bank:
        amt = b.amount * room.rate(b.currency)
        if b.category.lower() in ("financing", "grant", "transfer"):
            financing += amt
            continue
        flows[month_end(b.day)] += amt
    months = sorted(m for m in flows if m <= month_end(room.as_of))
    balance = None
    if room.opening_cash is not None:
        balance = cents(room.opening_cash + sum(
            (b.amount * room.rate(b.currency) for b in room.bank if b.day <= room.as_of), ZERO))
    last = months[-3:]
    burn = cents(-sum((flows[m] for m in last), ZERO) / 3) if len(last) == 3 else None
    runway = None
    if balance is not None and burn is not None and burn > ZERO:
        runway = (balance / burn).quantize(Decimal("0.1"))
    return Cash(balance, [(m, cents(flows[m])) for m in months], burn, runway, cents(financing))


@dataclass
class Margin:
    revenue: Decimal
    as_booked: Optional[Decimal]
    recomputed: Optional[Decimal]
    moved: List[Tuple[str, Decimal]]             # label, amount booked outside cost of revenue


def gross_margin(room: DataRoom, window: int = 12) -> Optional[Margin]:
    if not room.costs:
        return None
    since = add_months(date(room.as_of.year, room.as_of.month, 1), -(window - 1))
    revenue = ZERO
    voided = {i.credits for i in room.invoices if i.credits}
    for i in room.invoices:
        if i.credits or i.invoice_id in voided or not i.period_start or not i.period_end:
            continue
        days = (i.period_end - i.period_start).days + 1
        lo, hi = max(i.period_start, since), min(i.period_end, room.as_of)
        if hi >= lo:
            revenue += i.net * room.rate(i.currency) * ((hi - lo).days + 1) / days
    cogs = ZERO
    moved: Dict[str, Decimal] = defaultdict(lambda: ZERO)
    for c in room.costs:
        if not since <= c.month <= room.as_of:
            continue
        if c.category == "cogs":
            cogs += c.amount
        elif any(w in c.label.lower() for w in DELIVERY_WORDS):
            moved[c.label] += c.amount
    extra = sum(moved.values(), ZERO)
    if revenue <= ZERO:
        return None
    return Margin(cents(revenue), _pct(revenue - cogs, revenue), _pct(revenue - cogs - extra, revenue),
                  sorted(((k, cents(v)) for k, v in moved.items()), key=lambda p: -p[1]))


@dataclass
class Check:
    """One claim against the records."""
    claim_id: str
    metric: str
    label: str
    claimed: Decimal
    found: Optional[Decimal]
    unit: str
    verdict: str                 # matches | overstated | understated | no_records
    quote: str
    source: str
    explains: str = ""           # the looser definition that reproduces the claim
    basis: str = ""              # how `found` was worked out


LABELS = {
    "arr": "ARR", "nrr": "Net revenue retention", "grr": "Gross revenue retention",
    "logo_retention": "Customer retention", "gross_margin": "Gross margin",
    "runway_months": "Runway", "cash": "Cash in bank", "monthly_burn": "Monthly burn",
    "customers": "Paying customers", "top_customer_share": "Largest customer",
    "arr_growth": "ARR growth, 12 months",
}
LOWER_IS_BETTER = {"monthly_burn", "top_customer_share"}


@dataclass
class Metrics:
    cube: Cube
    retention: Optional[Retention]
    cohorts: List[dict]
    cash: Cash
    margin: Optional[Margin]
    top_customer: Optional[Tuple[str, Decimal]]
    growth: Optional[Decimal]
    checks: List[Check] = field(default_factory=list)


def _close(a: Decimal, b: Decimal, unit: str) -> bool:
    if unit in ("percent", "months"):
        return abs(a - b) <= Decimal("1.0")
    if unit == "count":
        return a == b
    return abs(a - b) <= max(abs(b) * Decimal("0.01"), Decimal(1))


def compute(room: DataRoom, recon: Optional[Reconciliation] = None, ladder=None) -> Metrics:
    recon = recon or reconcile(room)
    ladder = ladder or build_ladder(room, recon)
    cube = build_cube(room, recon)
    ret = retention(cube)
    cash = cash_position(room)
    margin = gross_margin(room)
    paying = [l for l in ladder.customers if l.paid > ZERO]
    top = max(paying, key=lambda l: l.paid, default=None)
    top_share = (top.customer, _pct(top.paid, ladder.paid)) if top and ladder.paid > ZERO else None
    growth = None
    if len(cube.months) >= 13 and cube.total(cube.months[-13]) > ZERO:
        growth = _pct(cube.total(cube.months[-1]) - cube.total(cube.months[-13]), cube.total(cube.months[-13]))
    m = Metrics(cube, ret, cohorts(cube), cash, margin, top_share, growth)

    # metric -> (value, how, {looser definition: value})
    found: Dict[str, Tuple[Optional[Decimal], str, Dict[str, Optional[Decimal]]]] = {
        "arr": (ladder.paid, "live contracts, invoiced for the current period and paid", {
            "contracted ARR, including customers who haven't started": ladder.rung("contracted"),
            "live contracts, whether or not they are invoiced": ladder.rung("live"),
            "invoiced ARR, whether or not it was paid": ladder.rung("billed"),
            "the best single month of invoices, times twelve":
                cents(max((cube.total(x) for x in cube.months), default=ZERO) * 12)}),
        "nrr": (ret.nrr if ret else None, "customers from 12 months ago, including those who left", {
            "only the customers who stayed": ret.nrr_survivors if ret else None,
            "new customers counted as expansion": ret.nrr_with_new if ret else None}),
        "grr": (ret.grr if ret else None, "customers from 12 months ago, expansion ignored", {
            "net retention, which includes expansion": ret.nrr if ret else None,
            "the share of customers kept, not revenue": ret.logo if ret else None}),
        "logo_retention": (ret.logo if ret else None, "customers from 12 months ago still invoiced", {}),
        "gross_margin": (margin.recomputed if margin else None,
                         "all delivery costs counted, wherever they were booked", {
            "hosting, model or support costs left out of cost of revenue": margin.as_booked if margin else None}),
        "runway_months": (cash.runway, "bank balance over the last three months' average burn", {
            "burn averaged over the last twelve months": _runway_over(cash, 12),
            "burn averaged over the last six months": _runway_over(cash, 6)}),
        "cash": (cash.balance, "bank balance at the reporting date", {}),
        "monthly_burn": (cash.burn, "average of the last three months, from the bank", {
            "burn averaged over the last twelve months": _burn_over(cash, 12)}),
        "customers": (Decimal(len(paying)), "customers with paid, live contracts", {
            "every customer in the ARR schedule": Decimal(len([l for l in ladder.customers if l.claimed > ZERO])),
            "every customer ever invoiced": Decimal(len({key(i.customer) for i in room.invoices}))}),
        "top_customer_share": (top_share[1] if top_share else None, "share of paid ARR", {}),
        "arr_growth": (growth, "invoiced recurring run-rate against 12 months earlier", {}),
    }
    for c in room.claims:
        if c.metric not in found:
            continue
        value, basis, looser = found[c.metric]
        if value is None:
            verdict = "no_records"
        elif _close(c.value, value, c.unit):
            verdict = "matches"
        else:
            better = c.value < value if c.metric in LOWER_IS_BETTER else c.value > value
            verdict = "overstated" if better else "understated"
        why = ""
        if verdict == "overstated":
            why = next((name for name, v in looser.items() if v is not None and _close(c.value, v, c.unit)), "")
        m.checks.append(Check(c.claim_id, c.metric, LABELS[c.metric], c.value, value, c.unit,
                              verdict, c.quote, c.source, why, basis))
    return m


def _burn_over(cash: Cash, n: int) -> Optional[Decimal]:
    last = cash.months[-n:]
    if len(last) < n:
        return None
    return cents(-sum((v for _, v in last), ZERO) / n)


def _runway_over(cash: Cash, n: int) -> Optional[Decimal]:
    b = _burn_over(cash, n)
    if b is None or b <= ZERO or cash.balance is None:
        return None
    return (cash.balance / b).quantize(Decimal("0.1"))
