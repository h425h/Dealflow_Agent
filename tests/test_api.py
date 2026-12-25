from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from tieout import agent, api  # noqa: E402

DEMO = Path(__file__).parent.parent / "demo" / "lintel"
FILES = {p.name: p.read_text() for p in DEMO.iterdir() if p.suffix == ".csv" or p.name in ("company.json", "deck.txt")}


@pytest.fixture
def web(monkeypatch):
    monkeypatch.delenv("TIEOUT_TOKEN", raising=False)
    api._recent.clear()
    return TestClient(api.app)


def test_check_needs_no_key(web):
    r = web.post("/api/check", json={"files": FILES})
    assert r.status_code == 200 and r.json()["ladder"]["paid"] > 0 and "founder_questions" in r.json()


def test_health_routes(web):
    assert web.get("/ping").json()["status"] == "Healthy"
    assert web.get("/api/status").json()["model_features"] is False


def test_bad_rooms_get_a_useful_answer(web):
    assert "company.json is missing" in web.post("/api/check", json={"files": {}}).json()["detail"]
    assert "Unknown file" in web.post("/api/check", json={"files": {"../x": "a"}}).json()["detail"]


def test_model_routes_are_off_until_a_token_is_set(web, monkeypatch):
    assert web.post("/api/memo", json={"files": FILES}).status_code == 503
    monkeypatch.setenv("TIEOUT_TOKEN", "s3cret")
    assert web.post("/api/memo", json={"files": FILES}).status_code == 401
    assert web.post("/api/memo", json={"files": FILES}, headers={"authorization": "Bearer nope"}).status_code == 401
    assert web.post("/invocations", json={"action": "check", "files": FILES}).status_code == 401


def test_memo_route_and_rate_limit(web, monkeypatch):
    from tests.test_agent import model
    monkeypatch.setenv("TIEOUT_TOKEN", "s3cret")
    monkeypatch.setattr(api, "CALLS_PER_MINUTE", 2)
    monkeypatch.setattr(agent, "connect", lambda: model([("submit_memo", {"draft": "Paid: {{arr.paid}}"})]))
    ok = {"authorization": "Bearer s3cret"}
    r = web.post("/api/memo", json={"files": FILES}, headers=ok)
    assert r.json()["written_by"] == "model" and r.json()["usage"]["calls"] == 1
    assert web.post("/invocations", json={"action": "memo", "files": FILES}, headers=ok).status_code == 200
    assert web.post("/api/memo", json={"files": FILES}, headers=ok).status_code == 429


def test_model_errors_do_not_leak(web, monkeypatch):
    def boom():
        raise RuntimeError("key sk-ant-xyz rejected")
    monkeypatch.setenv("TIEOUT_TOKEN", "s3cret")
    monkeypatch.setattr(agent, "connect", boom)
    r = web.post("/api/memo", json={"files": FILES}, headers={"authorization": "Bearer s3cret"})
    assert r.status_code == 502 and "sk-ant" not in r.text


def test_agentcore_door(web, monkeypatch):
    monkeypatch.setenv("TIEOUT_BEHIND_AGENTCORE", "1")
    assert web.post("/invocations", json={"action": "check", "files": FILES}).json()["company"] == "Lintel"
    assert web.post("/invocations", json={"action": "sing"}).status_code == 422
