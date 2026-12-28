"""The study: why Australian VCs said they invested, and who could have known it."""
from __future__ import annotations

import csv
import random
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path

DATA = Path(__file__).parent / "data"
KINDS = ("public", "company data", "people")


@cache
def table(name: str) -> tuple:
    with open(DATA / f"{name}.csv", newline="", encoding="utf-8") as f:
        return tuple(csv.DictReader(f))


def reasons_by_note() -> dict:
    out = defaultdict(list)
    for r in table("reasons"):
        out[r["note_id"]].append(r)
    return out


def split(rows) -> dict:
    counts = Counter(r["kind"] for r in rows)
    total = sum(counts.values())
    return {k: counts[k] / total for k in KINDS}


def spread(note_ids: list, rounds: int = 2000, seed: int = 1) -> tuple[float, float]:
    """95% range for the share no web page could settle, resampling whole notes."""
    by_note, rng = reasons_by_note(), random.Random(seed)
    pairs = [(sum(r["kind"] != "public" for r in by_note[n]), len(by_note[n])) for n in note_ids]
    shares = sorted(sum(a for a, _ in s) / sum(b for _, b in s)
                    for s in (rng.choices(pairs, k=len(pairs)) for _ in range(rounds)))
    return shares[int(rounds * 0.025)], shares[int(rounds * 0.975)]


def summary() -> list[dict]:
    notes = table("notes")
    firms = [f for f, _ in Counter(n["firm"] for n in notes).most_common()]
    out = []
    for firm in ["All"] + firms:
        chosen = [n for n in notes if firm in ("All", n["firm"])]
        ids = {n["id"] for n in chosen}
        rows = [r for r in table("reasons") if r["note_id"] in ids]
        out.append({"firm": firm, "notes": len(chosen), "reasons": len(rows), **split(rows),
                    "range": spread(sorted(ids)),
                    "knew_first": sum(n["knew_founders_first"] == "yes" for n in chosen)})
    return out


def report() -> str:
    lines = [f"{'Firm':<12}{'Notes':>6}{'Reasons':>9}{'Public':>9}{'Company':>9}{'People':>9}"
             f"{'Not public (95% range)':>25}"]
    for s in summary():
        low, high = s["range"]
        lines.append(f"{s['firm']:<12}{s['notes']:>6}{s['reasons']:>9}{s['public']:>9.0%}"
                     f"{s['company data']:>9.0%}{s['people']:>9.0%}"
                     f"{1 - s['public']:>12.0%} ({low:.0%}-{high:.0%})")
    return "\n".join(lines)
