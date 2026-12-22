"""SQLite records: documents, the figure queue, past questions and daily model usage."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from doclens.models import Asked, Document, QueuedFigure

MAX_ATTEMPTS = 3
CONVERSATION = 3  # earlier questions used to understand a follow-up
FIGURE_RETRY = timedelta(hours=1)
# Gemini's free daily limits reset at midnight Pacific time.
QUOTA_ZONE = ZoneInfo("America/Los_Angeles")

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL,
    error TEXT,
    added_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS figures (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    page INTEGER NOT NULL,
    caption TEXT NOT NULL,
    image_path TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    failed_at TEXT
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,  -- so a number is never used twice
    asked_at TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,  -- JSON
    documents TEXT NOT NULL,  -- JSON
    understood TEXT,
    follows INTEGER
);
CREATE TABLE IF NOT EXISTS usage (
    day TEXT NOT NULL,
    model TEXT NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (day, model)
);
"""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Store:
    def __init__(self, path: Path, now: Callable[[], datetime] = utc_now):
        self._path = path
        self._now = now
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(figures)")}
            if "failed_at" not in columns:  # a database from before this column existed
                db.execute("ALTER TABLE figures ADD COLUMN failed_at TEXT")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """One connection per call, because the app uses threads."""
        db = sqlite3.connect(self._path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:  # commit, or roll back on an error
                yield db
        finally:
            db.close()

    def _timestamp(self, ago: timedelta = timedelta()) -> str:
        return (self._now() - ago).astimezone(timezone.utc).isoformat(timespec="seconds")

    def _quota_day(self) -> str:
        return self._now().astimezone(QUOTA_ZONE).date().isoformat()

    # Documents

    def should_ingest(self, doc_id: str) -> bool:
        """True for a new or interrupted file, or a failed one with attempts left."""
        with self._connect() as db:
            row = db.execute(
                "SELECT status, attempts FROM documents WHERE doc_id = ?", (doc_id,)
            ).fetchone()
        if row is None or row["status"] == "pending":
            return True
        return row["status"] == "failed" and row["attempts"] < MAX_ATTEMPTS

    def start(self, doc_id: str, filename: str) -> None:
        with self._connect() as db:
            db.execute(
                """INSERT INTO documents (doc_id, filename, status, attempts, added_at)
                   VALUES (?, ?, 'pending', 1, ?)
                   ON CONFLICT (doc_id) DO UPDATE SET
                       filename = excluded.filename, status = 'pending',
                       attempts = attempts + 1, error = NULL, finished_at = NULL""",
                (doc_id, filename, self._timestamp()),
            )

    def finish(self, doc_id: str, error: str | None = None) -> None:
        status = "indexed" if error is None else "failed"
        with self._connect() as db:
            db.execute(
                "UPDATE documents SET status = ?, error = ?, finished_at = ? WHERE doc_id = ?",
                (status, error, self._timestamp(), doc_id),
            )

    def documents(self) -> list[Document]:
        with self._connect() as db:
            rows = db.execute(
                """SELECT doc_id, filename, status, attempts, error, added_at
                   FROM documents ORDER BY added_at, rowid"""
            ).fetchall()
        return [Document(**row) for row in rows]

    def remove(self, doc_id: str) -> list[str]:
        """Forget a document. Returns the image paths of its figures."""
        with self._connect() as db:
            rows = db.execute("SELECT image_path FROM figures WHERE doc_id = ?", (doc_id,)).fetchall()
            db.execute("DELETE FROM figures WHERE doc_id = ?", (doc_id,))
            db.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        return [row["image_path"] for row in rows]

    # Figure queue

    def queue_figure(self, f: QueuedFigure) -> None:
        """Add a figure. Ignored if its id was ever queued, even if it is done."""
        with self._connect() as db:
            db.execute(
                """INSERT OR IGNORE INTO figures (id, doc_id, filename, page, caption, image_path)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (f.id, f.doc_id, f.filename, f.page, f.caption, f.image_path),
            )

    def pending_figures(self, limit: int) -> list[QueuedFigure]:
        """The oldest waiting figures, without those that failed in the last hour."""
        with self._connect() as db:
            rows = db.execute(
                """SELECT id, doc_id, filename, page, caption, image_path
                   FROM figures
                   WHERE done = 0 AND (failed_at IS NULL OR failed_at <= ?)
                   ORDER BY rowid LIMIT ?""",
                (self._timestamp(ago=FIGURE_RETRY), limit),
            ).fetchall()
        return [QueuedFigure(**row) for row in rows]

    def figure_done(self, id: str) -> None:
        with self._connect() as db:
            db.execute("UPDATE figures SET done = 1 WHERE id = ?", (id,))

    def figure_failed(self, id: str) -> None:
        with self._connect() as db:
            db.execute("UPDATE figures SET failed_at = ? WHERE id = ?", (self._timestamp(), id))

    # Past questions

    def save_question(
        self,
        question: str,
        answer: dict,
        documents: list[dict] | None = None,
        understood: str | None = None,
        follows: int | None = None,
    ) -> Asked:
        asked_at = self._timestamp()
        with self._connect() as db:
            id = db.execute(
                """INSERT INTO questions
                       (asked_at, question, answer, documents, understood, follows)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    asked_at,
                    question,
                    json.dumps(answer),
                    json.dumps(documents),
                    understood,
                    follows,
                ),
            ).lastrowid
        return Asked(id, asked_at, question, answer, documents, understood, follows)

    def question(self, id: int) -> Asked | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM questions WHERE id = ?", (id,)).fetchone()
        if row is None:
            return None
        return Asked(**{**row, **{key: json.loads(row[key]) for key in ("answer", "documents")}})

    def conversation(self, id: int) -> list[Asked]:
        """This question and the ones it follows, the oldest first. Empty if it was deleted."""
        earlier: list[Asked] = []
        while id is not None and len(earlier) < CONVERSATION:
            asked = self.question(id)
            if asked is None:
                break
            earlier.insert(0, asked)
            id = asked.follows
        return earlier

    def questions(self) -> list[dict]:
        """All questions without their answers, the newest first."""
        with self._connect() as db:
            rows = db.execute(
                """SELECT id, asked_at, question, understood,
                          json_extract(answer, '$.found') AS found
                   FROM questions ORDER BY id DESC"""
            ).fetchall()
        return [{**row, "found": bool(row["found"])} for row in rows]

    def delete_question(self, id: int) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM questions WHERE id = ?", (id,)).rowcount == 1

    # Daily usage

    def try_spend(self, model: str, daily_limit: int) -> bool:
        """Count one request, or return False when today's limit is reached."""
        if daily_limit < 1:
            return False
        with self._connect() as db:
            # One statement, so two threads cannot both take the last request.
            changed = db.execute(
                """INSERT INTO usage (day, model, count) VALUES (?, ?, 1)
                   ON CONFLICT (day, model) DO UPDATE SET count = count + 1
                   WHERE count < ?""",
                (self._quota_day(), model, daily_limit),
            ).rowcount
        return changed == 1

    def usage_today(self) -> dict[str, int]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT model, count FROM usage WHERE day = ?", (self._quota_day(),)
            ).fetchall()
        return {row["model"]: row["count"] for row in rows}

    # Summary

    def summary(self, days: int) -> dict:
        with self._connect() as db:
            rows = db.execute(
                """SELECT filename, status, error FROM documents
                   WHERE finished_at >= ? ORDER BY finished_at, rowid""",
                (self._timestamp(ago=timedelta(days=days)),),
            ).fetchall()
            [waiting] = db.execute("SELECT COUNT(*) FROM figures WHERE done = 0").fetchone()
        return {
            "added": [r["filename"] for r in rows if r["status"] == "indexed"],
            "failed": [
                {"filename": r["filename"], "error": r["error"]}
                for r in rows
                if r["status"] == "failed"
            ],
            "figures_waiting": waiting,
        }
