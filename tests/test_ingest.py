import json
from datetime import date
from decimal import Decimal as D

import pytest

from tieout.ingest import DataRoomError, load
from tieout.money import add_months, parse_date, parse_money

META = json.dumps({"company": "T", "as_of": "2026-11-30"})
CON = "contract_id,customer,kind,signed,start,annual_value\nC1,Alder,SaaS,2026-01-01,2026-01-01,\"$12,000\"\n"
INV = "Invoice No,Client,Invoice Date,Due Date,Service Start,Service End,Amount (ex GST),GST\nI1,Alder,01/11/2026,01/12/2026,01/11/2026,30/11/2026,1000,100\n"


def test_common_headings_and_day_first_dates_are_understood():
    r = load({"company.json": META, "contracts.csv": CON, "invoices.csv": INV})
    assert r.contracts[0].annual_value == 12000 and r.contracts[0].kind == "subscription"
    assert r.invoices[0].issued == date(2026, 11, 1) and r.invoices[0].gross == 1100
    assert r.invoices[0].contract_id == "C1"          # the customer's only contract


def test_a_bad_row_is_reported_and_skipped():
    r = load({"company.json": META, "contracts.csv": CON + "C2,Cobalt,saas,2026-01-01,2026-01-01,lots\n", "invoices.csv": INV})
    assert len(r.contracts) == 1 and "contracts.csv:3" in r.issues[0] and "lots" in r.issues[0]


@pytest.mark.parametrize("files, words", [
    ({}, "company.json is missing"),
    ({"company.json": "{"}, "not valid JSON"),
    ({"company.json": META}, "contracts.csv and invoices.csv"),
    ({"company.json": META, "contracts.csv": "a,b\n1,2\n", "invoices.csv": INV}, "needs a column for contract_id"),
    ({"company.json": META, "contracts.csv": "", "invoices.csv": INV}, "is empty"),
])
def test_unusable_rooms_say_what_to_fix(files, words):
    with pytest.raises(DataRoomError, match=words):
        load(files)


def test_repeated_invoices_are_counted_once():
    r = load({"company.json": META, "contracts.csv": CON, "invoices.csv": INV + INV.splitlines()[1] + "\n"})
    assert len(r.invoices) == 1 and "repeats invoice I1" in r.issues[0]


@pytest.mark.parametrize("raw, want", [("$1,234.50", "1234.50"), ("(500)", "-500"), ("A$2.4m", "2400000"),
                                       ("AUD 1.2k", "1200"), ("", None), ("-12", "-12")])
def test_amounts(raw, want):
    assert parse_money(raw) == (None if want is None else D(want))


@pytest.mark.parametrize("raw", ["nan", "inf", "twelve", "1.2.3"])
def test_not_amounts(raw):
    with pytest.raises(ValueError):
        parse_money(raw)


def test_dates():
    assert parse_date("03/04/2026") == date(2026, 4, 3)
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    with pytest.raises(ValueError):
        parse_date("2026-13-01")


def test_a_near_twin_with_no_contract_is_not_merged_into_the_one_that_has_one():
    meta = {"company.json": META, "contracts.csv": CON.replace("Alder", "Merino Roofing"), "invoices.csv": INV.replace("Alder", "Merino Roofing")}
    both = load({**meta, "arr_schedule.csv": "customer,arr\nMerino Roofing,12000\nMerino Rooting,9000\n"})
    assert [s.customer for s in both.schedule] == ["Merino Roofing", "Merino Rooting"] and not both.renamed
    typo = load({**meta, "arr_schedule.csv": "customer,arr\nMerino Rooting,12000\n"})
    assert typo.schedule[0].customer == "Merino Roofing" and typo.renamed == {"Merino Rooting": "Merino Roofing"}
