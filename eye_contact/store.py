"""The deal record. Agents can draft into it; only a person can approve.

Briefs stay drafts until someone approves them and writes down their own view first.
Call answers and decisions can only hang off an approved brief, and the database itself
refuses edits to anything already approved. Plain SQL, so it moves to Postgres as is
apart from the triggers.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from eye_contact.gate import Brief

DEFAULT = Path(__file__).parent.parent / "data" / "runs" / "deals.db"
SCHEMA = """
CREATE TABLE IF NOT EXISTS brief (
  id INTEGER PRIMARY KEY, company TEXT NOT NULL, model TEXT NOT NULL, created TEXT NOT NULL,
  body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft', 'approved', 'rejected')),
  reviewer TEXT, reviewed TEXT, view_before TEXT,
  CHECK (status != 'approved' OR (length(reviewer) > 0 AND length(view_before) > 0)));
CREATE TABLE IF NOT EXISTS answer (
  id INTEGER PRIMARY KEY, brief_id INTEGER NOT NULL REFERENCES brief(id),
  question INTEGER NOT NULL, answer TEXT NOT NULL,
  changed_view INTEGER NOT NULL CHECK (changed_view IN (0, 1)), at TEXT NOT NULL,
  UNIQUE (brief_id, question));
CREATE TABLE IF NOT EXISTS decision (
  id INTEGER PRIMARY KEY, brief_id INTEGER NOT NULL REFERENCES brief(id),
  choice TEXT NOT NULL CHECK (choice IN ('go on', 'pass')), why TEXT NOT NULL,
  look_again_if TEXT NOT NULL, by_whom TEXT NOT NULL, at TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS reviewed_is_final BEFORE UPDATE ON brief
  WHEN old.status != 'draft' BEGIN SELECT RAISE(ABORT, 'a reviewed brief cannot change'); END;
CREATE TRIGGER IF NOT EXISTS answer_needs_approval BEFORE INSERT ON answer
  WHEN (SELECT status FROM brief WHERE id = new.brief_id) IS NOT 'approved'
  BEGIN SELECT RAISE(ABORT, 'approve the brief first'); END;
CREATE TRIGGER IF NOT EXISTS decision_needs_approval BEFORE INSERT ON decision
  WHEN (SELECT status FROM brief WHERE id = new.brief_id) IS NOT 'approved'
  BEGIN SELECT RAISE(ABORT, 'approve the brief first'); END;
"""


class DealError(ValueError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Deals:
    def __init__(self, path: str | Path = DEFAULT):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def _write(self, sql: str, values: tuple) -> sqlite3.Cursor:
        try:
            with self.db:
                return self.db.execute(sql, values)
        except sqlite3.IntegrityError as exc:
            raise DealError(str(exc)) from exc

    def draft(self, brief: Brief) -> int:
        return self._write(
            "INSERT INTO brief (company, model, created, body) VALUES (?, ?, ?, ?)",
            (brief.company, brief.model, now(), json.dumps(brief.to_dict()))).lastrowid

    def brief(self, brief_id: int) -> dict:
        row = self.db.execute("SELECT * FROM brief WHERE id = ?", (brief_id,)).fetchone()
        if row is None:
            raise DealError(f"There is no brief {brief_id}.")
        return {**dict(row), "body": json.loads(row["body"])}

    def approve(self, brief_id: int, reviewer: str, view_before: str) -> None:
        row = self.brief(brief_id)
        if row["body"]["problems"]:
            raise DealError("This brief is not ready: " + " ".join(row["body"]["problems"]))
        self._write(
            "UPDATE brief SET status = 'approved', reviewer = ?, view_before = ?, reviewed = ? "
            "WHERE id = ?", (reviewer.strip(), view_before.strip(), now(), brief_id))

    def reject(self, brief_id: int, reviewer: str) -> None:
        self.brief(brief_id)
        self._write("UPDATE brief SET status = 'rejected', reviewer = ?, reviewed = ? WHERE id = ?",
                    (reviewer.strip(), now(), brief_id))

    def answer(self, brief_id: int, question: int, answer: str, changed_view: bool) -> None:
        if not 1 <= question <= len(self.brief(brief_id)["body"]["questions"]):
            raise DealError(f"There is no question {question}.")
        self._write("INSERT INTO answer (brief_id, question, answer, changed_view, at) "
                    "VALUES (?, ?, ?, ?, ?)", (brief_id, question, answer, changed_view, now()))

    def answered(self, brief_id: int) -> set:
        rows = self.db.execute("SELECT question FROM answer WHERE brief_id = ?", (brief_id,))
        return {r["question"] for r in rows}

    def decide(self, brief_id: int, choice: str, why: str, look_again_if: str, by: str) -> None:
        self.brief(brief_id)
        self._write("INSERT INTO decision (brief_id, choice, why, look_again_if, by_whom, at) "
                    "VALUES (?, ?, ?, ?, ?, ?)", (brief_id, choice, why, look_again_if, by, now()))

    def log(self) -> list[dict]:
        """Every deal with what the call changed: the read model for people and agents."""
        return [dict(r) for r in self.db.execute("""
            SELECT b.id, b.company, b.status, b.view_before, d.choice, d.why, d.look_again_if,
                   (SELECT count(*) FROM answer a WHERE a.brief_id = b.id) AS answered,
                   (SELECT coalesce(sum(changed_view), 0) FROM answer a
                     WHERE a.brief_id = b.id) AS changed_view
            FROM brief b LEFT JOIN decision d ON d.id =
              (SELECT max(id) FROM decision WHERE brief_id = b.id)
            ORDER BY b.id""")]
