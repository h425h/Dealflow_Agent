from pathlib import Path

import pytest

from bench.generate import make
from tieout.ingest import load, load_folder
from tieout.memo import compile_memo, default_draft, founder_email
from tieout.quotes import check_claim, numbers_in, split_claims
from tieout.report import analyse

DEMO = Path(__file__).parent.parent / "demo" / "lintel"
FACTS = {"arr.paid": {"value": 1, "text": "AUD 1", "source": "bank"}}


@pytest.mark.parametrize("draft", [
    "Paid ARR is AUD 2,000,000.", "Growth of 40%.", "About two million dollars.", "It doubled.", "Half is pilots.",
    "Roughly twelve customers left.", "Series A in 2026.", "Paid {{arr.paid}} and 3x more"])
def test_typed_figures_are_refused(draft):
    m = compile_memo(draft, FACTS)
    assert not m.ok and m.text == ""


def test_placeholders_are_filled():
    m = compile_memo("The records support {{ arr.paid }}. One customer matters most.", FACTS)
    assert m.ok and m.text == "The records support AUD 1. One customer matters most." and list(m.used) == ["arr.paid"]


@pytest.mark.parametrize("draft, words", [("{{arr.payed}}", "no fact called arr.payed"), ("{{arr.paid}", "malformed"), (" ", "empty")])
def test_mistakes_are_explained(draft, words):
    assert words in " ".join(compile_memo(draft, FACTS).errors)


def test_the_plain_memo_always_compiles():
    for r in [analyse(load_folder(DEMO))] + [analyse(load(make(s, messy=True).files)) for s in range(12)] + \
             [analyse(load(make(3, faults=[]).files))]:
        m = compile_memo(default_draft(r), r["facts"])
        assert m.ok, m.errors
        assert "{{" not in m.text and "didn't" not in founder_email(r).lower().split("records")[0]


def test_question_email_accuses_nobody():
    text = founder_email(analyse(load_folder(DEMO))).lower()
    assert "?" in text and not any(w in text for w in ("mislead", "inflat", "false", "fraud", "wrong", "lie"))


PAGES = ["Lintel", "Traction\n$2.4m ARR\nacross 41 customers", "118% NRR"]


@pytest.mark.parametrize("claim, problem", [
    (dict(metric="arr", value=2400000, quote="$2.4m  ARR", page=2), ""),
    (dict(metric="nrr", value=118, quote="118% NRR", page=3), ""),
    (dict(metric="arr", value=2600000, quote="$2.4m ARR", page=2), "not in the quote"),
    (dict(metric="arr", value=2400000, quote="$2.4m in ARR", page=2), "does not contain"),
    (dict(metric="arr", value=2400000, quote="$2.4m ARR", page=3), "does not contain"),
    (dict(metric="arr", value=2400000, quote="$2.4m ARR", page=9), "no page"),
    (dict(metric="tam", value=1, quote="Lintel", page=1), "not a metric"),
    (dict(metric="arr", value="lots", quote="$2.4m ARR", page=2), "not a number"),
])
def test_a_claim_must_be_in_the_deck(claim, problem):
    got = check_claim(claim, PAGES)
    assert (got == "") if problem == "" else problem in got


def test_numbers_in():
    assert [float(n) for n in numbers_in("A$1.2m, 41 customers and 118%")] == [1200000, 41, 118]


def test_split():
    good, bad = split_claims([dict(metric="nrr", value=118, quote="118% NRR", page=3), dict(metric="nrr", value=1, quote="", page=1)], PAGES)
    assert good[0]["unit"] == "percent" and good[0]["source"] == "deck p.3" and len(bad) == 1
