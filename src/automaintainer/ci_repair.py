"""Reproduce the known Sandbox arithmetic failure at an immutable revision."""

import hashlib
from pathlib import Path
from typing import Any

import httpx

from .audit_draft import ci_summary
from .domain import Issue
from .drafts import oid
from .patches import BENCHMARK
from .proposals import guard, propose
from .qa import BASE
from .research import revision
from .sandbox import REPO_ID, fetch, require
from .workflow import Store

WORKFLOW = "57e50c64f35993e52e8614b239e4d56d53f0cc65351de902777eb32623cd0163"
STEP = "Check four cases without importing repository code"


def job_issue(job_id: int) -> Issue:
    return Issue(
        title=f"Incorrect subtract result in CI job {job_id}",
        body=BENCHMARK.removeprefix("Reproduce: "),
    )


def repair(
    root: Path,
    store: Store,
    github: httpx.BaseTransport | None = None,
    model: httpx.BaseTransport | None = None,
    *,
    expected_job: tuple[str, int] | None = None,
) -> dict[str, Any]:
    head = oid(revision(root) or "")
    with httpx.Client(
        base_url="https://api.github.com", trust_env=False, timeout=12, transport=github
    ) as client:
        require(fetch(client, "")["id"] == REPO_ID)
        summary = ci_summary(client, head, arithmetic=True)
        if expected_job:
            require((head, summary.get("job_id")) == expected_job)
        if summary["arithmetic"] != "FAILED":
            return {**summary, "head": head, "status": "NO_PROPOSAL", "publication_allowed": False}
        job_id = summary["job_id"]
        require(type(job_id) is int and job_id > 0)
        job = fetch(client, f"/actions/jobs/{job_id}")
        require(
            job["id"] == job_id
            and job["head_sha"] == head
            and job["head_branch"] == "automaintainer/phase28-ci"
            and job["workflow_name"] == "Sandbox arithmetic"
            and job["conclusion"] == "failure"
        )
        require(
            [step["name"] for step in job["steps"] if step["conclusion"] == "failure"] == [STEP]
        )
        if expected_job:
            run_id = job["run_id"]
            require(type(run_id) is int and run_id > 0)
            run = fetch(client, f"/actions/runs/{run_id}")
            require(
                run["id"] == run_id
                and run["head_sha"] == head
                and run["event"] == "push"
                and run["path"] == ".github/workflows/calculator.yml"
                and run["actor"]["id"] == 58089737
                and run["head_repository"]["id"] == REPO_ID
            )
        workflow = fetch(client, f"/contents/.github/workflows/calculator.yml?ref={head}", True)
        require(hashlib.sha256(workflow.encode()).hexdigest() == WORKFLOW)
        require(fetch(client, f"/contents/calculator.py?ref={head}", True) == BASE)
        guard(root)
        require(revision(root) == head)
        issue = job_issue(job_id)

        def confirm() -> None:
            require(ci_summary(client, head, arithmetic=True) == summary and revision(root) == head)

        proposal = propose(root, issue, store, transport=model, confirm=confirm)
        return {
            **summary,
            "head": head,
            "diagnosis": "subtract adds the operands instead of subtracting",
            "issue": issue.model_dump(exclude_defaults=True),
            **proposal,
        }
