"""Make data rooms with known mistakes in them.

This module knows nothing about the engine: it writes records and, separately, writes
down what it did wrong and what that was worth. `bench/run.py` compares the two.

It also adds things that look like trouble and are not (batched payments, bank fees,
chopped-off names, renewals, foreign customers), because a tool that cries wolf gets
switched off.
"""
from __future__ import annotations

import csv
import io
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional

FIRST = ("Alder Banksia Cinder Dunlop Ember Fennel Garnet Hollis Ironbark Jarrah Kestrel Larkspur Merino "
         "Northcote Orana Pinnacle Quarry Redgum Saltbush Tamar Umber Verity Wattle Yarra Zephyr Brolga "
         "Cobalt Drover Estuary Foundry Gully Harrow Inlet Juniper Koala Lattice Mangrove Nullarbor Opal "
         "Paddock Quill Rosella Sable Trellis Upland Vesper Whitlam Xanthe Yabby Zircon").split()
SECOND = ("Logistics Strata Dental Plumbing Freight Property Foods Electrical Interiors Aviation Roofing "
          "Cabinets Nurseries Physio Brewing Marine Surveying Joinery Pathology Glazing").split()
SUFFIX = ["Pty Ltd", "Ltd", "Group", "Holdings Pty Ltd", ""]

FAULTS = ("pilot", "not_live", "churned", "one_off", "opt_out", "ramp", "usage_peak", "unbilled", "underbilled",
          "credited", "overdue", "no_contract", "over_contract", "unsigned", "deck_gap", "circular_cash")


def shift(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    return date(y, m + 1, min(d.day, 28) if d.day > 28 else d.day)


@dataclass
class Truth:
    paid: float = 0.0
    claimed: float = 0.0
    drops: List[Dict] = field(default_factory=list)      # reason, customer, amount
    circular: List[str] = field(default_factory=list)


@dataclass
class Case:
    name: str
    files: Dict[str, str]
    truth: Truth


def _csv(rows: List[dict], cols: List[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


class Builder:
    def __init__(self, seed: int, as_of: date = date(2026, 11, 30)):
        self.r = random.Random(seed)
        self.as_of = as_of
        self.contracts: List[dict] = []
        self.invoices: List[dict] = []
        self.bank: List[dict] = []
        self.schedule: List[dict] = []
        self.truth = Truth()
        self.deck_extra = 0.0
        self._n = 0
        names = [f"{a} {b}" for a in FIRST for b in SECOND]
        self.r.shuffle(names)
        # Distinct first words, so two customers are never confusable by accident.
        seen, self.names = set(), []
        for n in names:
            if n.split()[0] not in seen:
                seen.add(n.split()[0])
                self.names.append(n)

    # -- pieces ---------------------------------------------------------------
    def new_name(self) -> str:
        return (self.names.pop() + " " + self.r.choice(SUFFIX)).strip()

    def next_id(self, prefix: str) -> str:
        self._n += 1
        return f"{prefix}-{1000 + self._n}"

    def value(self) -> int:
        return self.r.choice([12, 18, 24, 30, 36, 48, 60, 72, 96, 120]) * 1000

    def contract(self, customer: str, value: float, start: date, kind: str = "subscription", **extra) -> str:
        cid = self.next_id("C")
        row = dict(contract_id=cid, customer=customer, kind=kind,
                   signed=(start - timedelta(days=self.r.randint(5, 40))).isoformat(), start=start.isoformat(),
                   end="", annual_value=value, current_annual_value="", opt_out_until="", terminated="", currency="")
        row.update(extra)
        self.contracts.append(row)
        return cid

    def invoice(self, customer: str, cid: str, issued: date, months: int, net: float, **extra) -> dict:
        end = shift(issued, months) - timedelta(days=1)
        row = dict(invoice_id=self.next_id("INV"), customer=customer, contract_id=cid, issued=issued.isoformat(),
                   due=(issued + timedelta(days=30)).isoformat(), period_start=issued.isoformat(),
                   period_end=end.isoformat(), net=round(net, 2), tax=round(net * 0.1, 2), credits="", currency="")
        row.update(extra)
        self.invoices.append(row)
        return row

    def describe(self, customer: str, style: str, inv: Optional[dict] = None) -> str:
        name = customer.upper().replace(" PTY LTD", "").replace(" LTD", "")
        if style == "ref" and inv:
            return f"DIRECT CREDIT {name[:18]} {inv['invoice_id']}"
        if style == "cut":
            words = name.split()
            return f"OSKO PAYMENT {words[0]} {words[1][:max(4, len(words[1]) - 2)]}"
        return f"TRANSFER FROM {name}"

    def pay(self, customer: str, invs: List[dict], day: date, style: str = "name", short: float = 0.0) -> None:
        if day > self.as_of:
            return
        total = round(sum(i["net"] + i["tax"] for i in invs) - short, 2)
        self.bank.append(dict(date=day.isoformat(), description=self.describe(customer, style, invs[0]),
                              amount=total, category="", currency=invs[0]["currency"]))

    def bill(self, customer: str, cid: str, value: float, start: date, every: int, stop: Optional[date] = None,
             pay: bool = True, currency: str = "", unpaid_from: Optional[date] = None) -> List[dict]:
        """Invoice on schedule and pay a sensible number of days later."""
        d, made, batch = start, [], []
        style = self.r.choice(["name", "name", "ref", "cut"])
        merge = every <= 3 and self.r.random() < 0.2            # some customers pay two at once
        fee = 12.5 if currency else 0.0
        while d <= (stop or self.as_of):
            inv = self.invoice(customer, cid, d, every, value * every / 12, currency=currency)
            made.append(inv)
            if pay and not (unpaid_from and d >= unpaid_from):
                if merge:
                    batch.append(inv)
                    if len(batch) == 2:
                        self.pay(customer, batch, d + timedelta(days=self.r.randint(5, 20)), "name")
                        batch = []
                else:
                    self.pay(customer, [inv], d + timedelta(days=self.r.randint(3, 38)), style, fee)
            d = shift(d, every)
        if batch:                                                 # odd one out is paid alone
            self.pay(customer, batch, date.fromisoformat(batch[0]["issued"]) + timedelta(days=12), "name")
        return made

    def start_date(self, lo: int = 5, hi: int = 23) -> date:
        return shift(date(self.as_of.year, self.as_of.month, 1), -self.r.randint(lo, hi))

    def claim(self, customer: str, arr: float) -> None:
        self.schedule.append(dict(customer=customer, arr=round(arr, 2)))
        self.truth.claimed += arr

    def good(self, customer: Optional[str] = None) -> str:
        c = customer or self.new_name()
        v, s, every = self.value(), self.start_date(), self.r.choice([1, 1, 3, 12])
        roll = self.r.random()
        if roll < 0.12:                                           # renewed at a higher price
            s = shift(date(self.as_of.year, self.as_of.month, 1), -22)
            mid = shift(s, 12)
            old = self.contract(c, v, s, end=(mid - timedelta(days=1)).isoformat())
            self.bill(c, old, v, s, every, stop=mid - timedelta(days=1))
            v = round(v * 1.2)
            self.bill(c, self.contract(c, v, mid), v, mid, every)
            self.claim(c, v)
        elif roll < 0.22:                                         # pays in US dollars
            self.bill(c, self.contract(c, v, s, currency="USD"), v, s, every, currency="USD")
            v = v * 1.5
            self.claim(c, v)
        else:
            self.bill(c, self.contract(c, v, s), v, s, every)
            self.claim(c, v)
        self.truth.paid += v
        return c

    # -- mistakes -------------------------------------------------------------
    def drop(self, reason: str, customer: str, amount: float) -> None:
        self.truth.drops.append(dict(reason=reason, customer=customer, amount=round(amount, 2)))

    def fault(self, reason: str) -> None:
        c, v, s = self.new_name(), self.value(), self.start_date(8, 20)
        first = date(self.as_of.year, self.as_of.month, 1)
        if reason == "deck_gap":
            self.deck_extra += v
            self.truth.claimed += v
            return self.drop(reason, "(whole company)", v)
        if reason == "circular_cash":
            invs = self.bill(c, self.contract(c, v, s), v, s, 3)
            self.claim(c, v)
            self.truth.paid += v
            self.truth.circular.append(c)
            for b in [b for b in self.bank if b["amount"] > 0 and c.split()[0].upper() in b["description"]][-2:]:
                self.bank.append(dict(date=(date.fromisoformat(b["date"]) + timedelta(days=9)).isoformat(),
                                      description=f"PAYMENT TO {c.upper()}", amount=-round(b["amount"] * 0.8, 2),
                                      category="", currency=""))
            return
        if reason == "no_contract":
            self.claim(c, v)
            return self.drop(reason, c, v)
        if reason == "over_contract":
            extra = round(v * 0.25)
            self.bill(c, self.contract(c, v, s), v, s, 3)
            self.claim(c, v + extra)
            self.truth.paid += v
            return self.drop(reason, c, extra)
        self.claim(c, v)
        if reason == "pilot":
            cid = self.contract(c, v, shift(first, -2), kind="pilot")
            if self.r.random() < 0.5:                             # some pilots pay a little
                inv = self.invoice(c, cid, shift(first, -2), 3, v * 0.05)
                self.pay(c, [inv], shift(first, -1))
        elif reason == "not_live":
            self.contract(c, v, shift(first, self.r.randint(1, 4)), signed=shift(first, -1).isoformat())
        elif reason == "unsigned":
            self.contract(c, v, shift(first, -1), signed="")
        elif reason == "churned":
            left = shift(first, -self.r.randint(1, 4)) - timedelta(days=1)
            self.bill(c, self.contract(c, v, s, terminated=left.isoformat()), v, s, 1, stop=left)
        elif reason == "one_off":
            inv = self.invoice(c, self.contract(c, v, s, kind="services"), s, 1, v)
            self.pay(c, [inv], s + timedelta(days=25))
        elif reason == "opt_out":
            st = shift(first, -2)
            self.bill(c, self.contract(c, v, st, opt_out_until=shift(first, 2).isoformat()), v, st, 1)
        elif reason == "ramp":
            now = round(v * self.r.choice([0.4, 0.5, 0.6]))
            self.bill(c, self.contract(c, v, s, current_annual_value=now), now, s, 3)
            self.truth.paid += now
            return self.drop(reason, c, v - now)
        elif reason == "usage_peak":
            cid = self.contract(c, v, s, kind="usage")
            level, d, last3 = v / 12, s, []
            while d < first:
                recent = d >= shift(first, -2)
                net = round(level * (0.6 if recent else self.r.uniform(0.7, 1.0)), 2)
                inv = self.invoice(c, cid, d, 1, net)
                self.pay(c, [inv], d + timedelta(days=20))
                d = shift(d, 1)
            inv = self.invoice(c, cid, first, 1, round(level * 0.6, 2))
            self.pay(c, [inv], first + timedelta(days=15))
            kept = round(level * 0.6, 2) * 12
            self.truth.paid += kept
            return self.drop(reason, c, v - kept)
        elif reason == "unbilled":
            self.bill(c, self.contract(c, v, s), v, s, 1, stop=shift(first, -4))
        elif reason == "underbilled":
            real = round(v * self.r.choice([0.6, 0.7, 0.8]))
            self.bill(c, self.contract(c, v, s), real, s, 3)
            self.truth.paid += real
            return self.drop(reason, c, v - real)
        elif reason == "credited":
            st = shift(first, -9)
            cid = self.contract(c, v, st)
            inv = self.invoice(c, cid, st, 12, v)
            self.invoices.append(dict(inv, invoice_id=self.next_id("CN"), net=-inv["net"], tax=-inv["tax"],
                                      credits=inv["invoice_id"], issued=shift(st, 2).isoformat()))
        elif reason == "overdue":
            st = shift(first, -4)
            self.bill(c, self.contract(c, v, st), v, st, 12, pay=False)
        else:
            raise ValueError(reason)
        self.drop(reason, c, v)

    # -- output ---------------------------------------------------------------
    def noise(self) -> None:
        """Ordinary outgoings, and money in that is not from customers."""
        first = date(self.as_of.year, self.as_of.month, 1)
        for i in range(24, -1, -1):
            m = shift(first, -i)
            for label, amt in (("PAYROLL RUN", 95000), ("GOOGLE CLOUD EMEA", 8200), ("RENT 12 HUNTER ST", 6400)):
                self.bank.append(dict(date=(m + timedelta(days=14)).isoformat(), description=label,
                                      amount=-round(amt * self.r.uniform(0.95, 1.05), 2), category="", currency=""))
        self.bank.append(dict(date=shift(first, -14).isoformat(), description="SEED ROUND SETTLEMENT",
                              amount=3500000, category="financing", currency=""))
        self.bank.append(dict(date=shift(first, -6).isoformat(), description="ATO RND TAX INCENTIVE",
                              amount=212400.17, category="grant", currency=""))

    def finish(self, name: str) -> Case:
        self.noise()
        self.r.shuffle(self.schedule)
        self.bank.sort(key=lambda b: b["date"])
        total = round(sum(s["arr"] for s in self.schedule) + self.deck_extra, 2)
        meta = {"company": name, "as_of": self.as_of.isoformat(), "currency": "AUD", "synthetic": True,
                "fx": {"USD": "1.5"}, "opening_cash": 900000,
                "claims": [{"id": "arr", "metric": "arr", "value": total, "unit": "money",
                            "quote": f"ARR of ${total:,.0f}", "source": "deck p.6"}]}
        return Case(name, {
            "company.json": json.dumps(meta, indent=1),
            "arr_schedule.csv": _csv(self.schedule, ["customer", "arr"]),
            "contracts.csv": _csv(self.contracts, ["contract_id", "customer", "kind", "signed", "start", "end",
                                                   "annual_value", "current_annual_value", "opt_out_until",
                                                   "terminated", "currency"]),
            "invoices.csv": _csv(self.invoices, ["invoice_id", "customer", "contract_id", "issued", "due",
                                                 "period_start", "period_end", "net", "tax", "credits", "currency"]),
            "bank.csv": _csv(self.bank, ["date", "description", "amount", "category", "currency"]),
        }, self.truth)


def rough_up(b: Builder) -> None:
    """The untidiness real exports have. The right answer does not change; it only
    becomes harder to see."""
    r = b.r
    for i in b.invoices:
        if r.random() < 0.15:
            i["contract_id"] = ""                                  # nobody filled it in
    renamed = {c["customer"]: c["customer"] for c in b.contracts}
    for name in renamed:
        roll = r.random()
        w = name.split()
        if roll < 0.08:
            renamed[name] = w[0] + w[1] + " " + " ".join(w[2:])     # "Alder Strata" -> "AlderStrata"
        elif roll < 0.14 and len(w[1]) > 5:
            renamed[name] = " ".join([w[0], w[1][:3] + w[1][4:]] + w[2:])   # a typo
    for i in b.invoices:
        i["customer"] = renamed.get(i["customer"], i["customer"]).strip()
    payers = sorted({" ".join(x["description"].split()[2:4]) for x in b.bank if x["amount"] > 0 and not x["category"]})
    odd = {p for p in payers if r.random() < 0.08}                  # paid by a parent company
    keep = []
    for x in b.bank:
        who = " ".join(x["description"].split()[2:4])
        if who in odd and x["amount"] > 0:
            x["description"] = "TRANSFER FROM NOMINEE SERVICES " + str(1000 + sum(map(ord, who)) % 9000)
        if x["amount"] > 0 and not x["category"] and r.random() < 0.02:
            continue                                               # landed in another account
        keep.append(x)
    b.bank = keep


def make(seed: int, faults: Optional[List[str]] = None, good: Optional[int] = None, messy: bool = False) -> Case:
    b = Builder(seed)
    if faults is None:
        faults = b.r.sample(FAULTS, b.r.randint(3, 8))
    for _ in range(good if good is not None else b.r.randint(10, 26)):
        b.good()
    for f in faults:
        b.fault(f)
    if messy:
        rough_up(b)
    return b.finish(f"Case {seed}")
