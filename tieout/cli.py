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
    m = sub.add_parser("memo", help="write the numbers section of a memo")
    m.add_argument("folder")
    m.add_argument("--model", action="store_true", help="have a model write it (needs an API key or AWS login)")
    q = sub.add_parser("questions", help="draft the follow-up questions for the founder")
    q.add_argument("folder")
    k = sub.add_parser("ask", help="ask a question about one data room (uses a model)")
    k.add_argument("folder")
    k.add_argument("question")
    d = sub.add_parser("claims", help="read the claims out of deck.txt (uses a model)")
    d.add_argument("folder")
    sub.add_parser("ping-model", help="one tiny call to check the API key or AWS login")
    s = sub.add_parser("mcp", help="run as an MCP server, for Claude and other assistants")
    s.add_argument("--root", default="demo", help="folder that holds one folder per deal")
    v = sub.add_parser("serve", help="run the web API")
    v.add_argument("--port", type=int, default=8080)
    a = ap.parse_args(argv)
    if a.cmd == "mcp":
        from .mcp_server import serve
        serve(a.root)
        return 0
    if a.cmd == "serve":
        import uvicorn
        uvicorn.run("tieout.api:app", host="0.0.0.0", port=a.port)
        return 0
    if a.cmd == "ping-model" or a.cmd in ("ask", "claims") or getattr(a, "model", False):
        return _with_model(a)
    try:
        r = analyse(load_folder(a.folder))
    except (DataRoomError, ValueError) as exc:
        print(f"Could not check this data room. {exc}", file=sys.stderr)
        return 2
    if a.cmd == "memo":
        from .agent import write_memo
        print(write_memo(r, None)["text"])
    elif a.cmd == "questions":
        from .memo import founder_email
        print(founder_email(r))
    else:
        print(json.dumps(r, indent=1) if a.json else show(r))
    return 0


def _with_model(a) -> int:
    from . import agent
    try:
        model = agent.connect()
        if a.cmd == "ping-model":
            out = model.client.messages.create(model=model.name, max_tokens=10,
                                               messages=[{"role": "user", "content": "Reply with the word ready."}])
            print(f"{model.name} answered: {out.content[0].text}")
            return 0
        room = load_folder(a.folder)
        if a.cmd == "claims":
            got = agent.extract_claims(room.deck_pages, model)
            print(json.dumps({"claims": got.claims, "left_out": got.rejected}, indent=1))
        elif a.cmd == "ask":
            print(agent.answer(analyse(room), a.question, model)["text"])
        else:
            memo = agent.write_memo(analyse(room), model)
            print(memo["text"])
            print(f"\n(written by: {memo['written_by']})", file=sys.stderr)
        u = model.usage
        print(f"{u.calls} model calls, {u.input_tokens:,} tokens in, {u.output_tokens:,} out", file=sys.stderr)
        return 0
    except (DataRoomError, ValueError, agent.ModelError) as exc:
        print(f"That didn't work. {exc}", file=sys.stderr)
    except Exception as exc:  # the client raises many types; the first line says what matters
        print(f"The model call failed: {type(exc).__name__}: {str(exc).splitlines()[0][:300]}", file=sys.stderr)
    return 2
