"""Money and dates. All money is Decimal; floats never enter a calculation."""
from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Optional

ZERO = Decimal("0")
CENT = Decimal("0.01")


def cents(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def parse_money(raw: Optional[str]) -> Optional[Decimal]:
    """'$1,234.50', '(500)', 'A$2.4m' and '1.2k' all parse. Blank is None."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    negative = s.startswith("(") and s.endswith(")")
    s = re.sub(r"[()\s,]", "", s)
    s = re.sub(r"^(-?)(?:[A-Za-z]{1,3})?[$€£]", r"\1", s)
    s = re.sub(r"^(-?)(?:AUD|USD|NZD|EUR|GBP|SGD)", r"\1", s, flags=re.I)
    scale = Decimal(1)
    m = re.match(r"^(-?[\d.]+)(k|m|bn|b)$", s, flags=re.I)
    if m:
        s = m.group(1)
        scale = {"k": Decimal(10) ** 3, "m": Decimal(10) ** 6}.get(m.group(2).lower(), Decimal(10) ** 9)
    try:
        value = Decimal(s) * scale
    except InvalidOperation:
        raise ValueError(f"not an amount: {raw!r}") from None
    if not value.is_finite():
        raise ValueError(f"not an amount: {raw!r}")
    return -value if negative else value


_DMY = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$")


def parse_date(raw: Optional[str]) -> Optional[date]:
    """ISO dates, or day-first dates (the Australian convention). Blank is None."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    m = _DMY.match(s)
    try:
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        return date.fromisoformat(s[:10])
    except ValueError:
        raise ValueError(f"not a date (use YYYY-MM-DD or DD/MM/YYYY): {raw!r}") from None


def add_months(d: date, n: int) -> date:
    """Shift by whole months, clamping to the end of the target month."""
    y, m0 = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m0 + 1, min(d.day, days_in_month(y, m0 + 1)))


def days_in_month(y: int, m: int) -> int:
    nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return (nxt - date(y, m, 1)).days


def month_end(d: date) -> date:
    return date(d.year, d.month, days_in_month(d.year, d.month))
