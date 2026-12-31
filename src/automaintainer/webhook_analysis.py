"""Persist job references and recover authenticated GitHub analyses without raw prompts."""

import hashlib
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx

from .analysis import analyst, sensitive
from .domain import Issue
from .github import Denied, GitHub, InvalidIssue, Superseded, Unavailable
from .ollama import Ollama, Settings
from .screening import unsafe_context

MODEL = "qwen2.5:7b"


def fingerprint(issue: Issue) -> str:
    return hashlib.sha256(issue.model_dump_json().encode()).hexdigest()


def reserve(
    db: sqlite3.Connection,
    delivery: str,
    number: int,
    api: GitHub,
    login: str,
    actor: int,
    issue: Issue,
    base: str | None,
    head: str | None,
) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS webhook_analysis (
        delivery TEXT PRIMARY KEY, number INTEGER NOT NULL, state TEXT NOT NULL,
        model TEXT, classification TEXT, decision TEXT, tokens INTEGER DEFAULT 0,
        created INTEGER DEFAULT (unixepoch()))""")
    db.execute("""CREATE TABLE IF NOT EXISTS webhook_jobs(
        delivery TEXT PRIMARY KEY,repo INTEGER,installation INTEGER,login TEXT,actor INTEGER,
        fingerprint TEXT,base TEXT,head TEXT,attempts INTEGER DEFAULT 0,conclusion TEXT)""")
    db.execute(
        "INSERT INTO webhook_analysis(delivery, number, state) VALUES(?,?,'QUEUED')",
        (delivery, number),
    )
    db.execute(
        """INSERT INTO webhook_jobs(delivery,repo,installation,login,actor,fingerprint,base,head)
       VALUES(?,?,?,?,?,?,?,?)""",
        (
            delivery,
            api.config.repository_id,
            api.config.installation_id,
            login,
            actor,
            fingerprint(issue),
            base,
            head,
        ),
    )


def has_table(db: sqlite3.Connection, name: str) -> bool:
    return (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
        is not None
    )


def start_worker(api: GitHub) -> threading.Event:
    stop = threading.Event()

    def poll() -> None:
        while not stop.is_set():
            try:
                drain(api)
            except sqlite3.Error:
                # A temporary database lock must not disable later recovery.
                pass
            stop.wait(30)

    threading.Thread(target=poll, daemon=True).start()
    return stop


def drain(api: GitHub, fresh: str | None = None, issue: Issue | None = None) -> None:
    path = api.config.database
    if not path.exists():
        return
    # A separate SQLite writer lock is released by the OS on process exit.
    # The main database stays writable during network and inference calls.
    with (
        closing(sqlite3.connect(str(path) + ".worker", timeout=0)) as guard,
        closing(sqlite3.connect(path, timeout=10)) as db,
    ):
        try:
            guard.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            return
        if api.config.ci_checkout and api.config.webhook_ollama and has_table(db, "ci_jobs"):
            from .ci_webhook import consume

            consume(db, api)
        if not has_table(db, "webhook_jobs"):
            return
        db.row_factory = sqlite3.Row
        jobs = db.execute(
            """SELECT j.*,a.number FROM webhook_jobs j JOIN webhook_analysis a USING(delivery)
            WHERE a.state IN ('QUEUED','RUNNING','RETRY') AND repo=? AND installation=?
            ORDER BY a.rowid""",
            (api.config.repository_id, api.config.installation_id),
        ).fetchall()
        for job in jobs:
            run_job(db, api, job, issue if job["delivery"] == fresh else None)


def run_job(db: sqlite3.Connection, api: GitHub, job: sqlite3.Row, issue: Issue | None) -> None:
    delivery = job["delivery"]
    with db:
        db.execute("UPDATE webhook_analysis SET state='RUNNING' WHERE delivery=?", (delivery,))
        db.execute(
            "UPDATE webhook_jobs SET attempts=min(3,attempts+1) WHERE delivery=?", (delivery,)
        )
    model = None
    classification = None
    conclusion = None
    tokens = 0
    decision = "requires_human_review"
    try:
        if job["attempts"] >= 3:
            raise RuntimeError
        if issue is None:
            issue, review = api.retrieve(
                job["login"], job["actor"], job["number"], job["head"] is not None
            )
            if (
                fingerprint(issue) != job["fingerprint"]
                or (review.base if review else None) != job["base"]
                or (review.head if review else None) != job["head"]
            ):
                raise Superseded
        if sensitive(issue):
            state = "SCREENED"
        else:
            model = MODEL
            provider = Ollama(Settings(model=model))
            result = analyst(issue, provider)
            tokens = int(provider.usage["tokens"])
            classification = result.classification
            decision = result.decision
            text = result.reasoning_summary
            if decision != "requires_human_review" and not unsafe_context(text):
                conclusion = text[:600]
            state = "COMPLETED"
    except (Denied, InvalidIssue, Superseded):
        state = "STALE"
    except (Unavailable, httpx.TransportError, TimeoutError, ConnectionError):
        state = "RETRY" if job["attempts"] < 2 else "FAILED"
    except Exception:
        state = "FAILED"
    with db:
        db.execute(
            """UPDATE webhook_analysis SET state=?,model=?,classification=?,decision=?,tokens=?
                    WHERE delivery=?""",
            (state, model, classification, decision, tokens, delivery),
        )
        db.execute("UPDATE deliveries SET decision=? WHERE id=?", (decision, delivery))
        if state != "RETRY":
            db.execute(
                "UPDATE webhook_jobs SET login=NULL,actor=NULL,fingerprint=NULL,conclusion=? WHERE delivery=?",
                (conclusion, delivery),
            )


def dashboard_rows(path: Path | None) -> list[dict[str, Any]]:
    if path is None or not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not has_table(db, "webhook_analysis"):
            return []
        db.row_factory = sqlite3.Row
        if has_table(db, "webhook_jobs"):
            rows = db.execute("""SELECT a.rowid AS id, a.number, a.state, a.model,
                a.classification, a.decision, a.tokens, a.created, j.conclusion, j.attempts,
                CASE WHEN j.delivery IS NULL THEN NULL WHEN j.head IS NULL THEN 'Issue'
                ELSE 'PR' END AS kind FROM webhook_analysis a
                LEFT JOIN webhook_jobs j USING(delivery) ORDER BY a.rowid DESC LIMIT 100""")
        else:
            rows = db.execute("""SELECT rowid AS id, number, state, model, classification,
                decision, tokens, created, NULL AS conclusion, 0 AS attempts, NULL AS kind
                FROM webhook_analysis ORDER BY rowid DESC LIMIT 100""")
        results = []
        for row in rows:
            item = dict(row)
            if not item["kind"] and item["state"] == "QUEUED":
                item["state"] = "LEGACY"
            if item["conclusion"] and unsafe_context(item["conclusion"]):
                item["conclusion"] = None
            results.append(item)
        return results


def recent(database: Path) -> list[tuple[int, str, str, str, int]]:
    if not database.exists():
        return []
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute("""SELECT number,state,coalesce(classification,'-'),coalesce(decision,'-'),tokens
                FROM webhook_analysis ORDER BY rowid DESC LIMIT 5""").fetchall()
    except sqlite3.Error:
        return []
