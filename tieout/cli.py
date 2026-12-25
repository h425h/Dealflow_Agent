"""python -m tieout check <folder>"""
from __future__ import annotations

import argparse
import json
import sys

from .ingest import DataRoomError, load_folder
from .report import analyse


def show(r: dict) -> str:
    cur, lad = r["currency"], r["ladder"]
    w = 46
    out = [f"{r['company']}, at {r['as_of']}" + ("  (made-up data)" if r["synthetic"] else ""), ""]
    out.append(f"{'Claimed ARR':<{w}}{cur} {lad['claimed']:>12,.0f}")
    if lad["understated"]:
        out.append(f"{'  + left out by the company':<{w}}{cur} {lad['understated']:>12,.0f}")
    names = {"contracted": "Under a signed contract", "live": "Live and recurring",
             "billed": "Invoiced for the current period", "paid": "Paid"}
    for rung, title in names.items():
        for s in lad["steps"]:
            if s["rung"] == rung:
                out.append(f"{'  - ' + s['label']:<{w}}{cur} {-s['amount']:>12,.0f}")
        out.append(f"{title:<{w}}{cur} {lad[rung]:>12,.0f}")
    if "price" in r:
        p = r["price"]
        out += ["", f"Pre-money {cur} {p['pre_money']:,.0f} is {p['multiple_claimed']}x claimed ARR "
                    f"and {p['multiple_paid']}x paid ARR."]
    others = [c for c in r["checks"] if c["metric"] != "arr"]
    if others:
        out += ["", "Other claims"]
        for c in others:
            u = {"percent": "%", "months": " months"}.get(c["unit"], "")
            found = "no records" if c["found"] is None else f"{c['found']:,.10g}{u}"
            note = f"  [{c['looser_definition']}]" if c["looser_definition"] else ""
            out.append(f"  {c['label']:<26}{c['claimed']:>12,.10g}{u}  records: {found}{note}")
    out += ["", "Look at first"]
    for f in [f for f in r["findings"] if f["severity"] == "high"][:8]:
        out.append(f"  {f['title']}")
        out.append(f"    Ask: {f['ask']}")
    if r["issues"]:
        out += ["", f"{len(r['issues'])} rows could not be read. First: {r['issues'][0]}"]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tieout", description="Check a startup's claimed numbers against its own records.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check one data room")
    c.add_argument("folder")
    c.add_argument("--json", action="store_true", help="print everything as JSON")
    a = ap.parse_args(argv)
    try:
        r = analyse(load_folder(a.folder))
    except (DataRoomError, ValueError) as exc:
        print(f"Could not check this data room. {exc}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=1) if a.json else show(r))
    return 0
