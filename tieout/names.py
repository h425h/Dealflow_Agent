"""Match a payer written on a bank statement to a customer name.

Bank descriptions are shouty, truncated and full of noise ("DIRECT CREDIT
HARBOUR CITY STRA 0042"). We compare word tokens and accept truncated ones.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Dict, Iterable, Optional, Set, Tuple

_SUFFIX = {
    "pty", "ltd", "limited", "inc", "llc", "corp", "corporation", "co", "company", "gmbh",
    "plc", "the", "and", "group", "holdings", "australia", "nz", "trust", "trustee", "for",
}
_NOISE = {"direct", "credit", "deposit", "transfer", "payment", "from", "osko", "npp", "eft",
          "inward", "tt", "ref", "inv", "invoice", "remittance", "swift", "intl", "wire"}


@lru_cache(maxsize=100_000)
def tokens(name: str) -> Tuple[str, ...]:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ").replace("'", "")
    words = re.findall(r"[a-z0-9]+", s)
    kept = [w for w in words if w not in _SUFFIX]
    return tuple(kept or words)


class Payers:
    """Find the customer named on a bank line.

    A customer scores the share of its name words that appear on the line. Banks cut
    descriptions short, so "stra" counts for "strata", but never the reverse. Words are
    indexed, so a line is only compared with customers it could plausibly name.
    """

    def __init__(self, customers: Iterable[str]):
        self.words = {c: tokens(c) for c in customers}
        self.index: Dict[str, Set[Tuple[str, int]]] = defaultdict(set)
        for c, words in self.words.items():
            for n, w in enumerate(words):
                for end in range(min(4, len(w)), len(w) + 1):
                    self.index[w[:end] if end >= 4 else w].add((c, n))

    def find(self, description: str, threshold: float = 0.6) -> Tuple[Optional[str], bool]:
        """(customer, ambiguous). Two equally good candidates are reported as ambiguous
        and not guessed at."""
        found: Dict[str, Set[int]] = defaultdict(set)
        for w in tokens(description):
            if w not in _NOISE:
                for c, n in self.index.get(w, ()):
                    found[c].add(n)
        scores = {c: len(ns) / len(self.words[c]) for c, ns in found.items()}
        best = max(scores.values(), default=0.0)
        if best < threshold:
            return None, False
        top = [c for c, s in scores.items() if s == best]
        longest = max(len(self.words[c]) for c in top)       # "Harbour City Strata" over "Harbour"
        top = [c for c in top if len(self.words[c]) == longest]
        return (top[0], False) if len(top) == 1 else (None, True)


def best_match(description: str, customers: Iterable[str], threshold: float = 0.6) -> Tuple[Optional[str], bool]:
    return Payers(customers).find(description, threshold)


def link(names: Iterable[str], known: Iterable[str]) -> Dict[str, str]:
    """Map spellings used in one file to the names used in another: "AlderStrata" or
    "Alder Stata" to "Alder Strata Pty Ltd". Only when one candidate is clearly closest."""
    squash = {k: "".join(tokens(k)) for k in known}
    out: Dict[str, str] = {}
    for name in names:
        mine = "".join(tokens(name))
        if any(v == mine for v in squash.values()):
            same = sorted(k for k, v in squash.items() if v == mine)
            if name not in same:
                out[name] = same[0]
            continue
        ranked = sorted(((SequenceMatcher(None, mine, v, autojunk=False).ratio(), k)
                         for k, v in squash.items()), key=lambda p: (-p[0], p[1]))
        if ranked and ranked[0][0] >= 0.9 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.08):
            out[name] = ranked[0][1]
    return out


def payer(description: str) -> str:
    """The payer's own words on a bank line, for spotting the same payer again."""
    return " ".join(w for w in tokens(description) if w not in _NOISE)
