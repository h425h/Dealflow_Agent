from pathlib import Path

import pytest

from tieout.findings import SEVERITY
from tieout.ingest import load_folder
from tieout.report import analyse

DEMO = Path(__file__).parent.parent / "demo" / "lintel"


@pytest.fixture(scope="module")
def demo():
    return analyse(load_folder(DEMO))


def test_demo_agrees_with_its_answer_key(demo):
    import json
    key = json.loads((DEMO / "answers.json").read_text())
    assert demo["ladder"]["paid"] == key["paid"]
    assert sorted((i["customer"], s["reason"], i["amount"]) for s in demo["ladder"]["steps"] for i in s["items"]) == \
        sorted((d["customer"], d["reason"], d["amount"]) for d in key["drops"])
    assert [f["customers"][0] for f in demo["findings"] if f["code"] == "circular_cash"] == key["circular"]


def test_loose_definitions_are_named(demo):
    why = {c["metric"]: c["looser_definition"] for c in demo["checks"]}
    assert why["nrr"] == "only the customers who stayed"
    assert "left out of cost of revenue" in why["gross_margin"]
    assert why["runway_months"] == "burn averaged over the last twelve months"
    assert why["customers"] == "every customer in the ARR schedule"


def test_cash_matches_the_bank(demo):
    assert next(c for c in demo["checks"] if c["metric"] == "cash")["verdict"] == "matches"


def test_retention_is_ordered_as_it_must_be(demo):
    r = demo["retention"]
    assert r["grr"] <= r["nrr"] <= r["nrr_of_survivors"]


def test_every_finding_has_a_question_and_ranked_severity(demo):
    ranks = [SEVERITY.index(f["severity"]) for f in demo["findings"]]
    assert ranks == sorted(ranks) and all("?" in f["ask"] for f in demo["findings"])


def test_evidence_points_at_real_rows(demo):
    lines = {p.name: len(p.read_text().splitlines()) for p in DEMO.glob("*.csv")}
    seen = 0
    for s in demo["ladder"]["steps"]:
        for i in s["items"]:
            for e in i["evidence"]:
                name, row = e.rsplit(":", 1)
                assert 2 <= int(row) <= lines[name]
                seen += 1
    assert seen > 10
