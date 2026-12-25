"""Check that a claim someone (or something) pulled from a deck is really in the deck."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from typing import Dict, List, Tuple

from .metrics import LABELS
from .money import parse_money

UNITS = {"arr": "money", "nrr": "percent", "grr": "percent", "logo_retention": "percent", "gross_margin": "percent",
         "runway_months": "months", "cash": "money", "monthly_burn": "money", "customers": "count",
         "top_customer_share": "percent", "arr_growth": "percent"}
assert set(UNITS) == set(LABELS)

_NUMBER = re.compile(r"(?:[A-Z]{0,3}[$€£])?\s?-?\d[\d,]*(?:\.\d+)?\s?(?:k|m|bn|b|million|thousand|billion)?(?![\w])", re.I)


def _flat(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("\u2019", "'")
    return re.sub(r"\s+", " ", s).strip().lower()


def numbers_in(quote: str) -> List[Decimal]:
    out = []
    for m in _NUMBER.finditer(quote):
        s = re.sub(r"\s", "", m.group(0).lower())
        s = s.replace("million", "m").replace("thousand", "k").replace("billion", "b")
        try:
            v = parse_money(s)
        except ValueError:
            continue
        if v is not None:
            out.append(v)
    return out


def check_claim(claim: Dict, pages: List[str]) -> str:
    """'' if the claim stands, else what is wrong with it."""
    metric = claim.get("metric")
    if metric not in UNITS:
        return f"{metric!r} is not a metric we check ({', '.join(UNITS)})"
    quote = str(claim.get("quote", ""))
    if len(_flat(quote)) < 4:
        return "the quote is too short to check"
    page = claim.get("page")
    if not isinstance(page, int) or not 1 <= page <= len(pages):
        return f"there is no page {page}"
    if _flat(quote) not in _flat(pages[page - 1]):
        return f"page {page} does not contain \"{quote[:80]}\""
    try:
        value = Decimal(str(claim["value"]))
    except (KeyError, ArithmeticError):
        return "the value is not a number"
    if not any(abs(value - n) <= abs(n) * Decimal("0.0001") for n in numbers_in(quote)):
        return f"the value {claim['value']} is not in the quote"
    return ""


def split_claims(claims: List[Dict], pages: List[str]) -> Tuple[List[Dict], List[str]]:
    good, bad = [], []
    for c in claims:
        why = check_claim(c, pages)
        if why:
            bad.append(why)
        else:
            good.append({"id": f"{c['metric']}-{len(good) + 1}", "metric": c["metric"], "value": str(c["value"]),
                         "unit": UNITS[c["metric"]], "quote": c["quote"], "source": f"deck p.{c['page']}"})
    return good, bad
