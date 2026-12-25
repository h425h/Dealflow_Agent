"""Read a data room. Takes file names and text, so it works from a folder, an upload
or a browser tab. A bad row is reported and skipped; it never becomes a zero."""
from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, Mapping

from .arr import key
from .model import KINDS, BankLine, Claim, Contract, CostLine, DataRoom, Invoice, ScheduleLine, Source
from .money import ZERO, parse_date, parse_money
from .names import link

MAX_BYTES = 20_000_000

# Our name -> other headings we accept. Matching ignores case, spaces and punctuation.
ALIASES: Dict[str, Dict[str, tuple]] = {
    "arr_schedule.csv": {
        "customer": ("customername", "account", "accountname", "client", "company"),
        "arr": ("annualrecurringrevenue", "arrvalue", "currentarr", "annualvalue"),
    },
    "contracts.csv": {
        "contract_id": ("id", "contract", "contractnumber", "contractno", "agreementid"),
        "customer": ("customername", "account", "accountname", "client"),
        "kind": ("type", "contracttype", "revenuetype"),
        "signed": ("signeddate", "signaturedate", "datesigned", "executed"),
        "start": ("startdate", "servicestart", "golive", "commencement"),
        "end": ("enddate", "termend", "expiry", "expirydate"),
        "annual_value": ("acv", "annualvalue", "annualcontractvalue", "arr"),
        "current_annual_value": ("currentacv", "currentvalue", "year1value", "currentprice"),
        "opt_out_until": ("optoutuntil", "optoutdate", "terminationforconvenienceuntil"),
        "terminated": ("terminateddate", "cancelled", "canceled", "cancelleddate", "churndate"),
        "currency": ("ccy",),
    },
    "invoices.csv": {
        "invoice_id": ("id", "invoice", "invoicenumber", "invoiceno", "number"),
        "customer": ("customername", "account", "client", "billto"),
        "contract_id": ("contract", "contractnumber", "agreementid"),
        "issued": ("issuedate", "invoicedate", "date"),
        "due": ("duedate",),
        "period_start": ("servicestart", "periodfrom", "from"),
        "period_end": ("serviceend", "periodto", "to"),
        "net": ("amount", "subtotal", "netamount", "amountextax", "amountexgst"),
        "tax": ("gst", "vat", "taxamount"),
        "credits": ("creditof", "creditsinvoice", "appliesto"),
        "currency": ("ccy",),
    },
    "bank.csv": {
        "date": ("day", "transactiondate", "posted", "valuedate"),
        "description": ("details", "narrative", "memo", "particulars"),
        "amount": ("value", "netamount"),
        "category": ("type", "tag"),
        "currency": ("ccy",),
    },
    "costs.csv": {
        "month": ("period", "date"),
        "category": ("type", "group"),
        "label": ("item", "account", "description", "line"),
        "amount": ("cost", "value"),
    },
}
REQUIRED = {
    "arr_schedule.csv": ("customer", "arr"),
    "contracts.csv": ("contract_id", "customer", "annual_value"),
    "invoices.csv": ("invoice_id", "customer", "issued", "net"),
    "bank.csv": ("date", "description", "amount"),
    "costs.csv": ("month", "category", "label", "amount"),
}
KIND_WORDS = {
    "subscription": ("subscription", "saas", "recurring", "licence", "license", "software", ""),
    "usage": ("usage", "consumption", "metered", "payg"),
    "services": ("services", "service", "oneoff", "implementation", "consulting", "onetime", "setup"),
    "pilot": ("pilot", "trial", "poc", "proofofconcept", "free"),
}


class DataRoomError(ValueError):
    """The data room cannot be read at all. The message says what to change."""


def _squash(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def _rows(name: str, text: str, issues: List[str]):
    if len(text) > MAX_BYTES:
        raise DataRoomError(f"{name} is larger than 20 MB. Export only the last 25 months.")
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    try:
        header = next(reader)
    except StopIteration:
        raise DataRoomError(f"{name} is empty.") from None
    squashed = [_squash(h) for h in header]
    where: Dict[str, int] = {}
    for ours, others in ALIASES[name].items():
        for candidate in (_squash(ours),) + others:
            if candidate in squashed:
                where[ours] = squashed.index(candidate)
                break
    missing = [c for c in REQUIRED[name] if c not in where]
    if missing:
        raise DataRoomError(f"{name} needs a column for {', '.join(missing)}. Found: {', '.join(header)}.")
    for n, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        yield n, {k: (cells[i].strip() if i < len(cells) else "") for k, i in where.items()}


def _collect(name: str, text: str, issues: List[str], build: Callable) -> list:
    out = []
    for n, row in _rows(name, text, issues):
        try:
            out.append(build(row, Source(name, n)))
        except (ValueError, KeyError) as exc:
            issues.append(f"{name}:{n} {exc}")
    return out


def _need(value, what: str):
    if value in (None, ""):
        raise ValueError(f"{what} is blank")
    return value


def _kind(raw: str) -> str:
    s = _squash(raw)
    for kind, words in KIND_WORDS.items():
        if s in words:
            return kind
    raise ValueError(f"contract type {raw!r} is not one of {', '.join(KINDS)}")


def load(files: Mapping[str, str]) -> DataRoom:
    by_name = {Path(k).name.lower(): v for k, v in files.items()}
    if "company.json" not in by_name:
        raise DataRoomError("company.json is missing. It holds the company name, reporting date and claims.")
    try:
        meta = json.loads(by_name["company.json"])
        room = DataRoom(company=meta["company"], as_of=_need(parse_date(meta["as_of"]), "as_of"),
                        currency=meta.get("currency", "AUD").upper())
    except json.JSONDecodeError as exc:
        raise DataRoomError(f"company.json is not valid JSON: {exc}") from None
    except (KeyError, ValueError) as exc:
        raise DataRoomError(f"company.json needs 'company' and 'as_of': {exc}") from None
    room.synthetic = bool(meta.get("synthetic", False))
    room.fx = {k.upper(): parse_money(str(v)) for k, v in meta.get("fx", {}).items()}
    if meta.get("opening_cash") is not None:
        room.opening_cash = parse_money(str(meta["opening_cash"]))
    room.round = {k: str(v) for k, v in meta.get("round", {}).items()}
    for n, c in enumerate(meta.get("claims", []), start=1):
        try:
            room.claims.append(Claim(c.get("id", f"c{n}"), c["metric"],
                                     _need(parse_money(str(c["value"])), "value"),
                                     c.get("unit", "money"), c.get("quote", ""), c.get("source", "")))
        except (KeyError, ValueError) as exc:
            room.issues.append(f"company.json claim {n}: {exc}")
    if "deck.txt" in by_name:
        room.deck_pages = by_name["deck.txt"].split("\f")

    if "contracts.csv" not in by_name or "invoices.csv" not in by_name:
        raise DataRoomError("contracts.csv and invoices.csv are both needed. bank.csv is needed to see what was paid.")

    issues = room.issues
    room.contracts = _collect("contracts.csv", by_name["contracts.csv"], issues, lambda r, s: Contract(
        _need(r["contract_id"], "contract_id"), _need(r["customer"], "customer"), _kind(r.get("kind", "")),
        parse_date(r.get("signed")), parse_date(r.get("start")), parse_date(r.get("end")),
        _need(parse_money(r["annual_value"]), "annual_value"), s,
        parse_money(r.get("current_annual_value")), parse_date(r.get("opt_out_until")),
        parse_date(r.get("terminated")), r.get("currency", "").upper()))
    room.invoices = _collect("invoices.csv", by_name["invoices.csv"], issues, lambda r, s: Invoice(
        _need(r["invoice_id"], "invoice_id"), _need(r["customer"], "customer"), r.get("contract_id", ""),
        _need(parse_date(r["issued"]), "issued"), parse_date(r.get("due")) or parse_date(r["issued"]),
        parse_date(r.get("period_start")), parse_date(r.get("period_end")),
        _need(parse_money(r["net"]), "net"), parse_money(r.get("tax")) or ZERO, s,
        r.get("credits", ""), r.get("currency", "").upper()))
    if "arr_schedule.csv" in by_name:
        room.schedule = _collect("arr_schedule.csv", by_name["arr_schedule.csv"], issues,
                                 lambda r, s: ScheduleLine(_need(r["customer"], "customer"),
                                                           _need(parse_money(r["arr"]), "arr"), s))
    if "bank.csv" in by_name:
        room.bank = _collect("bank.csv", by_name["bank.csv"], issues, lambda r, s: BankLine(
            _need(parse_date(r["date"]), "date"), r["description"],
            _need(parse_money(r["amount"]), "amount"), s, r.get("category", ""), r.get("currency", "").upper()))
    if "costs.csv" in by_name:
        room.costs = _collect("costs.csv", by_name["costs.csv"], issues, lambda r, s: CostLine(
            _first_of_month(r["month"]), _cost_category(r["category"]), r["label"],
            _need(parse_money(r["amount"]), "amount"), s))
    _tidy(room)
    return room


def _first_of_month(raw: str) -> date:
    d = parse_date(raw + "-01" if len(raw.strip()) == 7 else raw)
    return _need(d, "month").replace(day=1)


def _cost_category(raw: str) -> str:
    s = _squash(raw)
    for name, words in {"cogs": ("cogs", "costofrevenue", "costofsales"),
                        "sales": ("sales", "salesandmarketing", "marketing"),
                        "rnd": ("rnd", "rd", "engineering", "product", "researchanddevelopment"),
                        "ga": ("ga", "generalandadministrative", "admin", "overheads")}.items():
        if s in words:
            return name
    raise ValueError(f"cost category {raw!r} is not cogs, sales, rnd or ga")


def _tidy(room: DataRoom) -> None:
    # One spelling per customer: the one on the contract.
    known = {c.customer for c in room.contracts}
    # If a file already uses the contract's spelling, a near miss beside it is someone else.
    # Merging the two could hide a customer who has no contract at all.
    for rows in ("invoices", "schedule"):
        listed = {r.customer for r in getattr(room, rows)}
        present = {key(c) for c in listed}
        same = link(listed, known)
        same = {a: b for a, b in same.items() if key(a) == key(b) or key(b) not in present}
        setattr(room, rows, [replace(r, customer=same.get(r.customer, r.customer)) for r in getattr(room, rows)])
        room.renamed.update({a: b for a, b in same.items() if key(a) != key(b)})
    seen: Dict[str, str] = {}
    unique = []
    for i in room.invoices:
        if i.invoice_id in seen:
            room.issues.append(f"{i.source} repeats invoice {i.invoice_id} from {seen[i.invoice_id]}; ignored")
            continue
        seen[i.invoice_id] = str(i.source)
        unique.append(i)
    ids = set(seen)
    seen_c: Dict[str, str] = {}
    contracts = []
    for c in room.contracts:
        if c.contract_id in seen_c:
            room.issues.append(f"{c.source} repeats contract {c.contract_id} from {seen_c[c.contract_id]}; ignored")
            continue
        seen_c[c.contract_id] = str(c.source)
        contracts.append(c)
    room.contracts = contracts
    # An invoice with no contract number belongs to the customer's contract that was
    # running at the time. If two were, we leave it blank and don't guess.
    mine = defaultdict(list)
    for c in contracts:
        mine[key(c.customer)].append(c)
    fixed = []
    for i in unique:
        if i.credits and i.credits not in ids:
            room.issues.append(f"{i.source} credits invoice {i.credits}, which is not in the file; ignored")
            continue
        if not i.contract_id:
            day = i.period_start or i.issued
            options = mine[key(i.customer)]
            if len(options) > 1:
                options = [c for c in options if (c.start is None or c.start <= day) and (c.end is None or c.end >= day)]
            if len(options) == 1:
                i = replace(i, contract_id=options[0].contract_id)
        fixed.append(i)
    room.invoices = fixed


NAMES = ("company.json", "arr_schedule.csv", "contracts.csv", "invoices.csv", "bank.csv", "costs.csv", "deck.txt")


def load_folder(path) -> DataRoom:
    folder = Path(path)
    if not folder.is_dir():
        raise DataRoomError(f"{folder} is not a folder.")
    files = {p.name: p.read_text(encoding="utf-8-sig") for p in folder.iterdir() if p.name.lower() in NAMES}
    return load(files)
