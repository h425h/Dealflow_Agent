"""Things a person should look at, ranked, each with its evidence and the question
to ask the founder. A finding never says why something happened: the records show
that two numbers differ, and only the founder can say whether that was a mistake."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Dict, List

from .arr import REASONS, Ladder
from .metrics import Metrics
from .model import DataRoom
from .money import ZERO, cents
from .names import best_match
from .recon import Reconciliation

SEVERITY = ("high", "medium", "low")

ASK = {
    "deck_gap": "Your deck shows more ARR than your customer schedule adds up to. What makes up the difference?",
    "no_contract": "Could you share the signed contracts for {who}?",
    "over_contract": "The schedule lists {who} above the contract value. Is there an amendment we haven't seen?",
    "unsigned": "Are {who} signed? If so, could you share the executed copies?",
    "churned": "Our copies show {who} ended before the reporting date. Were they renewed?",
    "one_off": "Which part of {who} recurs each year, and which part is one-off work?",
    "pilot": "What do {who} need to see before they convert, and when is that decision due?",
    "not_live": "When do {who} go live, and when is the first invoice due?",
    "opt_out": "Do you expect {who} to stay past their opt-out date? What have they said?",
    "ramp": "Which price are {who} paying today, and what has to happen before the next step?",
    "usage_peak": "Usage at {who} has come down from its peak. What changed?",
    "unbilled": "Why is there no current invoice for {who}?",
    "underbilled": "{who} are invoiced below the contract rate. Is there a discount or a credit arrangement?",
    "credited": "What led to the credit notes for {who}?",
    "overdue": "What is the status of the overdue invoices for {who}?",
    "not_yet_due": "Could you confirm when the first payment from {who} lands?",
}


@dataclass
class Finding:
    code: str
    severity: str
    title: str
    detail: str
    ask: str
    amount: Decimal = ZERO
    customers: List[str] = field(default_factory=list)
    evidence: List[str] = field(default_factory=list)


def _names(names: List[str], most: int = 3) -> str:
    names = list(dict.fromkeys(names))
    if len(names) > most:
        return ", ".join(names[:most]) + f" and {len(names) - most} more"
    if len(names) > 1:
        return ", ".join(names[:-1]) + " and " + names[-1]
    return names[0] if names else ""


def circular_cash(room: DataRoom, recon: Reconciliation) -> List[Finding]:
    """Money that went out to a customer around the time it came in."""
    customers = sorted({i.customer for i in room.invoices})
    paid_in: Dict[str, List] = defaultdict(list)
    by_id = {i.invoice_id: i for i in room.invoices}
    for a in recon.allocations:
        paid_in[by_id[a.invoice_id].customer].append(a)
    out = []
    sent: Dict[str, List] = defaultdict(list)
    for b in room.bank:
        if b.amount < ZERO and b.category.lower() not in ("payroll", "tax", "financing"):
            who, _ = best_match(b.description, customers, threshold=0.75)
            if who:
                sent[who].append(b)
    for who, lines in sorted(sent.items()):
        near = [(b, a) for b in lines for a in paid_in[who]
                if abs(b.day - a.receipt.day) <= timedelta(days=60)]
        if not near:
            continue
        rows = {b.source: b for b, _ in near}
        back = {a.receipt.source: a.receipt for _, a in near}
        total_out = -sum((b.amount for b in rows.values()), ZERO)
        total_in = sum((r.amount for r in back.values()), ZERO)
        if total_out < total_in * Decimal("0.25"):
            continue
        out.append(Finding(
            "circular_cash", "high", f"Money went out to {who} as well as in",
            f"{room.currency} {total_out:,.0f} was paid to {who} within 60 days of "
            f"{room.currency} {total_in:,.0f} coming in. It may be an ordinary supplier relationship. "
            "Until that is clear, its revenue is not independent evidence of demand.",
            f"What did you buy from {who}, and would they be a customer without that arrangement?",
            total_out, [who], [str(s) for s in sorted(rows, key=str)] + [str(s) for s in sorted(back, key=str)]))
    return out


def find(room: DataRoom, recon: Reconciliation, ladder: Ladder, metrics: Metrics) -> List[Finding]:
    out: List[Finding] = []
    cur = room.currency
    base = ladder.claimed or Decimal(1)

    for reason, amount, drops in ladder.by_reason():
        _, label, meaning = REASONS[reason]
        share = amount / base
        severity = "high" if share >= Decimal("0.05") else "medium" if share >= Decimal("0.015") else "low"
        if reason == "not_yet_due":
            severity = "low"
        who = [d.customer for d in drops if d.customer != "(whole company)"]
        out.append(Finding(
            reason, severity, f"{label}: {cur} {amount:,.0f}",
            f"{meaning} {drops[0].detail}." if len(drops) == 1 else
            f"{meaning} {len(set(who))} customers, led by {_names(who)}.",
            ASK[reason].format(who=_names(who)), amount, list(dict.fromkeys(who)),
            list(dict.fromkeys(e for d in drops for e in d.evidence))))

    for c in metrics.checks:
        if c.metric == "arr" or c.verdict != "overstated":
            continue
        unit = {"percent": "%", "months": " months", "count": ""}.get(c.unit, "")
        pre = f"{cur} " if c.unit == "money" else ""
        gap = abs(c.claimed - c.found)
        big = gap >= (10 if c.unit == "percent" else 6 if c.unit == "months" else abs(c.found) * Decimal("0.15"))
        why = f" The claimed figure matches a looser definition: {c.explains}." if c.explains else \
              " We could not reproduce the claimed figure with any common definition."
        out.append(Finding(
            f"claim_{c.metric}", "high" if big else "medium",
            f"{c.label}: {pre}{c.claimed:,}{unit} claimed, {pre}{c.found:,}{unit} in the records",
            f"Worked out from {c.basis}.{why}",
            f"How do you calculate {c.label if c.label[1].isupper() else c.label.lower()}? "
            f"We get {pre}{c.found:,}{unit} from {c.basis}.",
            evidence=[c.source]))

    if metrics.top_customer and metrics.top_customer[1] >= 25:
        who, share = metrics.top_customer
        out.append(Finding(
            "concentration", "high" if share >= 40 else "medium",
            f"{who} is {share}% of paid ARR",
            "Losing this one customer would change the picture of the company.",
            f"When does {who} renew, and who there would have to say yes?", customers=[who]))

    out += circular_cash(room, recon)

    weak = [l for l in ladder.customers if l.weak_cash]
    if weak:
        amount = sum((l.paid for l in weak), ZERO)
        out.append(Finding(
            "weak_match", "medium" if amount / base >= Decimal("0.03") else "low",
            f"{cur} {amount:,.0f} of paid ARR came from a payer we don't recognise",
            f"The payer name on the bank line did not match {_names([l.customer for l in weak])}. "
            "The amounts fit that customer's invoices and nobody else's.",
            f"Who pays on behalf of {_names([l.customer for l in weak])}?",
            amount, [l.customer for l in weak],
            [str(a.receipt.source) for a in recon.allocations if a.weak]))
    if recon.ambiguous:
        out.append(Finding(
            "ambiguous_payer", "low", f"{len(recon.ambiguous)} receipts could belong to more than one customer",
            "They are not counted as paid until someone picks.",
            "Could you tell us which customer each of these payments came from?",
            cents(sum((b.amount for b in recon.ambiguous), ZERO)),
            evidence=[str(b.source) for b in recon.ambiguous]))
    if recon.unmatched:
        total = cents(sum((b.amount * room.rate(b.currency) for b in recon.unmatched), ZERO))
        big = sorted(recon.unmatched, key=lambda b: -b.amount)
        out.append(Finding(
            "unmatched_receipts", "medium" if total / base >= Decimal("0.02") else "low",
            f"{cur} {total:,.0f} came in that we could not tie to a customer",
            f"{len(recon.unmatched)} receipts, the largest from \"{big[0].description}\". Some may settle invoices "
            "that look unpaid here.",
            "Which customer does each of these payments belong to?", total,
            evidence=[str(b.source) for b in big]))
    if room.issues:
        out.append(Finding("unreadable", "medium", f"{len(room.issues)} rows could not be read",
                           "They are left out of every figure here. " + room.issues[0],
                           "Could you re-export these files?", evidence=room.issues[:20]))
    out.sort(key=lambda f: (SEVERITY.index(f.severity), -f.amount, f.code))
    return out
