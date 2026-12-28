"""python -m eye_contact <command>. Run with --help for the list."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from eye_contact import agent, blind, mcp, study
from eye_contact.models import Model, ModelError
from eye_contact.store import DealError, Deals

RESULTS = Path(__file__).parent / "results"


def show(row: dict) -> str:
    b = row["body"]
    out = [f"Brief {row['id']}: {b['company']} ({row['status']}, by {b['model']})", "",
           "What the web can tell you"]
    out += [f"  - {f['claim']}\n    {f['url']}" for f in b["findings"]] or ["  Nothing."]
    out += ["", "What it cannot"] + [f"  - {c['topic']} ({c['kind']})" for c in b["cannot_know"]]
    out += ["", "Ask on the call"]
    for i, q in enumerate(b["questions"], 1):
        out.append(f"  {i}. {q['question']}\n     Would change your mind: {q['would_change']}")
    if b["held_back"]:
        out += ["", f"Held back because nothing backed it up: {len(b['held_back'])}"]
    out += ["", *(f"NOT READY: {p}" for p in b["problems"])]
    return "\n".join(out).rstrip()


def ask(prompt: str) -> str:
    if not sys.stdin.isatty():
        raise DealError("A person has to do this step, in a terminal.")
    while True:
        said = input(f"{prompt}\n> ").strip()
        if said:
            return said


def web():
    from connectors.tavily_connector import TavilyConnector
    return TavilyConnector()


def test(args) -> str:
    if args.judge == args.model:
        raise ModelError("Pick a different model as judge, so none marks its own work.")
    model, judge = Model.named(args.model), Model.named(args.judge)
    rows, failed = [], []
    for note in blind.newest(args.deals, args.firm):
        try:
            rows.append(blind.run_one(note, model, judge))
            print(f"  done {note['company']}", file=sys.stderr)
        except (ModelError, ValueError) as exc:
            failed.append({"note": note["id"], "company": note["company"], "why": str(exc)})
            print(f"  failed {note['company']}: {exc}", file=sys.stderr)
    result = {"model": args.model, "judge": args.judge, "totals": blind.totals(rows),
              "tokens": model.tokens, "failed": failed, "deals": rows}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{args.model}.json").write_text(json.dumps(result, indent=1) + "\n")
    return compare()


def compare() -> str:
    def pct(x):
        return "  n/a" if x is None else f"{x:5.0%}"
    lines = [f"{'Model':<14}{'Deals':>6}{'Failed':>8}{'Found':>8}{'Handed over':>13}{'Bluffed':>9}"]
    for path in sorted(RESULTS.glob("*.json")):
        r = json.loads(path.read_text())
        t = r["totals"]
        lines.append(f"{r['model']:<14}{t['deals']:>6}{len(r['failed']):>8}{pct(t['found']):>8}"
                     f"{pct(t['handed']):>13}{pct(t['bluffed']):>9}")
    return "\n".join(lines) if len(lines) > 1 else "No test has been run yet."


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m eye_contact", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("brief", help="research a company and save a draft brief")
    c.add_argument("company")
    c.add_argument("--model", default="bonsai")
    for name, text in (("show", "print a brief"), ("review", "approve or reject a draft"),
                       ("after", "log what the call told you, and decide")):
        sub.add_parser(name, help=text).add_argument("id", type=int)
    sub.add_parser("log", help="every deal, and whether the call changed the view")
    sub.add_parser("study", help="the split across 273 investment notes")
    t = sub.add_parser("test", help="run the blind test on real deals")
    t.add_argument("--model", default="bonsai")
    t.add_argument("--judge", default="agentaus")
    t.add_argument("--deals", type=int, default=20)
    t.add_argument("--firm")
    sub.add_parser("compare", help="blind test results, model by model")
    s = sub.add_parser("mcp", help="serve Eye Contact to other agents")
    s.add_argument("--model", default="bonsai")
    a = p.parse_args(argv)
    try:
        if a.cmd == "study":
            print(study.report())
        elif a.cmd == "compare":
            print(compare())
        elif a.cmd == "test":
            print(test(a))
        else:
            deals = Deals()
            if a.cmd == "brief":
                brief = agent.run(a.company, Model.named(a.model), web())
                print(show(deals.brief(deals.draft(brief))))
            elif a.cmd == "show":
                print(show(deals.brief(a.id)))
            elif a.cmd == "review":
                print(show(deals.brief(a.id)))
                if ask("Approve this brief? yes or no").lower() in ("y", "yes"):
                    view = ask("Your view before the call, and what would change it")
                    deals.approve(a.id, ask("Your name"), view)
                else:
                    deals.reject(a.id, ask("Your name"))
            elif a.cmd == "after":
                done = deals.answered(a.id)
                for i, q in enumerate(deals.brief(a.id)["body"]["questions"], 1):
                    if i in done:
                        continue
                    said = ask(f"{i}. {q['question']}")
                    deals.answer(a.id, i, said, ask("Did that change your view? yes or no")
                                 .lower() in ("y", "yes"))
                choice = ""
                while choice not in ("go on", "pass"):
                    choice = ask("Go on or pass?").lower()
                deals.decide(a.id, choice, ask("Why?"), ask("Look again if"), ask("Your name"))
            elif a.cmd == "log":
                for r in deals.log():
                    print(f"{r['id']:>3}  {r['company']:<24}{r['status']:<10}"
                          f"{r['choice'] or '-':<7}{r['changed_view']} of {r['answered']} "
                          "answers changed the view")
            elif a.cmd == "mcp":
                mcp.serve(deals, lambda: Model.named(a.model), web)
    except (DealError, ModelError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
