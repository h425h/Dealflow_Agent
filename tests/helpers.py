from datetime import date
from decimal import Decimal as D

from tieout.model import BankLine, Contract, DataRoom, Invoice, ScheduleLine, Source

DAY = date(2026, 11, 30)
_n = [0]


def src(f="x.csv"):
    _n[0] += 1
    return Source(f, _n[0])


def contract(cid="C1", customer="Alder Strata Pty Ltd", value=12000, **kw):
    base = dict(kind="subscription", signed=date(2025, 12, 1), start=date(2026, 1, 1), end=None)
    base.update(kw)
    return Contract(cid, customer, base.pop("kind"), base.pop("signed"), base.pop("start"), base.pop("end"),
                    D(value), src("contracts.csv"), **base)


def invoice(iid="INV-0001", net=1000, customer="Alder Strata Pty Ltd", cid="C1", issued=date(2026, 11, 1),
            due=None, start=None, end=None, tax=None, **kw):
    return Invoice(iid, customer, cid, issued, due or date(2026, 12, 1), start or date(2026, 11, 1),
                   end or date(2026, 11, 30), D(net), D(net) / 10 if tax is None else D(tax), src("invoices.csv"), **kw)


def money_in(amount=1100, text="TRANSFER FROM ALDER STRATA", day=date(2026, 11, 15), **kw):
    return BankLine(day, text, D(amount), src("bank.csv"), **kw)


def room(contracts=(), invoices=(), bank=(), schedule=None, **kw):
    r = DataRoom("Test", DAY, "AUD", contracts=list(contracts), invoices=list(invoices), bank=list(bank), **kw)
    r.schedule = [ScheduleLine(c, D(a), src("arr_schedule.csv")) for c, a in (schedule or [])]
    return r
