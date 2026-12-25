"""The decision record: what we decided, what we expected, and how that turned out.

Entries are appended to a plain text file and each carries a hash of the one before,
so a prediction cannot be edited after the fact without it showing. The point is to
learn: in Jang and Kaplan's study of 8,000 deals at one fund, the team score explained
who raised a first round and not who did well later. A fund can only find out whether
that is true of itself if it wrote its scores down first.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

DECISIONS = ("invest", "pass", "wait")
SCORES = ("team", "market", "product", "traction")
START = "0" * 64


class LedgerError(ValueError):
    pass


def _digest(entry: Dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class Ledger:
    def __init__(self, path):
        self.path = Path(path)
        self.entries: List[Dict] = []
        if self.path.exists():
            for n, line in enumerate(self.path.read_text().splitlines(), start=1):
                if line.strip():
                    try:
                        self.entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        raise LedgerError(f"line {n} of {self.path} is damaged") from None

    def verify(self) -> Optional[int]:
        """None if intact, else the number of the first entry that does not check out."""
        prev = START
        for n, e in enumerate(self.entries, start=1):
            if e.get("prev") != prev or e.get("hash") != _digest(e):
                return n
            prev = e["hash"]
        return None

    def _append(self, kind: str, body: Dict) -> Dict:
        bad = self.verify()
        if bad:
            raise LedgerError(f"entry {bad} was changed after it was written; not adding to this record")
        entry = {"n": len(self.entries) + 1, "kind": kind,
                 "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "prev": self.entries[-1]["hash"] if self.entries else START, **body}
        entry["hash"] = _digest(entry)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
        self.entries.append(entry)
        return entry

    def decide(self, company: str, decision: str, reason: str, by: str, scores: Optional[Dict[str, int]] = None,
               paid_arr: Optional[str] = None, reopen_if: Optional[List[Dict]] = None) -> Dict:
        if decision not in DECISIONS:
            raise LedgerError(f"decision must be one of {', '.join(DECISIONS)}")
        for k, v in (scores or {}).items():
            if k not in SCORES or not 1 <= v <= 5:
                raise LedgerError(f"scores are 1 to 5 for {', '.join(SCORES)}")
        for t in reopen_if or []:
            if set(t) != {"metric", "at_least"}:
                raise LedgerError("each reopen condition needs 'metric' and 'at_least'")
        return self._append("decision", {"company": company, "decision": decision, "reason": reason, "by": by,
                                         "scores": scores or {}, "paid_arr": paid_arr, "reopen_if": reopen_if or []})

    def predict(self, company: str, statement: str, probability: float, due: str, by: str) -> Dict:
        if not 0.01 <= probability <= 0.99:
            raise LedgerError("probability must be between 0.01 and 0.99")
        date.fromisoformat(due)
        return self._append("prediction", {"company": company, "statement": statement,
                                           "probability": probability, "due": due, "by": by})

    def resolve(self, prediction: int, came_true: bool, note: str = "") -> Dict:
        target = next((e for e in self.entries if e["n"] == prediction and e["kind"] == "prediction"), None)
        if target is None:
            raise LedgerError(f"entry {prediction} is not a prediction")
        if any(e["kind"] == "outcome" and e["prediction"] == prediction for e in self.entries):
            raise LedgerError(f"prediction {prediction} already has an outcome")
        return self._append("outcome", {"prediction": prediction, "came_true": came_true, "note": note})

    def calibration(self, by: Optional[str] = None) -> "Calibration":
        made = {e["n"]: e for e in self.entries if e["kind"] == "prediction" and (by is None or e["by"] == by)}
        pairs = [(made[e["prediction"]]["probability"], bool(e["came_true"]))
                 for e in self.entries if e["kind"] == "outcome" and e["prediction"] in made]
        return calibrate(pairs, open_=len(made) - len(pairs))

    def reopen(self, company: str, metrics: Dict[str, float]) -> List[Dict]:
        """Conditions we set when we passed that the latest numbers now meet."""
        last = next((e for e in reversed(self.entries) if e["kind"] == "decision" and e["company"] == company), None)
        if not last or last["decision"] == "invest":
            return []
        return [t for t in last["reopen_if"] if metrics.get(t["metric"]) is not None
                and metrics[t["metric"]] >= t["at_least"]]


@dataclass
class Calibration:
    resolved: int
    open: int
    brier: Optional[float]                   # 0 is perfect, 0.25 is a coin toss
    base_brier: Optional[float]              # always guessing the average rate
    buckets: List[Dict]
    enough: bool                             # 20 or more; below that this is noise


def calibrate(pairs: List, open_: int = 0) -> Calibration:
    if not pairs:
        return Calibration(0, open_, None, None, [], False)
    n = len(pairs)
    rate = sum(1 for _, t in pairs if t) / n
    buckets = []
    for lo in (0.0, 0.2, 0.4, 0.6, 0.8):
        inside = [(p, t) for p, t in pairs if lo <= p < lo + 0.2]
        if inside:
            buckets.append({"from": round(lo, 1), "to": round(lo + 0.2, 1), "count": len(inside),
                            "said": round(sum(p for p, _ in inside) / len(inside), 3),
                            "happened": round(sum(1 for _, t in inside if t) / len(inside), 3)})
    return Calibration(n, open_, round(sum((p - t) ** 2 for p, t in pairs) / n, 4),
                       round(rate * (1 - rate), 4), buckets, n >= 20)
