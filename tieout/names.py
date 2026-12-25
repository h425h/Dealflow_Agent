"""Match a payer written on a bank statement to a customer name.

Bank descriptions are shouty, truncated and full of noise ("DIRECT CREDIT
HARBOUR CITY STRA 0042"). We compare word tokens and accept truncated ones.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Optional, Tuple

_SUFFIX = {
    "pty", "ltd", "limited", "inc", "llc", "corp", "corporation", "co", "company", "gmbh",
    "plc", "the", "and", "group", "holdings", "australia", "nz", "trust", "trustee", "for",
}
_NOISE = {"direct", "credit", "deposit", "transfer", "payment", "from", "osko", "npp", "eft",
          "inward", "tt", "ref", "inv", "invoice", "remittance", "swift", "intl", "wire"}


def tokens(name: str) -> List[str]:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ").replace("'", "")
    words = re.findall(r"[a-z0-9]+", s)
    kept = [w for w in words if w not in _SUFFIX]
    return kept or words


def _same(customer_word: str, bank_word: str) -> bool:
    if customer_word == bank_word:
        return True
    # Banks cut descriptions short: "stra" for "strata". Never the reverse.
    return len(bank_word) >= 4 and customer_word.startswith(bank_word)


def score(customer: str, description: str) -> float:
    """Share of the customer's name words that appear in the description."""
    want = tokens(customer)
    have = [w for w in tokens(description) if w not in _NOISE]
    if not want:
        return 0.0
    return sum(1 for w in want if any(_same(w, h) for h in have)) / len(want)


def best_match(description: str, customers: Iterable[str],
               threshold: float = 0.6) -> Tuple[Optional[str], bool]:
    """(customer, ambiguous). Two equally good candidates are reported as ambiguous
    and not guessed at."""
    ranked = sorted(((score(c, description), c) for c in customers), key=lambda p: (-p[0], p[1]))
    if not ranked or ranked[0][0] < threshold:
        return None, False
    if len(ranked) > 1 and ranked[1][0] == ranked[0][0]:
        # "Harbour" beats nothing if both score 1.0; prefer the longer full match.
        top = [c for s, c in ranked if s == ranked[0][0]]
        longest = max(len(tokens(c)) for c in top)
        top = [c for c in top if len(tokens(c)) == longest]
        if len(top) > 1:
            return None, True
        return top[0], False
    return ranked[0][1], False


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
