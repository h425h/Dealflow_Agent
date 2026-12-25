"""One plain dictionary with everything a screen, a memo or a model needs. Money is a
number rounded to cents; every figure that matters is also a named fact with a source,
so a memo can refer to it by name."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, Optional

from . import __version__
from .arr import REASONS, RUNGS, build_ladder
from .deal import price
from .findings import find
from .metrics import compute
from .model import DataRoom
from .money import ZERO
from .recon import RULES, reconcile


def num(x: Optional[Decimal]) -> Optional[float]:
    return None if x is None else round(float(x), 2)


def analyse(room: DataRoom) -> Dict[str, Any]:
    recon = reconcile(room)
    ladder = build_ladder(room, recon)
    metrics = compute(room, recon, ladder)
    findings = find(room, recon, ladder, metrics)
    levels = {r: ladder.rung(r) for r in RUNGS}

    out: Dict[str, Any] = {
        "tieout": __version__,
        "company": room.company, "as_of": room.as_of.isoformat(), "currency": room.currency,
        "synthetic": room.synthetic,
        "ladder": {
            "claimed": num(ladder.claimed), "understated": num(ladder.understated),
            **{r: num(v) for r, v in levels.items()},
            "steps": [{
                "reason": r, "rung": REASONS[r][0], "label": REASONS[r][1], "meaning": REASONS[r][2],
                "amount": num(a),
                "items": [{"customer": d.customer, "contract": d.contract_id, "amount": num(d.amount),
                           "detail": d.detail, "evidence": d.evidence} for d in ds]}
                for r, a, ds in ladder.by_reason()],
        },
        "customers": [{"customer": l.customer, "claimed": num(l.claimed), "contracted": num(l.contracted),
                       "live": num(l.live), "billed": num(l.billed), "paid": num(l.paid),
                       "unfamiliar_payer": l.weak_cash,
                       "reasons": [{"reason": d.reason, "amount": num(d.amount), "detail": d.detail} for d in l.drops]}
                      for l in ladder.customers],
        "checks": [{"id": c.claim_id, "metric": c.metric, "label": c.label, "claimed": num(c.claimed),
                    "found": num(c.found), "unit": c.unit, "verdict": c.verdict, "quote": c.quote,
                    "source": c.source, "looser_definition": c.explains, "basis": c.basis} for c in metrics.checks],
        "findings": [{"code": f.code, "severity": f.severity, "title": f.title, "detail": f.detail, "ask": f.ask,
                      "amount": num(f.amount), "customers": f.customers, "evidence": f.evidence} for f in findings],
        "matching": {
            "receipts_matched": len({a.receipt.source for a in recon.allocations}),
            "receipts_unmatched": len(recon.unmatched) + len(recon.ambiguous),
            "by_rule": {r: {"count": sum(1 for a in recon.allocations if a.rule == r), "meaning": RULES[r]}
                        for r in RULES if any(a.rule == r for a in recon.allocations)}},
        "issues": room.issues, "renamed": room.renamed,
    }

    cube = metrics.cube
    out["monthly"] = [{"month": m.isoformat(), "arr": num(cube.total(m) * 12),
                       "customers": sum(1 for r in cube.rows.values() if r.get(m, ZERO) > ZERO)} for m in cube.months]
    ret = metrics.retention
    if ret:
        out["retention"] = {"from": ret.start.isoformat(), "to": ret.end.isoformat(), "nrr": num(ret.nrr),
                            "grr": num(ret.grr), "customers_kept": num(ret.logo),
                            "nrr_of_survivors": num(ret.nrr_survivors), "customers": ret.customers,
                            "lost": [{"customer": n, "arr": num(v)} for n, v in ret.lost]}
    out["cohorts"] = [{**c, "kept": [num(p) for p in c["kept"]]} for c in metrics.cohorts]
    cash = metrics.cash
    out["cash"] = {"balance": num(cash.balance), "burn": num(cash.burn), "runway": num(cash.runway),
                   "months": [{"month": m.isoformat(), "net": num(v)} for m, v in cash.months]}
    if metrics.margin:
        out["margin"] = {"revenue": num(metrics.margin.revenue), "as_booked": num(metrics.margin.as_booked),
                         "recomputed": num(metrics.margin.recomputed),
                         "moved": [{"label": n, "amount": num(v)} for n, v in metrics.margin.moved]}
    if metrics.top_customer:
        out["top_customer"] = {"customer": metrics.top_customer[0], "share": num(metrics.top_customer[1])}

    pre, inv = room.round.get("pre_money"), room.round.get("investment")
    if pre and inv:
        view = price(Decimal(pre), Decimal(inv), ladder.claimed, ladder.paid)
        out["price"] = {k: num(getattr(view, k)) for k in view.__dataclass_fields__}
    out["facts"] = facts(out)
    from .memo import default_draft, founder_email
    out["memo_draft"] = default_draft(out)
    out["founder_questions"] = founder_email(out)
    return out


def facts(r: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Named values a memo may use. Nothing else in a memo may be a number."""
    cur = r["currency"]

    def money(v):
        return f"{cur} {v:,.0f}"

    out: Dict[str, Dict[str, Any]] = {}

    def add(name: str, value, text: str, source: str) -> None:
        if value is not None:
            out[name] = {"value": value, "text": text, "source": source}

    lad = r["ladder"]
    d = date.fromisoformat(r["as_of"])
    add("as_of", r["as_of"], f"{d.day} {d:%B %Y}", "company.json")
    add("arr.claimed", lad["claimed"], money(lad["claimed"]), "the company's claim")
    for rung, how in (("contracted", "signed contracts"), ("live", "live recurring contracts"),
                      ("billed", "current invoices"), ("paid", "invoices matched to bank receipts")):
        add(f"arr.{rung}", lad[rung], money(lad[rung]), how)
    if lad["claimed"]:
        gap = lad["claimed"] - lad["paid"]
        add("arr.gap", gap, money(gap), "claimed less paid")
        add("arr.gap_share", round(gap / lad["claimed"] * 100, 1), f"{gap / lad['claimed'] * 100:.0f}%", "gap over claimed")
    for s in lad["steps"]:
        ev = sorted({e for i in s["items"] for e in i["evidence"]})
        add(f"drop.{s['reason']}", s["amount"], money(s["amount"]), ", ".join(ev[:6]) + (" ..." if len(ev) > 6 else ""))
        add(f"drop.{s['reason']}.count", len({i["customer"] for i in s["items"]}),
            str(len({i["customer"] for i in s["items"]})), "customers affected")
        add(f"drop.{s['reason']}.meaning", s["label"], s["meaning"], "Tieout's definition")
    unit = {"percent": lambda v: f"{v:g}%", "months": lambda v: f"{v:g} months", "count": lambda v: f"{v:g}", "money": money}
    for c in r["checks"]:
        fmt = unit.get(c["unit"], str)
        add(f"claim.{c['metric']}", c["claimed"], fmt(c["claimed"]), c["source"])
        if c["found"] is not None:
            add(f"found.{c['metric']}", c["found"], fmt(c["found"]), c["basis"])
            add(f"found.{c['metric']}.basis", c["basis"], c["basis"], "Tieout's definition")
        if c["looser_definition"]:
            add(f"claim.{c['metric']}.looser", c["looser_definition"], c["looser_definition"], "Tieout's definition")
    for name, k, fmt in (("cash.balance", "balance", money), ("cash.burn", "burn", money),
                         ("cash.runway", "runway", unit["months"])):
        v = r["cash"].get(k)
        if v is not None:
            add(name, v, fmt(v), "bank.csv")
    if "retention" in r:
        add("retention.lost_count", len(r["retention"]["lost"]), str(len(r["retention"]["lost"])), "invoices.csv")
    if "top_customer" in r:
        add("top_customer.share", r["top_customer"]["share"], f"{r['top_customer']['share']:g}%", "share of paid ARR")
    if "price" in r:
        p = r["price"]
        for k in ("pre_money", "investment", "post_money", "same_multiple_pre", "difference"):
            add(f"price.{k}", p[k], money(p[k]), "round terms and the ladder")
        add("price.ownership", p["ownership"], f"{p['ownership']:g}%", "investment over post-money")
        for k in ("multiple_claimed", "multiple_paid"):
            if p[k] is not None:
                add(f"price.{k}", p[k], f"{p[k]:g}x", "pre-money over ARR")
    return out
