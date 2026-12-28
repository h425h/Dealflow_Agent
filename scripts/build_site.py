"""Put the study's data into the page: site/index.html -> public/index.html.

Run with --check to confirm the built page is up to date.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA, OUT = ROOT / "eye_contact" / "data", ROOT / "public" / "index.html"
KINDS = ["public", "company data", "people"]


def rows(name):
    with open(DATA / f"{name}.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build() -> str:
    notes = rows("notes")
    count = {}
    for n in notes:
        count[n["firm"]] = count.get(n["firm"], 0) + 1
    firms = sorted(count, key=lambda f: -count[f])
    base = {n["firm"]: n["url"].rsplit("/", 1)[0] + "/" for n in reversed(notes)}
    place = {n["id"]: i for i, n in enumerate(notes)}
    data = {
        "firms": [[f, base[f]] for f in firms],
        "notes": [[firms.index(n["firm"]), n["company"], n["url"].rsplit("/", 1)[1]]
                  for n in notes],
        "reasons": [[place[r["note_id"]], KINDS.index(r["kind"]), r["reason"]]
                    for r in rows("reasons")],
    }
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return (ROOT / "site" / "index.html").read_text(encoding="utf-8").replace("/*DATA*/", text)


if __name__ == "__main__":
    page = build()
    if "--check" in sys.argv:
        if OUT.read_text(encoding="utf-8") != page:
            sys.exit("public/index.html is out of date. Run python scripts/build_site.py")
    else:
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text(page, encoding="utf-8")
