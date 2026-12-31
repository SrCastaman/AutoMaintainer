"""Authenticated local review of verified arithmetic proposals only."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from .ci_repair import job_issue
from .domain import ExecutionState
from .observability import repo_id
from .proposals import decide, guard, stamp
from .research import revision
from .sandbox import require
from .workflow import Store

PENDING = "WAITING_FOR_APPROVAL"


def verify(root: Path, job: int, head: str, state: ExecutionState) -> None:
    require(not state.sandbox_proposal and state.trace.repo_id == repo_id(root))
    require(state.trace.review == "APPROVED" and state.trace.tests == ["FAIL", "PASS"])
    guard(root)
    require(revision(root) == head and stamp(root, job_issue(job), False) == state.proposal_digest)


def reviews(path: Path | None, root: Path | None) -> list[dict[str, Any]]:
    if not path or not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ci_jobs'"
        ).fetchone():
            return []
        rows = db.execute(
            """SELECT job,head,proposal,payload,cancelled FROM ci_jobs
            LEFT JOIN runs ON runs.id=ci_jobs.proposal WHERE state=?
            ORDER BY ci_jobs.rowid DESC LIMIT 20""",
            (PENDING,),
        ).fetchall()
    result = []
    for job, head, key, payload, cancelled in rows:
        if not (
            type(job) is int
            and job > 0
            and re.fullmatch("[a-f0-9]{40}", head)
            and re.fullmatch("[a-f0-9]{32}", key)
        ):
            continue
        row: dict[str, Any] = {
            "job": job,
            "head": head,
            "key": key,
            "status": "UNAVAILABLE",
            "verified": False,
            "configured": root is not None,
        }
        result.append(row)
        try:
            state = ExecutionState.model_validate_json(payload)
            require(
                state.id == key
                and not cancelled
                and state.status in (PENDING, "APPROVED", "REJECTED")
            )
            row["status"] = state.status
            if root:
                verify(root, job, head, state)
                row["verified"] = True
        except (ValueError, OSError, TypeError):
            continue
    return result


def decide_job(path: Path, root: Path, job: int, key: str, approve: bool) -> str:
    require(bool(re.fullmatch("[a-f0-9]{32}", key)))
    with closing(Store(path)) as store:
        rows = store.db.execute(
            "SELECT head FROM ci_jobs WHERE job=? AND proposal=? AND state=?", (job, key, PENDING)
        ).fetchall()
        require(len(rows) == 1)
        state = store.get(key)
        require(state.id == key and state.status == PENDING)
        verify(root, job, rows[0][0], state)
        return decide(root, key, store, approve, job_issue(job))
