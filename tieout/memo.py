"""Memos in which nobody can type a number.

A memo is written with placeholders: "Paid ARR is {{arr.paid}}". This module fills
them from the report's facts and refuses any draft that contains a figure of its own,
whether a person or a model wrote it. So a memo can be wrong in its judgement, but it
cannot misquote the records.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List

TOKEN = re.compile(r"\{\{\s*([a-z0-9_.]+)\s*\}\}")
_LOOSE = re.compile(r"\{\{|\}\}")
_DIGIT = re.compile(r"\S*\d\S*")
_WORDS = re.compile(
    r"\b(?:hundreds?|thousands?|millions?|billions?|dozens?|percent|per cent|half|halves|a third|two thirds|a quarter|"
    r"doubl\w+|tripl\w+|twice|threefold|twofold|tenfold|"
    r"(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|"
    r"nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:-\w+)?"
    r"(?=\s+(?:customers?|contracts?|months?|years?|invoices?|pilots?|accounts?|logos?|times|points?)))\b", re.I)


@dataclass
class Memo:
    text: str = ""
    errors: List[str] = field(default_factory=list)
    used: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def compile_memo(draft: str, facts: Dict[str, Dict[str, Any]]) -> Memo:
    memo = Memo()
    unknown = sorted({n for n in TOKEN.findall(draft) if n not in facts})
    for n in unknown:
        near = [f for f in facts if f.split(".")[-1] == n.split(".")[-1] or f.split(".")[0] == n.split(".")[0]]
        memo.errors.append(f"There is no fact called {n}." + (f" Did you mean {', '.join(near[:4])}?" if near else ""))
    plain = TOKEN.sub(" ", draft)
    if _LOOSE.search(plain):
        memo.errors.append("A placeholder is malformed. Write it as {{fact.name}}.")
    for word in dict.fromkeys(m.group(0) for m in _DIGIT.finditer(plain)):
        memo.errors.append(f"\"{word[:40]}\" is a typed figure. Use a fact, or say it without a number.")
    for word in dict.fromkeys(m.group(0).lower() for m in _WORDS.finditer(plain)):
        memo.errors.append(f"\"{word}\" states an amount in words. Use a fact, or say it without a number.")
    if not draft.strip():
        memo.errors.append("The draft is empty.")
    if memo.errors:
        return memo
    memo.used = {n: facts[n] for n in dict.fromkeys(TOKEN.findall(draft))}
    memo.text = TOKEN.sub(lambda m: facts[m.group(1)]["text"], draft).strip()
    return memo


def sources(memo: Memo) -> str:
    return "\n".join(f"- {f['text']}: {f['source']}" for f in memo.used.values())


def default_draft(r: Dict[str, Any]) -> str:
    """A plain memo from the report alone, with no model involved."""
    f = r["facts"]
    p: List[str] = [f"# {_quiet(r['company'])}: what the records support"]
    p.append("The company reports ARR of {{arr.claimed}}. Its contracts, invoices and bank receipts support {{arr.paid}} "
             "at {{as_of}}." + (" The gap is {{arr.gap}}, or {{arr.gap_share}} of the claim."
                                if f.get("arr.gap", {}).get("value", 0) > 0 else ""))
    steps = r["ladder"]["steps"]
    if steps:
        p.append("## Where the difference is")
        p.append("\n".join(f"- **{s['label']}: {{{{drop.{s['reason']}}}}}.** {{{{drop.{s['reason']}.meaning}}}}" for s in steps))
    if "price" in r and "price.multiple_paid" in f:
        p.append("## What it does to the price")
        p.append("At {{price.pre_money}} pre-money, the round is {{price.multiple_claimed}} the claimed ARR and "
                 "{{price.multiple_paid}} the paid ARR. The same multiple on paid ARR would be {{price.same_multiple_pre}}. "
                 "This is arithmetic. It doesn't say what the company is worth.")
    other = [c for c in r["checks"] if c["metric"] != "arr"]
    if other:
        p.append("## Other claims")
        rows = []
        for c in other:
            m = c["metric"]
            if c["verdict"] == "matches":
                rows.append(f"- {c['label']}: {{{{claim.{m}}}}}, which the records support.")
            elif c["verdict"] == "no_records":
                rows.append(f"- {c['label']}: {{{{claim.{m}}}}}. The data room has nothing to check it against.")
            else:
                why = f" The claim matches a looser definition: {{{{claim.{m}.looser}}}}." if c["looser_definition"] else ""
                rows.append(f"- {c['label']}: {{{{claim.{m}}}}} claimed, {{{{found.{m}}}}} in the records.{why}")
        p.append("\n".join(rows))
    p.append("## What this cannot tell you")
    p.append("Whether the founder knew. Whether the pilots will convert. Whether customers would miss the product. "
             "A gap between two numbers is a reason to ask, and the questions are listed with each finding.")
    return "\n\n".join(p)


def _quiet(name: str) -> str:
    """Company names can hold digits ("Go1"). Spell the heading without them."""
    return re.sub(r"\d", "", name).strip() or "The company"


def founder_email(r: Dict[str, Any], most: int = 6) -> str:
    """The questions, as a message a founder would not mind receiving."""
    asks = [f for f in r["findings"] if f["ask"]][:most]
    if not asks:
        return "Hi,\n\nThank you for the data room. The figures tie to your records and we have no follow-up questions.\n"
    lines = "\n".join(f"{i}. {f['ask']}" for i, f in enumerate(asks, 1))
    return ("Hi,\n\nThank you for sharing the data room. We compared your ARR schedule with the contracts, invoices and bank "
            "statements. Some items we couldn't follow from the files, and there may be a simple "
            f"explanation for each:\n\n{lines}\n\nShort answers are fine. If it's easier, we can go through these on a call.\n")
