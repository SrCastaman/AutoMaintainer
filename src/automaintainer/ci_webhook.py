"""Opt-in dispatch for a signed Sandbox Actions failure."""

import hashlib
import sqlite3
from contextlib import closing
from typing import Any

import httpx

from .ci_repair import repair
from .drafts import oid
from .github import Denied, GitHub, Settings
from .research import revision
from .sandbox import REPO, REPO_ID
from .workflow import Store


def enqueue(
    config: Settings, data: dict[str, Any], sender: int, login: str, delivery: str, raw: bytes
) -> dict[str, Any]:
    root = config.ci_checkout
    if not root or not config.webhook_ollama or data["action"] != "completed":
        return {"status": "IGNORED"}
    if (config.repository, config.repository_id, sender, login) != (
        REPO,
        REPO_ID,
        58089737,
        "SrCastaman",
    ):
        raise Denied
    job = data["workflow_job"]
    if (job["status"], job["conclusion"], job["name"], job["head_branch"]) != (
        "completed",
        "failure",
        "Signed subtraction",
        "automaintainer/phase28-ci",
    ):
        return {"status": "IGNORED"}
    head = oid(job["head_sha"])
    number = job["id"]
    if type(number) is not int or not 0 < number < 2**63:
        raise ValueError
    if config.database.resolve().is_relative_to(root.resolve()):
        raise Denied
    if revision(root) != head:
        return {"status": "CANCELLED"}
    with closing(sqlite3.connect(config.database)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS deliveries (id TEXT PRIMARY KEY, digest TEXT UNIQUE, decision TEXT)"
        )
        db.execute("""CREATE TABLE IF NOT EXISTS ci_jobs(
        delivery TEXT PRIMARY KEY,installation INTEGER,job INTEGER,head TEXT,state TEXT,proposal TEXT,
        UNIQUE(installation,job))""")
        if not db.execute(
            "INSERT OR IGNORE INTO deliveries VALUES(?,?,?)",
            (delivery, hashlib.sha256(raw).hexdigest(), "QUEUED"),
        ).rowcount:
            return {"status": "DUPLICATE"}
        if not db.execute(
            "INSERT OR IGNORE INTO ci_jobs VALUES(?,?,?,?,'QUEUED',NULL)",
            (delivery, config.installation_id, number, head),
        ).rowcount:
            db.execute("UPDATE deliveries SET decision='DUPLICATE' WHERE id=?", (delivery,))
            return {"status": "DUPLICATE"}
    return {"status": "QUEUED", "dry_run": True, "publication_allowed": False}


def consume(db: sqlite3.Connection, api: GitHub) -> None:
    """Called under the shared worker lock. Never regenerate interrupted work."""
    config = api.config
    root = config.ci_checkout
    if (
        not root
        or config.repository != REPO
        or config.repository_id != REPO_ID
        or config.database.resolve().is_relative_to(root.resolve())
    ):
        return
    rows = db.execute(
        "SELECT delivery,job,head,state FROM ci_jobs WHERE installation=? AND state IN ('QUEUED','RUNNING') ORDER BY rowid LIMIT 8",
        (config.installation_id,),
    ).fetchall()
    for delivery, job, head, state in rows:
        result_id = None
        outcome = "INTERRUPTED"
        if state == "QUEUED":
            with db:
                db.execute("UPDATE ci_jobs SET state='RUNNING' WHERE delivery=?", (delivery,))
            try:
                if revision(root) != head:
                    outcome = "CANCELLED"
                else:
                    with closing(Store(config.database)) as store:
                        result = repair(root, store, api.transport, expected_job=(head, job))
                    outcome = result["status"]
                    result_id = result.get("id")
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                IndexError,
                httpx.HTTPError,
                sqlite3.Error,
            ):
                outcome = "FAILED"
        with db:
            db.execute(
                "UPDATE ci_jobs SET state=?,proposal=? WHERE delivery=?",
                (outcome, result_id, delivery),
            )
            db.execute("UPDATE deliveries SET decision=? WHERE id=?", (outcome, delivery))
