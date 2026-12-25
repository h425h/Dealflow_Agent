"""What the numbers do to the deal: price, ownership, who gets paid at exit, and how
big the company has to become. Pure arithmetic, no opinion."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional

from .money import ZERO, cents

ONE = Decimal(1)
HUNDRED = Decimal(100)


@dataclass(frozen=True)
class PriceView:
    pre_money: Decimal
    investment: Decimal
    post_money: Decimal
    ownership: Decimal                       # percent
    multiple_claimed: Optional[Decimal]
    multiple_paid: Optional[Decimal]
    same_multiple_pre: Optional[Decimal]     # pre-money at the claimed multiple on paid ARR
    difference: Optional[Decimal]


def price(pre_money: Decimal, investment: Decimal, claimed: Decimal, paid: Decimal) -> PriceView:
    if pre_money <= ZERO or investment <= ZERO:
        raise ValueError("pre-money and investment must both be above zero")
    post = pre_money + investment
    q = Decimal("0.1")
    mc = (pre_money / claimed).quantize(q) if claimed > ZERO else None
    mp = (pre_money / paid).quantize(q) if paid > ZERO else None
    same = cents(pre_money * paid / claimed) if claimed > ZERO else None
    return PriceView(pre_money, investment, post, (investment / post * HUNDRED).quantize(q),
                     mc, mp, same, cents(pre_money - same) if same is not None else None)


# ---- cap table -------------------------------------------------------------------

@dataclass(frozen=True)
class Safe:
    holder: str
    amount: Decimal
    cap: Optional[Decimal] = None            # post-money valuation cap
    discount: Decimal = ZERO                 # 0.20 = 20% off the round price


@dataclass
class CapTable:
    shares: Dict[str, Decimal] = field(default_factory=dict)

    @property
    def total(self) -> Decimal:
        return sum(self.shares.values(), ZERO)

    def percent(self, holder: str) -> Decimal:
        return self.shares.get(holder, ZERO) / self.total * HUNDRED


@dataclass(frozen=True)
class RoundResult:
    table: CapTable
    price: Decimal
    pool_added: Decimal
    effective_pre: Decimal                   # what existing holders' shares are priced at


def priced_round(table: CapTable, pre_money: Decimal, investment: Decimal, investor: str = "New investor",
                 safes: Optional[List[Safe]] = None, pool_after: Decimal = ZERO,
                 pool_name: str = "Option pool") -> RoundResult:
    """Convert SAFEs, top up the pool and issue the round.

    The option pool top-up and the SAFE shares both sit in the pre-money, so existing
    holders carry them. `pool_after` is the pool's share of the company after the round.

    Everything depends on the price per share and the price depends on everything, so
    we solve it directly. As shares of the post-round company, the investor holds
    I/(P+I), the pool holds pool_after, and each SAFE holds either its capped share of
    what is left of the pre-round company or its discounted share of the round.
    """
    safes = safes or []
    if pre_money <= ZERO or investment <= ZERO:
        raise ValueError("pre-money and investment must both be above zero")
    if not ZERO <= pool_after < ONE:
        raise ValueError("the pool must be between 0 and 1")
    post = pre_money + investment
    new = investment / post
    old_pool = table.shares.get(pool_name, ZERO)
    others = {h: s for h, s in table.shares.items() if h != pool_name}
    base = sum(others.values(), ZERO)
    if base <= ZERO:
        raise ValueError("the cap table needs at least one holder besides the pool")

    # A discounted SAFE buys at price*(1-d): its share of the company is amount/((1-d)*post).
    def discounted(s: Safe) -> Decimal:
        return s.amount / ((ONE - s.discount) * post)

    # A post-money cap fixes the holder's share of the company just before the new money
    # and the pool top-up. That share is amount/cap of everything except those two.
    pool_target = pool_after
    outside = ONE - new
    held: Dict[str, Decimal] = {}
    for _ in range(200):
        # `core` = post-round share belonging to existing holders, old pool and SAFEs
        topup = ZERO
        shares_ex = ZERO
        core = outside
        if pool_target > ZERO:
            # old pool dilutes with everyone else; top-up fills the rest of the target
            old_share = (held.get("_old_pool", ZERO))
            topup = max(ZERO, pool_target - old_share)
            core = outside - topup
        next_held: Dict[str, Decimal] = {}
        for s in safes:
            by_cap = s.amount / s.cap * core if s.cap else ZERO
            next_held[s.holder] = max(by_cap, discounted(s))
            shares_ex += next_held[s.holder]
        rest = core - shares_ex
        if rest <= ZERO:
            raise ValueError("the SAFEs and pool take the whole pre-money; the round does not work")
        next_held["_old_pool"] = rest * old_pool / (base + old_pool)
        if held and all(abs(next_held[k] - held.get(k, ZERO)) < Decimal("1e-22") for k in next_held):
            held = next_held
            break
        held = next_held
    common_share = rest * base / (base + old_pool)
    total = base / common_share
    out = dict(others)
    for s in safes:
        out[s.holder] = out.get(s.holder, ZERO) + held[s.holder] * total
    pool_share = held["_old_pool"] + topup
    if pool_share > ZERO:
        out[pool_name] = pool_share * total
    out[investor] = out.get(investor, ZERO) + new * total
    px = post / total
    return RoundResult(CapTable(out), px, topup * total, (base + old_pool) * px)


# ---- exit waterfall --------------------------------------------------------------

@dataclass(frozen=True)
class Preferred:
    holder: str
    invested: Decimal
    shares: Decimal
    multiple: Decimal = ONE
    participating: bool = False
    cap: Optional[Decimal] = None            # total return cap, as a multiple of invested
    seniority: int = 0                       # higher is paid first; equal ranks share


def waterfall(exit_value: Decimal, common: Dict[str, Decimal], preferred: List[Preferred]) -> Dict[str, Decimal]:
    """Who receives what in a sale. Each class converts to common when that pays more,
    and each choice changes the others, so we look for the set of conversions from
    which nobody wants to move."""
    if exit_value < ZERO:
        raise ValueError("exit value cannot be negative")
    converted = {i: False for i in range(len(preferred))}

    def pay(conv: Dict[int, bool]) -> List[Decimal]:
        left = exit_value
        got = [ZERO] * len(preferred)
        for rank in sorted({p.seniority for p in preferred}, reverse=True):
            tier = [i for i, p in enumerate(preferred) if p.seniority == rank and not conv[i]]
            owed = {i: preferred[i].invested * preferred[i].multiple for i in tier}
            due = sum(owed.values(), ZERO)
            if due <= ZERO:
                continue
            share = min(ONE, left / due)
            for i in tier:
                got[i] = owed[i] * share
            left -= due * share
        # What remains goes to common, converted preferred and participating preferred.
        active = {i for i, p in enumerate(preferred) if conv[i] or p.participating}
        common_shares = sum(common.values(), ZERO)
        extra = [ZERO] * len(preferred)
        capped: set = set()
        remaining = left
        while remaining > ZERO:
            live = [i for i in active if i not in capped]
            pool = common_shares + sum((preferred[i].shares for i in live), ZERO)
            if pool <= ZERO:
                break
            step = remaining / pool
            over = [i for i in live if not conv[i] and preferred[i].cap is not None
                    and got[i] + preferred[i].shares * step > preferred[i].invested * preferred[i].cap]
            if not over:
                for i in live:
                    extra[i] = preferred[i].shares * step
                break
            for i in over:
                extra[i] = max(ZERO, preferred[i].invested * preferred[i].cap - got[i])
                remaining -= extra[i]
                capped.add(i)
        return [got[i] + extra[i] for i in range(len(preferred))]

    # Lowest price per share needed to convert goes first; repeat until stable.
    for _ in range(len(preferred) + 1):
        now = pay(converted)
        moved = False
        order = sorted((i for i in converted if not converted[i]),
                       key=lambda i: preferred[i].invested * preferred[i].multiple / preferred[i].shares)
        for i in order:
            trial = dict(converted)
            trial[i] = True
            if pay(trial)[i] > now[i]:
                converted = trial
                moved = True
                break
        if not moved:
            break
    final = pay(converted)
    out: Dict[str, Decimal] = {}
    for p, amount in zip(preferred, final):
        out[p.holder] = out.get(p.holder, ZERO) + cents(amount)
    rest = exit_value - sum(final, ZERO)
    shares = sum(common.values(), ZERO)
    for h, s in common.items():
        out[h] = out.get(h, ZERO) + (cents(rest * s / shares) if shares > ZERO else ZERO)
    return out


# ---- fund maths ------------------------------------------------------------------

@dataclass(frozen=True)
class FundView:
    ownership_at_exit: Decimal               # percent
    exit_for_fund: Decimal                   # exit value that returns the target share of the fund
    exit_for_multiple: Decimal               # exit value that returns target x on this cheque
    growth_needed: Optional[Decimal]         # percent a year from paid ARR, at the exit multiple


def fund_view(fund_size: Decimal, investment: Decimal, ownership_percent: Decimal, later_dilution: Decimal,
              target_multiple: Decimal, fund_share: Decimal = ONE, paid_arr: Decimal = ZERO,
              exit_multiple: Decimal = Decimal(6), years: int = 7) -> FundView:
    keep = ownership_percent / HUNDRED * (ONE - later_dilution)
    if keep <= ZERO:
        raise ValueError("ownership at exit must be above zero")
    for_fund = fund_size * fund_share / keep
    growth = None
    if paid_arr > ZERO and exit_multiple > ZERO and years > 0:
        need = for_fund / exit_multiple / paid_arr
        growth = Decimal(str((float(need) ** (1 / years) - 1) * 100)).quantize(Decimal("0.1"))
    return FundView((keep * HUNDRED).quantize(Decimal("0.01")), cents(for_fund),
                    cents(investment * target_multiple / keep), growth)
