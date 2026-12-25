"""Match bank receipts to invoices.

Rules run from strongest evidence to weakest, and each match records which rule
made it. Nothing is matched on amount alone unless exactly one open invoice fits,
and those matches are labelled weak so a person can check them.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from .model import BankLine, DataRoom, Invoice
from .money import CENT, ZERO, cents
from .names import Payers, payer

EARLY = timedelta(days=10)          # deposits can land before the invoice date
LATE = timedelta(days=400)
MAX_BATCH = 14                      # open invoices considered for a batched payment
FEE_SHARE = Decimal("0.015")
FEE_CAP = Decimal("60")

RULES = {
    "reference": "invoice number on the bank line",
    "exact": "payer name and exact amount",
    "batch": "payer name, one payment covering several invoices",
    "fee": "payer name, short by a bank fee",
    "partial": "payer name, part payment of the oldest open invoice",
    "payer_pattern": "same unknown payer, and every payment fits this one customer's invoices",
    "amount_only": "amount only; the payer name did not match",
}


@dataclass(frozen=True)
class Allocation:
    receipt: BankLine
    invoice_id: str
    amount: Decimal
    rule: str

    @property
    def weak(self) -> bool:
        return self.rule in ("amount_only", "payer_pattern")


@dataclass
class Reconciliation:
    allocations: List[Allocation] = field(default_factory=list)
    unmatched: List[BankLine] = field(default_factory=list)
    ambiguous: List[BankLine] = field(default_factory=list)
    paid: Dict[str, Decimal] = field(default_factory=dict)       # invoice -> cash allocated
    settled: Dict[str, bool] = field(default_factory=dict)       # invoice -> fully paid
    credited: Dict[str, Decimal] = field(default_factory=dict)   # invoice -> credit-note value

    def for_invoice(self, invoice_id: str) -> List[Allocation]:
        return [a for a in self.allocations if a.invoice_id == invoice_id]


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def _batch(invoices: Sequence[Invoice], open_: Dict[str, Decimal], target: Decimal) -> Optional[List[Invoice]]:
    """Smallest set of open invoices summing exactly to target; oldest wins ties."""
    pool = list(invoices)[:MAX_BATCH]
    goal = int(target / CENT)
    values = [int(open_[i.invoice_id] / CENT) for i in pool]
    # sums[s] = shortest index tuple reaching s. Oldest-first order breaks ties.
    sums: Dict[int, tuple] = {0: ()}
    for idx, v in enumerate(values):
        for s, combo in list(sums.items()):
            t = s + v
            if t > goal:
                continue
            candidate = combo + (idx,)
            if t not in sums or len(candidate) < len(sums[t]):
                sums[t] = candidate
    combo = sums.get(goal)
    return [pool[i] for i in combo] if combo and len(combo) > 1 else None


def reconcile(room: DataRoom) -> Reconciliation:
    out = Reconciliation()
    real = [i for i in room.invoices if not i.credits]
    for note in room.invoices:
        if note.credits:
            out.credited[note.credits] = out.credited.get(note.credits, ZERO) + abs(note.gross)

    open_: Dict[str, Decimal] = {
        i.invoice_id: max(ZERO, i.gross - out.credited.get(i.invoice_id, ZERO)) for i in real
    }
    by_id = {i.invoice_id: i for i in real}
    by_ref = {_norm(i.invoice_id): i for i in real if len(_norm(i.invoice_id)) >= 4}
    by_customer: Dict[str, List[Invoice]] = defaultdict(list)
    for i in sorted(real, key=lambda i: (i.issued, i.invoice_id)):
        by_customer[i.customer].append(i)
    paid: Dict[str, Decimal] = defaultdict(lambda: ZERO)

    def allocate(receipt: BankLine, inv: Invoice, amount: Decimal, rule: str) -> None:
        amount = cents(amount)
        out.allocations.append(Allocation(receipt, inv.invoice_id, amount, rule))
        paid[inv.invoice_id] += amount
        open_[inv.invoice_id] = max(ZERO, open_[inv.invoice_id] - amount)

    def eligible(receipt: BankLine, invs: Sequence[Invoice]) -> List[Invoice]:
        return [i for i in invs
                if open_[i.invoice_id] > ZERO
                and (i.currency or room.currency) == (receipt.currency or room.currency)
                and i.issued - EARLY <= receipt.day <= i.issued + LATE]

    receipts = sorted((b for b in room.bank if b.amount > ZERO and b.category.lower() not in
                       ("financing", "grant", "interest", "transfer", "tax")),
                      key=lambda b: (b.day, b.source.row))
    pending: List[BankLine] = []
    lengths = sorted({len(ref) for ref in by_ref})
    who = Payers(by_customer)

    # Pass 1: an invoice number on the bank line settles the question.
    for r in receipts:
        text = _norm(r.description)
        refs = {text[k:k + n] for n in lengths for k in range(len(text) - n + 1)} & by_ref.keys()
        hits = [by_ref[ref] for ref in refs if open_[by_ref[ref].invoice_id] > ZERO
                and not any(o != ref and ref in o for o in refs)]       # INV-1001 is not INV-100
        left = r.amount
        for inv in sorted(hits, key=lambda i: (i.issued, i.invoice_id)):
            take = min(left, open_[inv.invoice_id])
            if take <= ZERO:
                break
            allocate(r, inv, take, "reference")
            left -= take
            if ZERO < open_[inv.invoice_id] <= min(FEE_CAP, inv.gross * FEE_SHARE):
                open_[inv.invoice_id] = ZERO          # short by a bank fee
        if not hits:
            pending.append(r)

    # Pass 2: payer name, then amount.
    leftover: List[BankLine] = []
    for r in pending:
        customer, ambiguous = who.find(r.description)
        if ambiguous:
            out.ambiguous.append(r)
            continue
        if customer is None:
            leftover.append(r)
            continue
        opts = eligible(r, by_customer[customer])
        exact = [i for i in opts if open_[i.invoice_id] == r.amount]
        if exact:
            allocate(r, min(exact, key=lambda i: (abs((r.day - i.due).days), i.invoice_id)), r.amount, "exact")
            continue
        combo = _batch(opts, open_, r.amount)
        if combo:
            for inv in combo:
                allocate(r, inv, open_[inv.invoice_id], "batch")
            continue
        short = [i for i in opts if ZERO < open_[i.invoice_id] - r.amount
                 <= min(FEE_CAP, open_[i.invoice_id] * FEE_SHARE)]
        if short:
            inv = min(short, key=lambda i: (abs((r.day - i.due).days), i.invoice_id))
            allocate(r, inv, r.amount, "fee")
            open_[inv.invoice_id] = ZERO
            continue
        part = [i for i in opts if open_[i.invoice_id] > r.amount]
        if part:
            allocate(r, part[0], r.amount, "partial")
            continue
        leftover.append(r)

    # Pass 3: a payer we don't recognise. A parent company or a nominee often pays for a
    # customer. If every payment from that payer fits one customer's invoices and nobody
    # else's, say so, but label it weak.
    def fits(r: BankLine) -> List[Invoice]:
        return [i for i in eligible(r, real) if ZERO <= open_[i.invoice_id] - r.amount
                <= min(FEE_CAP, open_[i.invoice_id] * FEE_SHARE)]

    groups: Dict[str, List[BankLine]] = defaultdict(list)
    for r in leftover:
        groups[payer(r.description)].append(r)
    for _, rs in sorted(groups.items()):
        shared = None
        for r in rs:
            mine = {i.customer for i in fits(r)}
            shared = mine if shared is None else shared & mine
        only = next(iter(shared)) if shared and len(shared) == 1 else None
        for r in rs:
            opts = [i for i in fits(r) if i.customer == only] if only else fits(r)
            if only and opts or len(opts) == 1:
                inv = min(opts, key=lambda i: (abs((r.day - i.due).days), i.invoice_id))
                allocate(r, inv, r.amount, "payer_pattern" if only and len(rs) > 1 else "amount_only")
                open_[inv.invoice_id] = ZERO
            else:
                out.unmatched.append(r)

    out.paid = dict(paid)
    out.settled = {i: open_[i] == ZERO and paid.get(i, ZERO) > ZERO for i in by_id}
    return out
