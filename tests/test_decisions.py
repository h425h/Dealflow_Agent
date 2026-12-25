import json

import pytest

from tieout.decisions import Ledger, LedgerError, calibrate


@pytest.fixture
def book(tmp_path):
    return Ledger(tmp_path / "log.jsonl")


def test_entries_survive_a_reload(book):
    book.decide("Lintel", "pass", "Price", "HM", {"team": 4}, reopen_if=[{"metric": "arr.paid", "at_least": 3e6}])
    p = book.predict("Lintel", "Paid ARR above A$4m", 0.3, "2027-11-30", "HM")
    book.resolve(p["n"], False)
    again = Ledger(book.path)
    assert len(again.entries) == 3 and again.verify() is None


def test_editing_the_past_shows(book):
    book.predict("Lintel", "x", 0.9, "2027-01-01", "HM")
    book.predict("Lintel", "y", 0.5, "2027-01-01", "HM")
    rows = book.path.read_text().splitlines()
    first = json.loads(rows[0])
    first["probability"] = 0.1
    book.path.write_text("\n".join([json.dumps(first)] + rows[1:]))
    changed = Ledger(book.path)
    assert changed.verify() == 1
    with pytest.raises(LedgerError, match="changed after"):
        changed.predict("Lintel", "z", 0.5, "2027-01-01", "HM")


def test_only_one_outcome_each(book):
    p = book.predict("Lintel", "x", 0.9, "2027-01-01", "HM")
    book.resolve(p["n"], True)
    with pytest.raises(LedgerError, match="already"):
        book.resolve(p["n"], False)


def test_reopen_conditions(book):
    book.decide("Lintel", "pass", "Too early", "HM", reopen_if=[{"metric": "arr.paid", "at_least": 3e6}])
    assert not book.reopen("Lintel", {"arr.paid": 2.9e6})
    assert book.reopen("Lintel", {"arr.paid": 3.1e6})
    book.decide("Lintel", "invest", "Came back", "HM")
    assert not book.reopen("Lintel", {"arr.paid": 9e6})


def test_brier():
    c = calibrate([(0.9, True), (0.9, False)])
    assert c.brier == 0.41 and c.base_brier == 0.25 and not c.enough
    assert calibrate([(0.7, i < 14) for i in range(20)]).brier == 0.21


@pytest.mark.parametrize("bad", [dict(decision="maybe"), dict(scores={"vibes": 3}), dict(scores={"team": 9})])
def test_refuses_nonsense(book, bad):
    with pytest.raises(LedgerError):
        book.decide(**{**dict(company="L", decision="pass", reason="", by="HM"), **bad})
