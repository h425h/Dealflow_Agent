"""Write the two files the web app ships with: the engine's source, and the demo.
`--check` fails if they are out of date, which is what CI runs."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from tieout.ingest import NAMES, load  # noqa: E402
from tieout.report import analyse  # noqa: E402

ENGINE = ("__init__", "money", "names", "model", "recon", "arr", "metrics", "findings", "deal", "ingest", "memo", "report")
PUBLIC = ROOT / "web" / "public"


def outputs() -> dict:
    files = {n: (ROOT / "demo" / "lintel" / n).read_text() for n in NAMES}
    engine = {f"tieout/{m}.py": (ROOT / "tieout" / f"{m}.py").read_text() for m in ENGINE}
    return {"engine.json": json.dumps(engine), "demo.json": json.dumps({"files": files, "report": analyse(load(files))})}


def main() -> int:
    stale = []
    for name, text in outputs().items():
        path = PUBLIC / name
        if "--check" in sys.argv:
            if not path.exists() or path.read_text() != text:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    if stale:
        print(f"Out of date: {', '.join(stale)}. Run python scripts/export_web.py", file=sys.stderr)
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
