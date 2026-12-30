"""Local model edits for the trusted subtraction example. No publication capability."""

import hashlib
import json
import os
from pathlib import Path
from time import time_ns
from typing import Any

import httpx

from .analysis import sensitive
from .domain import ExecutionState, Issue
from .observability import record, repo_id
from .patches import BENCHMARK, Change, canonical, rewrite
from .policy import load_policy, security_review
from .qa import BASE, CONSTANT, FIX, PARTIAL, verify
from .research import read, revision, safe
from .review import review
from .sandbox import REPO, REPO_ID, fetch, require
from .workflow import Store, execute

MODEL = "qwen2.5:7b"
FILE = "calculator.py"


def sandbox_issue(root: Path, number: int) -> Issue:
    sha = revision(root)
    require(bool(sha))
    with httpx.Client(base_url="https://api.github.com", trust_env=False, timeout=12) as client:
        repo = fetch(client, "")
        require(
            repo["id"] == REPO_ID
            and repo["full_name"] == REPO
            and repo["default_branch"] == "main"
            and repo["private"] is False
        )
        require(fetch(client, "/git/ref/heads/main")["object"]["sha"] == sha)
        require(fetch(client, f"/contents/{FILE}?ref={sha}", True).replace("\r\n", "\n") == BASE)
        data = fetch(client, f"/issues/{number}")
        require(data["number"] == number and data["state"] == "open" and "pull_request" not in data)
        return Issue(issue_number=number, title=data["title"], body=data["body"])


def guard(root: Path) -> None:
    policy = load_policy(root)
    require(
        safe(root)
        and policy.autonomy_level == 2
        and security_review(policy, FILE).status == "APPROVED"
    )
    require(read(root, Path(FILE), 64000).replace("\r\n", "\n") == BASE)


def generate(state: ExecutionState, transport: httpx.BaseTransport | None) -> Change:
    if not state.repository or not state.plan or state.plan.steps[:1] != [BENCHMARK]:
        raise ValueError("Missing supported plan")
    source = read(state.repository.root, Path(FILE), 64000).replace("\r\n", "\n")
    require(source == BASE)
    request = {
        "model": MODEL,
        "stream": False,
        "format": Change.model_json_schema(),
        "options": {"temperature": 0, "num_predict": 160, "num_ctx": 2048},
        "messages": [
            {
                "role": "system",
                "content": "Fix the arithmetic bug. Return a single minimal replacement in calculator.py. For before and after provide only the exact binary expression, without return, indentation or newline. Preserve operand order and variable names.",
            },
            {"role": "user", "content": json.dumps({"issue": state.plan.steps[0], FILE: source})},
        ],
    }
    with httpx.Client(transport=transport, trust_env=False, timeout=90) as client:
        data = (
            client.post("http://127.0.0.1:11434/api/chat", json=request).raise_for_status().json()
        )
    require(data["done"] is True and data.get("done_reason", "stop") == "stop")
    a, b = data["prompt_eval_count"], data["eval_count"]
    require(type(a) is int and type(b) is int and a > 0 and b > 0)
    state.usage = {"input_tokens": a, "output_tokens": b, "tokens": a + b}
    edit = Change.model_validate_json(data["message"]["content"])
    require(edit.path == FILE and rewrite(BASE, edit) in (FIX, PARTIAL, CONSTANT))
    return edit


def stamp(root: Path, issue: Issue, live: bool) -> str:
    return hashlib.sha256(
        json.dumps(
            [
                repo_id(root),
                revision(root),
                issue.model_dump_json(),
                live,
                canonical(FILE, BASE, FIX),
            ],
            ensure_ascii=True,
        ).encode()
    ).hexdigest()


def propose(
    root: Path,
    issue: Issue,
    store: Store,
    live: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    guard(root)
    require(
        not sensitive(issue)
        and not issue.comments
        and not issue.reproduction
        and issue.pull_request_number is None
        and "Reproduce: " + issue.body == BENCHMARK
    )
    before = stamp(root, issue, live)
    state = execute(issue, store, root)
    require(
        state.status == "COMPLETED"
        and bool(
            state.plan and state.plan.files[:1] == [FILE] and state.plan.steps[:1] == [BENCHMARK]
        )
    )
    start = time_ns()
    state.provider = "Ollama"
    state.model_name = MODEL
    stage = "PROPOSE"
    try:
        require(not store.cancelled(state.id))
        change = generate(state, transport)
        record(state, stage, start, "GENERATED")
        stage = "QA"
        start = time_ns()
        report = verify(state, change, limit=1)
        state.trace.tests = [report.baseline.status, *[a.result.status for a in report.attempts]]
        record(state, stage, start, report.status)
        require(report.status == "VERIFIED")
        stage = "REVIEW"
        start = time_ns()
        result = review(state, report, load_policy(root))
        state.trace.review = result.decision.status
        require(result.decision.status == "APPROVED")
        diff = report.attempts[0].patch.diff
        if live:
            require(issue.issue_number is not None)
            require(sandbox_issue(root, issue.issue_number or 0) == issue)
        guard(root)
        require(stamp(root, issue, live) == before)
        if os.getenv("AM_STORE_DIFFS") == "1":
            state.dashboard_diff = diff
        state.trace.files_changed = 1
        state.trace.lines_changed = 2
        state.proposal_digest = before
        state.sandbox_proposal = live
        state.status = "WAITING_FOR_APPROVAL"
        state.history.append(state.status)
        record(state, stage, start, state.status)
        store.db.execute("BEGIN IMMEDIATE")
        require(not store.cancelled(state.id))
        store.save(state)
    except Exception:
        state.status = "FAILED"
        state.proposal_digest = None
        state.trace.failure = stage
        state.history.append(state.status)
        record(state, stage, start, "FAILED")
        store.save(state)
        raise
    return {
        "id": state.id,
        "status": state.status,
        "model": MODEL,
        "usage": state.usage,
        "diff": diff,
        "tests": state.trace.tests,
        "review": state.trace.review,
        "publication_allowed": False,
    }


def decide(
    root: Path, key: str, store: Store, approve: bool, local_issue: Issue | None = None
) -> str:
    state = store.get(key)
    require(
        state.trace.repo_id == repo_id(root)
        and state.proposal_digest is not None
        and state.status == "WAITING_FOR_APPROVAL"
    )
    if approve:
        issue = (
            sandbox_issue(root, state.trace.issue_number or 0)
            if state.sandbox_proposal
            else local_issue
        )
        if not issue:
            raise ValueError("Missing issue")
        guard(root)
        require(stamp(root, issue, state.sandbox_proposal) == state.proposal_digest)
        require(state.trace.review == "APPROVED" and state.trace.tests == ["FAIL", "PASS"])
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        current = store.get(key)
        require(current == state and not store.cancelled(key))
        state.status = "APPROVED" if approve else "REJECTED"
        state.history.append(state.status)
        record(state, "HUMAN", time_ns(), state.status)
        store.save(state)
    return state.status
