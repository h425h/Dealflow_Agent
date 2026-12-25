"""The ARR ladder: from the number on the slide down to the number in the bank.

    claimed  ->  contracted  ->  live  ->  billed  ->  paid

Every dollar that drops out does so once, for one stated reason, against a named
customer and the rows that show it. The bridge is exact by construction:

    claimed + understated - sum(every drop) == paid

`tests/test_arr.py` checks that identity on randomly generated data rooms.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from .model import Contract, DataRoom, Invoice
from .money import ZERO, add_months, cents, month_end
from .names import tokens
from .recon import Reconciliation, reconcile

# reason -> (rung it falls off, short label, what it means)
REASONS: Dict[str, Tuple[str, str, str]] = {
    "deck_gap": ("contracted", "Deck above the company's own schedule",
                 "The deck states more ARR than the customer schedule adds up to."),
    "no_contract": ("contracted", "No contract found",
                    "The customer is in the ARR schedule but has no contract in the data room."),
    "over_contract": ("contracted", "Listed above contract value",
                      "The schedule shows more ARR than the contract is worth per year."),
    "unsigned": ("contracted", "Not signed yet",
                 "The contract has no signature date, or was signed after the reporting date."),
    "churned": ("live", "Ended or cancelled",
                "The contract had already ended or been terminated at the reporting date."),
    "one_off": ("live", "One-off services",
                "Implementation or consulting work. It does not recur."),
    "pilot": ("live", "Pilots",
              "A trial. The customer has not committed to a paid subscription."),
    "not_live": ("live", "Signed, not started",
                 "Signed, but service and billing had not begun. This is contracted ARR (CARR)."),
    "opt_out": ("live", "Can still walk away",
                "The customer has a right to cancel without paying that had not expired."),
    "ramp": ("live", "Future price steps",
             "The schedule uses a later year's price. The customer pays less today."),
    "usage_peak": ("live", "Usage above its recent average",
                   "Usage revenue annualised above the last three months' billing."),
    "unbilled": ("billed", "No current invoice",
                 "The contract is live but no invoice covers the reporting date."),
    "underbilled": ("billed", "Billed below contract",
                    "Invoices run at a lower yearly rate than the contract."),
    "credited": ("billed", "Credited back",
                 "The current invoice was reversed by a credit note."),
    "overdue": ("paid", "Invoiced, overdue",
                "The current invoice is more than 30 days late and unpaid."),
    "not_yet_due": ("paid", "First payment still to come",
                    "Invoiced and not late, but this customer has not paid anything yet."),
}
ORDER = list(REASONS)
RUNGS = ("contracted", "live", "billed", "paid")
# Reasons that are normal in a growing company and say nothing bad about it.
BENIGN = {"not_yet_due"}

ARREARS_GRACE = timedelta(days=35)
LATE_AFTER = timedelta(days=30)
RATE_TOLERANCE = Decimal("0.02")


@dataclass
class Drop:
    reason: str
    customer: str
    amount: Decimal
    detail: str
    contract_id: str = ""
    evidence: List[str] = field(default_factory=list)


@dataclass
class CustomerLine:
    customer: str
    claimed: Decimal
    contracted: Decimal
    live: Decimal
    billed: Decimal
    paid: Decimal
    drops: List[Drop] = field(default_factory=list)
    weak_cash: bool = False


@dataclass
class Ladder:
    as_of: date
    currency: str
    claimed: Decimal
    understated: Decimal
    drops: List[Drop]
    customers: List[CustomerLine]
    has_schedule: bool

    def rung(self, name: str) -> Decimal:
        gone = RUNGS[: RUNGS.index(name) + 1]
        return self.claimed + self.understated - sum(
            (d.amount for d in self.drops if REASONS[d.reason][0] in gone), ZERO)

    @property
    def paid(self) -> Decimal:
        return self.rung("paid")

    def by_reason(self) -> List[Tuple[str, Decimal, List[Drop]]]:
        groups: Dict[str, List[Drop]] = defaultdict(list)
        for d in self.drops:
            groups[d.reason].append(d)
        return [(r, sum((d.amount for d in groups[r]), ZERO),
                 sorted(groups[r], key=lambda d: (-d.amount, d.customer)))
                for r in ORDER if groups.get(r)]


def key(name: str) -> str:
    return " ".join(tokens(name))


def period_months(start: date, end: date) -> Optional[int]:
    for k in (1, 3, 6, 12, 2, 4, 24, 36, 5, 7, 8, 9, 10, 11, 18):
        if add_months(start, k) - timedelta(days=1) == end:
            return k
    if start.day == 1 and end == month_end(end):
        return (end.year - start.year) * 12 + end.month - start.month + 1
    return None


def annual_rate(inv: Invoice) -> Optional[Decimal]:
    """What an invoice is worth per year, from the service period it covers."""
    if not inv.period_start or not inv.period_end or inv.period_end < inv.period_start:
        return None
    k = period_months(inv.period_start, inv.period_end)
    if k:
        return inv.net * 12 / k
    return inv.net * 365 / ((inv.period_end - inv.period_start).days + 1)


def _money(x: Decimal, currency: str) -> str:
    return f"{currency} {cents(x):,.0f}"


class _Books:
    """Invoices indexed by contract, with the cash already matched to them."""

    def __init__(self, room: DataRoom, recon: Reconciliation):
        self.room, self.recon = room, recon
        only: Dict[str, List[Contract]] = defaultdict(list)
        for c in room.contracts:
            only[key(c.customer)].append(c)
        self.by_contract: Dict[str, List[Invoice]] = defaultdict(list)
        for i in room.invoices:
            if i.credits:
                continue
            cid = i.contract_id
            if not cid and len(only[key(i.customer)]) == 1:
                cid = only[key(i.customer)][0].contract_id
            if cid:
                self.by_contract[cid].append(i)
        for v in self.by_contract.values():
            v.sort(key=lambda i: (i.period_start or i.issued, i.invoice_id))
        self.credit_rows: Dict[str, List[str]] = defaultdict(list)
        for i in room.invoices:
            if i.credits:
                self.credit_rows[i.credits].append(str(i.source))

    def covering(self, contract_id: str, day: date) -> List[Invoice]:
        """Invoices whose service period includes the day; failing that, the latest
        one that ended within the arrears grace period."""
        usable = [i for i in self.by_contract.get(contract_id, []) if i.period_start and i.period_end]
        now = [i for i in usable if i.period_start <= day <= i.period_end]
        if now:
            return now
        recent = [i for i in usable if day - ARREARS_GRACE <= i.period_end < day]
        return recent[-1:]


def _contract_drops(c: Contract, books: _Books, day: date) -> Tuple[Decimal, List[Drop], bool]:
    """Walk one contract down the ladder. Returns (headline, drops, rests on weak cash)."""
    room, recon = books.room, books.recon
    fx = room.rate(c.currency)
    cur = room.currency
    headline = cents(c.annual_value * fx)
    row = [str(c.source)]

    def all_of(reason: str, detail: str, evidence: Optional[List[str]] = None):
        return headline, [Drop(reason, c.customer, headline, detail, c.contract_id, evidence or row)], False

    if c.signed is None or c.signed > day:
        return all_of("unsigned", "No signature date" if c.signed is None else f"Signed {c.signed}")
    if c.terminated and c.terminated <= day:
        return all_of("churned", f"Terminated {c.terminated}")
    if c.end and c.end < day:
        return all_of("churned", f"Ended {c.end} with no renewal in the data room")
    if c.kind == "services":
        return all_of("one_off", "Contract type is services")
    if c.kind == "pilot":
        return all_of("pilot", "Contract type is pilot")
    if c.start is None or c.start > day:
        return all_of("not_live", "No start date" if c.start is None else f"Starts {c.start}")
    if c.opt_out_until and c.opt_out_until > day:
        return all_of("opt_out", f"Can cancel without paying until {c.opt_out_until}")

    drops: List[Drop] = []
    left = headline

    def take(reason: str, amount: Decimal, detail: str, evidence: List[str]) -> None:
        nonlocal left
        amount = min(left, cents(amount))
        if amount > ZERO:
            drops.append(Drop(reason, c.customer, amount, detail, c.contract_id, evidence))
            left -= amount

    invoices = books.by_contract.get(c.contract_id, [])

    if c.kind == "usage":
        # Last three complete months of billing, annualised.
        stop = day if day == month_end(day) else month_end(add_months(day, -1))
        since = add_months(date(stop.year, stop.month, 1), -2)
        recent = [i for i in invoices if i.period_start and i.period_end
                  and i.period_start >= since and i.period_end <= stop]
        if recent:
            run = cents(sum((i.net for i in recent), ZERO) * 4 * fx)
            if left > run * (1 + RATE_TOLERANCE):
                take("usage_peak", left - run,
                     f"Last three months annualise to {_money(run, cur)}, not {_money(headline, cur)}",
                     row + [str(i.source) for i in recent])
        else:
            take("unbilled", left, "No usage billed in the last three months", row)
            return headline, drops, False
    elif c.current_annual_value is not None:
        now = cents(c.current_annual_value * fx)
        if now < left:
            take("ramp", left - now, f"Pays {_money(now, cur)} a year today; {_money(headline, cur)} is a later step", row)

    cover = books.covering(c.contract_id, day)
    if not cover:
        last = max((i.period_end for i in invoices if i.period_end), default=None)
        take("unbilled", left, f"Last invoice covers up to {last}" if last else "No invoice in the data room", row)
        return headline, drops, False
    cover_rows = [str(i.source) for i in cover]

    credited = [i for i in cover if recon.credited.get(i.invoice_id, ZERO) > ZERO]
    if credited:
        gross = sum((i.gross for i in cover), ZERO)
        back = sum((min(i.gross, recon.credited[i.invoice_id]) for i in credited), ZERO)
        if gross > ZERO:
            take("credited", left * back / gross,
                 "Credit note against " + ", ".join(i.invoice_id for i in credited),
                 cover_rows + [r for i in credited for r in books.credit_rows[i.invoice_id]])

    if c.kind != "usage" and left > ZERO and not credited:
        rates = [annual_rate(i) for i in cover]
        billed = cents(sum((r for r in rates if r is not None), ZERO) * fx)
        if billed and billed < left * (1 - RATE_TOLERANCE):
            take("underbilled", left - billed, f"Billed at {_money(billed, cur)} a year", row + cover_rows)

    weak = False
    unpaid = [i for i in cover if not recon.settled.get(i.invoice_id)
              and recon.credited.get(i.invoice_id, ZERO) < i.gross]
    if left > ZERO and unpaid:
        earlier_paid = any(recon.settled.get(i.invoice_id) for i in invoices if i not in unpaid)
        gross = sum((i.gross - recon.credited.get(i.invoice_id, ZERO) for i in cover), ZERO)
        for i in unpaid:
            owed = i.gross - recon.credited.get(i.invoice_id, ZERO) - recon.paid.get(i.invoice_id, ZERO)
            share = owed / gross if gross > ZERO else ZERO
            days = (day - i.due).days
            if day - i.due > LATE_AFTER:
                take("overdue", left * share if len(unpaid) == 1 else headline * share,
                     f"{i.invoice_id} was due {i.due}, {days} days before the reporting date", [str(i.source)])
            elif not earlier_paid:
                state = f"due {i.due}"
                take("not_yet_due", left * share if len(unpaid) == 1 else headline * share,
                     f"{i.invoice_id} {state}; no earlier payment from this customer", [str(i.source)])
    if left > ZERO:
        rules = [a.rule for i in cover for a in recon.for_invoice(i.invoice_id)]
        weak = bool(rules) and all(r in ("amount_only", "payer_pattern") for r in rules)
    return headline, drops, weak


def _superseded(c: Contract, siblings: List[Contract], day: date) -> bool:
    """An ended contract that the same customer replaced is history, not churn."""
    ended = c.terminated or c.end
    if not ended or ended >= day:
        return False
    return any(o is not c and o.start and o.start <= day and (o.end is None or o.end >= day)
               and o.start >= ended - timedelta(days=62) for o in siblings)


def build_ladder(room: DataRoom, recon: Optional[Reconciliation] = None) -> Ladder:
    recon = recon or reconcile(room)
    books = _Books(room, recon)
    day = room.as_of

    contracts: Dict[str, List[Contract]] = defaultdict(list)
    names: Dict[str, str] = {}
    for c in room.contracts:
        contracts[key(c.customer)].append(c)
        names.setdefault(key(c.customer), c.customer)

    scheduled: Dict[str, Decimal] = defaultdict(lambda: ZERO)
    rows: Dict[str, List[str]] = defaultdict(list)
    for s in room.schedule:
        scheduled[key(s.customer)] += cents(s.arr)
        rows[key(s.customer)].append(str(s.source))
        names.setdefault(key(s.customer), s.customer)
    has_schedule = bool(room.schedule)

    lines: List[CustomerLine] = []
    drops: List[Drop] = []
    understated = ZERO
    for k in sorted(set(contracts) | set(scheduled)):
        current = [c for c in contracts.get(k, []) if not _superseded(c, contracts[k], day)]
        found = [_contract_drops(c, books, day) for c in current]
        headline = sum((h for h, _, _ in found), ZERO)
        mine = [d for _, ds, _ in found for d in ds]
        claimed = scheduled.get(k, ZERO) if has_schedule else headline

        if claimed > headline:
            gap = claimed - headline
            reason = "over_contract" if contracts.get(k) else "no_contract"
            detail = (f"Schedule {_money(claimed, room.currency)}, contracts {_money(headline, room.currency)}"
                      if contracts.get(k) else "No contract for this customer in the data room")
            mine.append(Drop(reason, names[k], gap, detail, "", rows[k]))
        elif claimed < headline:
            # The company left something out itself. Cancel the matching drops first,
            # in ladder order, so we never deduct what it never claimed.
            spare = headline - claimed
            for d in sorted(mine, key=lambda d: ORDER.index(d.reason)):
                used = min(spare, d.amount)
                d.amount -= used
                spare -= used
            mine = [d for d in mine if d.amount > ZERO]
            understated += spare
            claimed_plus = claimed + spare
        base = claimed_plus if claimed < headline else claimed
        mine.sort(key=lambda d: ORDER.index(d.reason))
        level = {}
        running = base
        for rung in RUNGS:
            running -= sum((d.amount for d in mine if REASONS[d.reason][0] == rung), ZERO)
            level[rung] = running
        lines.append(CustomerLine(names[k], claimed, drops=mine,
                                  weak_cash=any(w for _, _, w in found) and level["paid"] > ZERO, **level))
        drops.extend(mine)

    schedule_total = sum((l.claimed for l in lines), ZERO)
    stated = room.claim("arr")
    claimed_total = cents(stated.value) if stated else schedule_total
    gap = claimed_total - schedule_total
    if gap > ZERO:
        drops.append(Drop("deck_gap", "(whole company)", gap,
                          f"Deck {_money(claimed_total, room.currency)}, "
                          f"{'schedule' if has_schedule else 'contracts'} {_money(schedule_total, room.currency)}",
                          "", [stated.source] if stated else []))
    elif gap < ZERO:
        understated += -gap
    lines.sort(key=lambda l: (-l.claimed, l.customer))
    return Ladder(day, room.currency, claimed_total, understated, drops, lines, has_schedule)
