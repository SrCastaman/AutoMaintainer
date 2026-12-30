"""Local-only webhook inference after the HTTP response."""

import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Lock

from .analysis import analyst, sensitive
from .domain import Issue
from .ollama import Ollama, Settings

MODEL = "qwen2.5:7b"
_slot = Lock()


def reserve(db: sqlite3.Connection, delivery: str, number: int) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS webhook_analysis (
        delivery TEXT PRIMARY KEY, number INTEGER NOT NULL, state TEXT NOT NULL,
        model TEXT, classification TEXT, decision TEXT, tokens INTEGER DEFAULT 0,
        created INTEGER DEFAULT (unixepoch()))""")
    db.execute(
        "INSERT INTO webhook_analysis(delivery, number, state) VALUES(?,?,'QUEUED')",
        (delivery, number),
    )


def infer(database: Path, delivery: str, issue: Issue) -> None:
    model = None
    classification = None
    tokens = 0
    decision = "requires_human_review"
    state = "SCREENED"
    if not sensitive(issue):
        if not _slot.acquire(timeout=100):
            state = "BUSY"
        else:
            try:
                model = MODEL
                provider = Ollama(Settings(model=model))
                result = analyst(issue, provider)
                tokens = int(provider.usage["tokens"])
                classification = result.classification
                decision = result.decision
                state = "COMPLETED"
            except Exception:
                # Never log provider payloads or substitute synthetic success.
                state = "FAILED"
            finally:
                _slot.release()
    with closing(sqlite3.connect(database, timeout=10)) as db, db:
        db.execute(
            """UPDATE webhook_analysis SET state=?,model=?,classification=?,decision=?,tokens=?
                    WHERE delivery=?""",
            (state, model, classification, decision, tokens, delivery),
        )
        db.execute("UPDATE deliveries SET decision=? WHERE id=?", (decision, delivery))


def recent(database: Path) -> list[tuple[int, str, str, str, int]]:
    if not database.exists():
        return []
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute("""SELECT number,state,coalesce(classification,'-'),coalesce(decision,'-'),tokens
                FROM webhook_analysis ORDER BY rowid DESC LIMIT 5""").fetchall()
    except sqlite3.Error:
        return []
