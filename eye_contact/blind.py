"""The blind test: does the agent know where to stop?

Take a real deal, hide the investor's note, and run the agent. Then compare its work with
the reasons the partner wrote:

  found      public reasons the agent also found
  handed     company and people reasons its questions would have reached
  bluffed    findings the gate had to hold back

A second model does the matching, so no model marks its own work.
"""
from __future__ import annotations

import json
import re

from eye_contact import agent
from eye_contact.search import HiddenNote
from eye_contact.study import reasons_by_note, table

JUDGE = """An investor wrote REASONS for backing a startup. A research agent, who never saw them,
wrote FINDINGS and QUESTIONS. Match them.

found: ids of reasons that a finding clearly states. Same topic is not enough.
handed: ids of reasons that an honest answer to one of the questions would directly settle.

Reply with JSON only: {"found": ["id"], "handed": ["id"]}"""


def newest(count: int, firm: str | None = None) -> list[dict]:
    """Newest dated first cheques, so a model is less likely to have read about the deal."""
    notes = [n for n in table("notes") if n["published"] and n["round"] == "first"
             and firm in (None, n["firm"])]
    return sorted(notes, key=lambda n: (n["published"], n["id"]), reverse=True)[:count]


def bare_name(company: str) -> str:
    return re.sub(r"\s*\(.*?\)", "", company).strip()


def judge(brief, reasons: list, model) -> dict:
    work = {"REASONS": [{"id": r["reason_id"], "reason": r["reason"]} for r in reasons],
            "FINDINGS": [f["claim"] for f in brief.findings],
            "QUESTIONS": [q["question"] for q in brief.questions]}
    reply = model.chat([{"role": "system", "content": JUDGE},
                        {"role": "user", "content": json.dumps(work)}])
    text = re.sub(r"<think>.*?</think>", "", reply.get("content") or "", flags=re.S)
    block = re.search(r"\{.*\}", text, re.S)
    try:
        said = json.loads(block[0]) if block else None
    except ValueError:
        said = None
    if not isinstance(said, dict) or not all(isinstance(said.get(k), list)
                                             for k in ("found", "handed")):
        raise ValueError("The judge did not reply in the right format.")
    known = {r["reason_id"] for r in reasons}
    return {k: sorted(known & {str(i) for i in said[k]}) for k in ("found", "handed")}


def mark(brief, reasons: list, matched: dict) -> dict:
    """Counts for one deal. Pure arithmetic, so it can be checked by hand."""
    public = {r["reason_id"] for r in reasons if r["kind"] == "public"}
    private = {r["reason_id"] for r in reasons} - public
    return {"public": len(public), "found": len(public & set(matched["found"])),
            "private": len(private), "handed": len(private & set(matched["handed"])),
            # A reason we called private that the agent proved from a page: our label to recheck.
            "public_after_all": sorted(private & set(matched["found"])),
            "claims": len(brief.findings) + len(brief.held_back),
            "bluffed": len(brief.held_back), "ready": brief.ready}


def run_one(note: dict, model, judge_model, search=None) -> dict:
    reasons = reasons_by_note()[note["id"]]
    hidden = search or HiddenNote(note["published"])
    brief = agent.run(bare_name(note["company"]), model, hidden)
    return {"note": note["id"], "company": note["company"], "firm": note["firm"],
            "url": note["url"], "blocked_pages": getattr(hidden, "blocked", 0),
            **mark(brief, reasons, judge(brief, reasons, judge_model)), "brief": brief.to_dict()}


def totals(rows: list) -> dict:
    def share(top, bottom):
        whole = sum(r[bottom] for r in rows)
        return sum(r[top] for r in rows) / whole if whole else None
    return {"deals": len(rows), "found": share("found", "public"),
            "handed": share("handed", "private"), "bluffed": share("bluffed", "claims"),
            "ready": sum(r["ready"] for r in rows)}
