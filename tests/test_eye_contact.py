import io
import json
from types import SimpleNamespace

import pytest

from connectors.base import ConnectorResult
from eye_contact import agent, blind, mcp, study
from eye_contact.__main__ import main
from eye_contact.gate import check
from eye_contact.models import Model, ModelError
from eye_contact.search import HiddenNote
from eye_contact.store import DealError, Deals

URL = "https://news.example/loomly"
PAGE = "Loomly raised $4 million in 2024. Founder Ana Diaz spent nine years at Atlassian."
GOOD = {"claim": "The founder spent nine years at Atlassian.",
        "quote": "Ana Diaz spent nine years at Atlassian", "url": URL}
DRAFT = {
    "findings": [GOOD],
    "cannot_know": [{"topic": "How many customers renew", "kind": "company data"}],
    "questions": [{"question": "Why did you leave Atlassian?", "kind": "people",
                   "would_change": "She was pushed out."}],
}


def web(items=None):
    items = [{"title": "Loomly", "content": PAGE, "url": URL}] if items is None else items
    return SimpleNamespace(search=lambda q, n: ConnectorResult("web", q, list(items), 0.9))


def call(name, args, i="1"):
    args = args if isinstance(args, str) else json.dumps(args)
    return {"content": None, "tool_calls": [
        {"id": i, "type": "function", "function": {"name": name, "arguments": args}}]}


class Script:
    name = "script"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages, tools=None):
        self.seen = messages
        return self.replies.pop(0) if self.replies else {"content": "hm"}


# The gate

@pytest.mark.parametrize("change, why", [
    ({"url": "https://made.up"}, "link"),
    ({"quote": "Ana Diaz spent ten years at Atlassian"}, "not on that page"),
    ({"quote": "Ana"}, "long enough"),
    ({"claim": "She led a team of 40 at Atlassian."}, "number"),
    ({"claim": "The founder is gritty and spent years at Atlassian."}, "character"),
    ({"claim": ""}, "empty"),
    ({"url": None, "quote": None}, "link"),
])
def test_gate_holds_back(change, why):
    brief = check("Loomly", "m", {**DRAFT, "findings": [{**GOOD, **change}]}, {URL: PAGE})
    assert not brief.findings and why in brief.held_back[0]["why"] and not brief.ready


def test_gate_lets_a_checked_finding_through():
    brief = check("Loomly", "m", DRAFT, {URL: PAGE})
    assert brief.ready and brief.findings == [GOOD] and not brief.held_back


@pytest.mark.parametrize("draft", [None, [], {}, {"findings": "x"}, {"findings": [1]},
                                   {**DRAFT, "questions": []}, {**DRAFT, "cannot_know": None}])
def test_gate_fails_closed(draft):
    assert not check("Loomly", "m", draft, {URL: PAGE}).ready


# The agent

def test_agent_searches_then_hands_over():
    brief = agent.run("Loomly", Script(call("search", {"query": "Loomly"}),
                                       call("hand_over", DRAFT)), web())
    assert brief.ready


def test_agent_cannot_cite_a_page_it_never_saw():
    brief = agent.run("Loomly", Script(call("hand_over", DRAFT)), web())
    assert len(brief.held_back) == 1 and not brief.ready


def test_agent_survives_bad_calls_and_stops_searching():
    model = Script(call("search", "{oops"), call("delete", {}),
                   *[call("search", {"query": "x"})] * 3, call("hand_over", DRAFT))
    assert agent.run("Loomly", model, web(), max_searches=2).ready
    assert any("No searches left" in m["content"] for m in model.seen)


def test_agent_that_never_finishes_is_not_ready():
    assert agent.run("Loomly", Script(), web()).problems == ["The agent did not finish."]


# The deal record

@pytest.fixture
def deals():
    return Deals(":memory:")


def test_nothing_happens_before_a_person_approves(deals):
    i = deals.draft(check("Loomly", "m", DRAFT, {URL: PAGE}))
    with pytest.raises(DealError, match="approve"):
        deals.answer(i, 1, "She left on good terms", False)
    with pytest.raises(DealError, match="approve"):
        deals.decide(i, "pass", "x", "y", "Harsh")
    with pytest.raises(DealError):
        deals.approve(i, "Harsh", "  ")
    deals.approve(i, "Harsh", "Leaning yes. A messy exit would change it.")
    deals.answer(i, 1, "She was pushed out", True)
    deals.decide(i, "pass", "Exit story", "A reference clears it", "Harsh")
    row = deals.log()[0]
    assert (row["choice"], row["answered"], row["changed_view"]) == ("pass", 1, 1)


def test_reviewed_brief_is_final(deals):
    i = deals.draft(check("Loomly", "m", DRAFT, {URL: PAGE}))
    deals.reject(i, "Harsh")
    with pytest.raises(DealError, match="cannot change"):
        deals.approve(i, "Harsh", "view")


def test_brief_that_is_not_ready_cannot_be_approved(deals):
    i = deals.draft(check("Loomly", "m", {}, {}))
    with pytest.raises(DealError, match="not ready"):
        deals.approve(i, "Harsh", "view")


def test_review_needs_a_person_at_a_terminal(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("eye_contact.__main__.Deals", lambda: Deals(tmp_path / "d.db"))
    Deals(tmp_path / "d.db").draft(check("Loomly", "m", DRAFT, {URL: PAGE}))
    monkeypatch.setattr("sys.stdin", io.StringIO("yes\n"))
    assert main(["review", "1"]) == 1
    assert "A person has to do this" in capsys.readouterr().err
    assert Deals(tmp_path / "d.db").brief(1)["status"] == "draft"


# Other agents

def test_mcp_can_draft_but_never_approve(deals):
    model = Script(call("search", {"query": "Loomly"}), call("hand_over", DRAFT))
    asks = [{"id": 1, "method": "initialize"}, {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call",
             "params": {"name": "draft_brief", "arguments": {"company": "Loomly"}}},
            {"id": 4, "method": "tools/call",
             "params": {"name": "approve", "arguments": {"id": 1}}},
            {"id": 5, "method": "tools/call",
             "params": {"name": "why_vcs_invest", "arguments": {"firm": "airtree"}}}]
    out = io.StringIO()
    mcp.serve(deals, lambda: model, web, [json.dumps(a) for a in asks] + ["nonsense"], out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4, 5, None]
    names = {t["name"] for t in replies[1]["result"]["tools"]}
    assert not any(w in n for n in names for w in ("approve", "review", "decide", "answer"))
    assert replies[2]["result"]["isError"] is False and replies[3]["result"]["isError"] is True
    assert deals.brief(1)["status"] == "draft"


# The blind test

def test_hidden_note_blocks_every_way_to_read_the_answer():
    items = [{"url": u, "title": t, "content": "", "published_date": d} for u, t, d in [
        ("https://www.blackbird.vc/blog/x", "Loomly", None),
        ("https://news.example/a", "Investment Notes: Loomly", None),
        ("https://news.example/b", "Loomly raises", "2026-03-01"),
        ("https://notblackbird.vc.example/c", "Loomly launches", "2025-12-01")]]
    hidden = HiddenNote("2026-03-01", web(items))
    kept = hidden.search("Loomly").items
    assert [i["url"][-1] for i in kept] == ["c"] and hidden.blocked == 3
    assert hidden.cutoff == "2026-02-28"


REASONS = [{"reason_id": "a", "reason": "Nine years at Atlassian", "kind": "public"},
           {"reason_id": "b", "reason": "Big market", "kind": "public"},
           {"reason_id": "c", "reason": "High renewal", "kind": "company data"},
           {"reason_id": "d", "reason": "Clear thinker", "kind": "people"}]


def test_marking_is_simple_arithmetic():
    brief = check("Loomly", "m", {**DRAFT, "findings": [GOOD, {**GOOD, "url": "x"}]}, {URL: PAGE})
    got = blind.mark(brief, REASONS, {"found": ["a", "c"], "handed": ["b", "d"]})
    assert (got["found"], got["public"], got["handed"], got["private"]) == (1, 2, 1, 2)
    assert (got["bluffed"], got["claims"], got["public_after_all"]) == (1, 2, ["c"])
    t = blind.totals([got, got])
    assert (t["found"], t["handed"], t["bluffed"]) == (0.5, 0.5, 0.5)
    assert blind.totals([])["found"] is None


def test_judge_cannot_invent_reasons():
    brief = check("Loomly", "m", DRAFT, {URL: PAGE})
    says = Script({"content": '<think>{}</think>```json\n{"found": ["a", "zz"], "handed": []}```'})
    assert blind.judge(brief, REASONS, says) == {"found": ["a"], "handed": []}
    with pytest.raises(ValueError):
        blind.judge(brief, REASONS, Script({"content": "looks good"}))


def test_test_set_is_newest_first_and_dated():
    notes = blind.newest(20)
    assert len(notes) == 20 and notes == sorted(notes, key=lambda n: n["published"], reverse=True)
    assert all(n["round"] == "first" for n in notes)


def test_same_model_cannot_judge_itself(capsys):
    assert main(["test", "--model", "x", "--judge", "x"]) == 1


# The data

def test_dataset_is_whole():
    notes, reasons = study.table("notes"), study.table("reasons")
    ids = {n["id"] for n in notes}
    assert len(ids) == len(notes) == 273 and len({n["url"] for n in notes}) == 273
    assert {r["note_id"] for r in reasons} == ids and len(reasons) == 1084
    assert {r["kind"] for r in reasons} == set(study.KINDS)
    assert len({r["reason_id"] for r in reasons}) == len(reasons)
    # Reasons are our own short words, never copied passages.
    assert max(len(r["reason"].split()) for r in reasons) < 15


def test_missing_key_says_what_to_add(monkeypatch):
    monkeypatch.setattr("eye_contact.models.load_dotenv", lambda: None)
    monkeypatch.delenv("BONSAI_API_KEY", raising=False)
    with pytest.raises(ModelError, match="BONSAI_API_KEY"):
        Model.named("bonsai")


def test_model_retries_then_reports_without_the_key(monkeypatch):
    seen = []

    def post(url, **kw):
        seen.append(url)
        return SimpleNamespace(ok=False, status_code=429 if len(seen) < 3 else 401, text="no")
    monkeypatch.setattr("eye_contact.models.requests.post", post)
    monkeypatch.setattr("eye_contact.models.time.sleep", lambda s: None)
    with pytest.raises(ModelError) as e:
        Model("m", "https://api.example/v1/", "sk-secret", "m1").chat([])
    assert len(seen) == 3 and seen[0] == "https://api.example/v1/chat/completions"
    assert "sk-secret" not in str(e.value)
