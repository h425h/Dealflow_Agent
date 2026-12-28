"""The live agent behind the website. One route, no framework, nothing stored.

The keys stay here on the server. Visitors can send a company name and nothing else, and the
limits below keep one person from using up everyone's searches. They live in memory, so they
are a speed bump. The hard stop is the search account's own monthly allowance.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from connectors.tavily_connector import TavilyConnector  # noqa: E402
from eye_contact import agent  # noqa: E402
from eye_contact.gate import Brief  # noqa: E402
from eye_contact.models import Model, ModelError  # noqa: E402

MODEL = os.getenv("EYE_MODEL", "bonsai")
os.environ.setdefault("BONSAI_BASE_URL", "https://api.ternarynet.com/v1")
os.environ.setdefault("BONSAI_MODEL", "bonsai2.5-27b")
PER_PERSON_HOUR, PER_DAY, AT_ONCE = 4, int(os.getenv("EYE_PER_DAY", "25")), 3
HOUR, DAY = 3600, 86400
GIVE_UP = 270  # seconds, just inside the host's limit of 300


class Limits:
    def __init__(self):
        self.people, self.day, self.running = defaultdict(deque), deque(), 0

    def refuse(self, who: str, now: float) -> str | None:
        mine = self.people[who]
        for times, span in ((mine, HOUR), (self.day, DAY)):
            while times and now - times[0] > span:
                times.popleft()
        if len(mine) >= PER_PERSON_HOUR:
            return "You've run a few already. Try again in an hour."
        if len(self.day) >= PER_DAY:
            return "That's all the runs for today. Try again tomorrow."
        if self.running >= AT_ONCE:
            return "It's busy right now. Try again in a minute."
        mine.append(now)
        self.day.append(now)
        return None


FAILED = {"step": "failed", "why": "The model or the search didn't answer. Try again later."}
limits = Limits()
cache: dict[str, tuple[float, dict]] = {}


class Search(TavilyConnector):
    """A failed search ends the run, so nobody mistakes it for "nothing found"."""

    def search(self, query: str, max_results: int = 10):
        result = super().search(query, max_results)
        if result.error:
            raise RuntimeError(f"search: {result.error}")
        return result


def on() -> bool:
    try:
        Model.named(MODEL)
    except ModelError:
        return False
    return bool(os.getenv("TAVILY_API_KEY"))


def clean(raw: bytes) -> str | None:
    """A company name: one short line with a letter or number in it."""
    try:
        name = json.loads(raw)["company"]
    except (ValueError, KeyError, TypeError):
        return None
    name = " ".join(name.split()) if isinstance(name, str) else ""
    return name if 2 <= len(name) <= 60 and any(c.isalnum() for c in name) else None


def work(company: str):
    """Yield progress and then the brief, as plain dicts. Never leaks an error's details."""
    key = company.lower()
    if key in cache and time.time() - cache[key][0] < DAY:
        yield {"step": "done", "brief": cache[key][1]}
        return
    try:
        for step in agent.steps(company, Model.named(MODEL), Search(), 5, seconds=150):
            if isinstance(step, Brief):
                brief = {k: v for k, v in step.to_dict().items() if k != "held_back"}
                brief["held_back"] = len(step.held_back)
                if step.ready:
                    cache[key] = (time.time(), brief)
                yield {"step": "done", "brief": brief}
            else:
                yield step
    except Exception as exc:  # shown to a visitor, so keep it plain and log the rest
        print(f"brief failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        yield FAILED


async def app(scope, receive, send):
    if scope["type"] != "http":
        return

    async def reply(status: int, body: bytes, kind: str = "application/json"):
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", kind.encode()), (b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": body})

    path, method = scope["path"].rstrip("/"), scope["method"]
    if method == "GET" and path == "":  # only when run locally; the host serves this file itself
        page = (ROOT / "public" / "index.html").read_bytes()
        return await reply(200, page, "text/html; charset=utf-8")
    if path != "/api/brief":
        return await reply(404, b'{"why": "Not found"}')
    if method == "GET":
        return await reply(200, json.dumps({"on": on()}).encode())
    if method != "POST":
        return await reply(405, b'{"why": "Use POST"}')

    raw, more = b"", True
    while more and len(raw) <= 2000:
        part = await receive()
        if part["type"] == "http.disconnect":
            return
        raw, more = raw + part.get("body", b""), part.get("more_body", False)
    company = clean(raw) if len(raw) <= 2000 else None
    if company is None:
        return await reply(400, b'{"why": "Type a company name."}')
    if not on():
        return await reply(503, b'{"why": "The agent is switched off right now."}')
    headers = dict(scope["headers"])
    who = headers.get(b"x-real-ip") or headers.get(b"x-forwarded-for", b"").split(b",")[0]
    why = limits.refuse(who.decode("latin-1").strip() or "unknown", time.time())
    if why:
        return await reply(429, json.dumps({"why": why}).encode())

    limits.running += 1
    try:
        await send({"type": "http.response.start", "status": 200, "headers": [
            (b"content-type", b"application/x-ndjson"), (b"cache-control", b"no-store"),
            (b"x-accel-buffering", b"no")]})
        steps, end, stop = work(company), object(), time.monotonic() + GIVE_UP
        step = None
        while step is not FAILED:
            try:
                step = await asyncio.wait_for(
                    asyncio.to_thread(next, steps, end), stop - time.monotonic())
            except asyncio.TimeoutError:
                step = FAILED
            if step is end:
                break
            await send({"type": "http.response.body", "more_body": True,
                        "body": (json.dumps(step) + "\n").encode()})
        await send({"type": "http.response.body", "body": b""})
    finally:
        limits.running -= 1
