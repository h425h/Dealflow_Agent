"""The records a data room contains. Every record remembers the file row it came
from, so any figure can be traced to a line someone can open."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional

KINDS = ("subscription", "usage", "services", "pilot")


@dataclass(frozen=True)
class Source:
    file: str
    row: int              # 1-based, counting the header, so it matches a spreadsheet

    def __str__(self) -> str:
        return f"{self.file}:{self.row}"


@dataclass(frozen=True)
class ScheduleLine:
    """One customer in the company's own ARR schedule."""
    customer: str
    arr: Decimal
    source: Source


@dataclass(frozen=True)
class Contract:
    contract_id: str
    customer: str
    kind: str
    signed: Optional[date]
    start: Optional[date]
    end: Optional[date]
    annual_value: Decimal                       # headline value (final-year rate if it ramps)
    source: Source
    current_annual_value: Optional[Decimal] = None   # what the customer pays per year today
    opt_out_until: Optional[date] = None        # can leave without paying before this date
    terminated: Optional[date] = None
    currency: str = ""


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    customer: str
    contract_id: str
    issued: date
    due: date
    period_start: Optional[date]
    period_end: Optional[date]
    net: Decimal
    tax: Decimal
    source: Source
    credits: str = ""                            # invoice this one reverses, if a credit note
    currency: str = ""

    @property
    def gross(self) -> Decimal:
        return self.net + self.tax


@dataclass(frozen=True)
class BankLine:
    day: date
    description: str
    amount: Decimal                              # positive = money in
    source: Source
    category: str = ""                           # optional, e.g. "financing"
    currency: str = ""


@dataclass(frozen=True)
class CostLine:
    month: date                                  # first of month
    category: str                                # cogs | sales | rnd | ga
    label: str
    amount: Decimal
    source: Source


@dataclass(frozen=True)
class Claim:
    """A number the company states, with the words it used."""
    claim_id: str
    metric: str
    value: Decimal
    unit: str                                    # money | percent | months | multiple | count
    quote: str
    source: str                                  # e.g. "deck p.7"


@dataclass
class DataRoom:
    company: str
    as_of: date
    currency: str
    claims: List[Claim] = field(default_factory=list)
    schedule: List[ScheduleLine] = field(default_factory=list)
    contracts: List[Contract] = field(default_factory=list)
    invoices: List[Invoice] = field(default_factory=list)
    bank: List[BankLine] = field(default_factory=list)
    costs: List[CostLine] = field(default_factory=list)
    opening_cash: Optional[Decimal] = None
    fx: Dict[str, Decimal] = field(default_factory=dict)   # currency -> reporting currency
    round: Dict[str, str] = field(default_factory=dict)
    deck_pages: List[str] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)        # rows that could not be read
    renamed: Dict[str, str] = field(default_factory=dict)  # spelling found -> contract name used
    synthetic: bool = False

    def rate(self, currency: str) -> Decimal:
        c = (currency or self.currency).upper()
        if c == self.currency.upper():
            return Decimal(1)
        if c not in self.fx:
            raise ValueError(f"no exchange rate for {c}; add it to company.json under 'fx'")
        return self.fx[c]

    def claim(self, metric: str) -> Optional[Claim]:
        return next((c for c in self.claims if c.metric == metric), None)
