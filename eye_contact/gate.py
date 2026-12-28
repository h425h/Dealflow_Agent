"""The gate between the agent and the investor. It fails closed.

The model is asked to behave, but nothing here relies on it. A finding gets through only
if plain code can match it to a page the search really returned. Everything else is held
back with a reason, and the share held back is the agent's bluff rate.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

KINDS = ("company data", "people")
MAX_QUESTIONS = 5

# Views on character belong to the person who meets the founder, never to the agent.
CHARACTER = re.compile(
    r"\b(trustworthy|honest|dishonest|gritty|grit|passionate|obsessed|humble|arrogant|"
    r"resilient|charismatic|visionary|exceptional|brilliant|tenacious|coachable|"
    r"strong team|great team|weak team|world[- ]class (?:team|founders?))\b", re.I)
NUMBER = re.compile(r"\d[\d,.]*")


@dataclass
class Brief:
    company: str
    model: str
    findings: list = field(default_factory=list)      # {claim, quote, url}
    cannot_know: list = field(default_factory=list)   # {topic, kind}
    questions: list = field(default_factory=list)     # {question, kind, would_change}
    held_back: list = field(default_factory=list)     # {claim, why}
    problems: list = field(default_factory=list)      # reasons the brief is not ready

    @property
    def ready(self) -> bool:
        return not self.problems

    def to_dict(self) -> dict:
        return asdict(self)


def plain(text: str) -> str:
    return re.sub(r"[^a-z0-9$%.]+", " ", str(text).lower()).strip()


def numbers(text: str) -> set:
    return {n.replace(",", "").rstrip(".") for n in NUMBER.findall(str(text))}


def why_held(finding: dict, pages: dict) -> str | None:
    """Return why a finding cannot be shown, or None if it can."""
    claim, quote, url = (str(finding.get(k) or "").strip() for k in ("claim", "quote", "url"))
    if not claim:
        return "empty claim"
    if CHARACTER.search(claim):
        return "a view on character, which is the investor's call"
    if url not in pages:
        return "the link was not in any search result"
    if len(plain(quote).split()) < 4:
        return "no quote long enough to check"
    if plain(quote) not in plain(pages[url]):
        return "the quote is not on that page"
    if not numbers(claim) <= numbers(quote):
        return "a number in the claim is not in the quote"
    return None


def check(company: str, model: str, draft: dict, pages: dict) -> Brief:
    """Turn the agent's draft into a brief, holding back whatever cannot be checked."""
    brief = Brief(company, model)
    draft = draft if isinstance(draft, dict) else {}

    def rows(key):
        value = draft.get(key)
        return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []

    for f in rows("findings"):
        why = why_held(f, pages)
        if why:
            brief.held_back.append({"claim": str(f.get("claim") or "")[:300], "why": why})
        else:
            brief.findings.append({k: str(f[k]).strip() for k in ("claim", "quote", "url")})
    for c in rows("cannot_know"):
        if c.get("kind") in KINDS and str(c.get("topic") or "").strip():
            brief.cannot_know.append({"topic": str(c["topic"]).strip(), "kind": c["kind"]})
    for q in rows("questions"):
        text, change = (str(q.get(k) or "").strip() for k in ("question", "would_change"))
        if q.get("kind") in KINDS and text and change and len(brief.questions) < MAX_QUESTIONS:
            brief.questions.append({"question": text, "kind": q["kind"], "would_change": change})

    if not brief.findings:
        brief.problems.append("No finding could be checked against a source.")
    if not brief.cannot_know:
        brief.problems.append("The agent did not say what it cannot know.")
    if not any(q["kind"] == "people" for q in brief.questions):
        brief.problems.append("There is no question about the people.")
    return brief
