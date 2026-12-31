"""Compare an approved Sandbox publication with public GitHub state."""

import re
from typing import Any

import httpx

from .drafts import BRANCH, equivalent, oid
from .proposals import FILE
from .qa import BASE
from .sandbox import REPO, REPO_ID, fetch, require


def sandbox_ci(head: str, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    """Inspect one Sandbox revision, requiring the phase 28 Actions job."""
    with httpx.Client(
        base_url="https://api.github.com", trust_env=False, timeout=10, transport=transport
    ) as client:
        require(fetch(client, "")["id"] == REPO_ID)
        summary = ci_summary(client, oid(head), arithmetic=True)
        return {"head": head, **summary, "writes": 0, "merge_allowed": False}


def ci_summary(client: httpx.Client, head: str, *, arithmetic: bool = False) -> dict[str, Any]:
    """Accept only a complete page of successful checks for the pinned commit."""
    path = f"/commits/{oid(head)}"
    checks = fetch(client, path + "/check-runs?filter=latest&per_page=100")
    combined = fetch(client, path + "/status?per_page=100")
    require(combined["sha"] == head)
    runs, statuses = checks["check_runs"], combined["statuses"]
    for response, entries in ((checks, runs), (combined, statuses)):
        require(
            isinstance(entries, list)
            and type(response["total_count"]) is int
            and response["total_count"] == len(entries) <= 100
        )
    signals = set()
    job_id = None
    job = "MISSING"
    if arithmetic:
        matches = [
            run
            for run in runs
            if run["name"] == "Signed subtraction" and run["app"]["slug"] == "github-actions"
        ]
        require(len(matches) <= 1)
        if matches:
            run = matches[0]
            job_id = run.get("id")
            job = (
                "PENDING"
                if run["status"] != "completed"
                else {"success": "PASSED", "failure": "FAILED"}.get(
                    run["conclusion"], "INCONCLUSIVE"
                )
            )
    for run in runs:
        require(run["head_sha"] == head)
        if run["status"] != "completed":
            signals.add("PENDING")
        elif run["conclusion"] == "success":
            signals.add("PASSED")
        elif run["conclusion"] in ("failure", "timed_out", "startup_failure"):
            signals.add("FAILED")
        else:
            signals.add("INCONCLUSIVE")
    states = {"success": "PASSED", "failure": "FAILED", "error": "FAILED", "pending": "PENDING"}
    if statuses:
        signals.add(states.get(combined["state"], "INCONCLUSIVE"))
        for status in statuses:
            signals.add(states.get(status["state"], "INCONCLUSIVE"))
    priority = ("FAILED", "PENDING", "INCONCLUSIVE", "PASSED")
    return {
        "ci": next((item for item in priority if item in signals), "NO_CHECKS"),
        **({"job_id": job_id} if arithmetic and type(job_id) is int else {}),
        **({"arithmetic": job} if arithmetic else {}),
        "check_runs": len(runs),
        "commit_statuses": len(statuses),
    }


def audit(
    record: dict[str, Any], transport: httpx.BaseTransport | None = None, *, ci: bool = False
) -> dict[str, Any]:
    base, head = oid(record["base"]), oid(record["head"])
    branch = BRANCH.format(number=1, base=base[:12])
    prefix = f"https://github.com/{REPO}/pull/"
    number = record["url"].removeprefix(prefix)
    require(record["url"] == prefix + number and bool(re.fullmatch("[1-9][0-9]{0,9}", number)))
    require(record["status"] == "CREATED" and record["branch"] == branch and base != head)
    result = {"url": record["url"], "base": base, "head": head, "writes": 0, "merge_allowed": False}
    with httpx.Client(
        base_url="https://api.github.com", trust_env=False, timeout=10, transport=transport
    ) as client:

        def check() -> str:
            pr = fetch(client, "/pulls/" + number)
            if pr["number"] != int(number) or pr["base"]["repo"]["id"] != REPO_ID:
                return "WRONG_TARGET"
            if pr["merged"] is True:
                return "MERGED"
            if pr["state"] != "open":
                return "CLOSED"
            if pr["draft"] is not True or pr["merged"] is not False:
                return "NOT_DRAFT"
            if (
                pr["base"]["ref"] != "main"
                or pr["base"]["sha"] != base
                or fetch(client, "/git/ref/heads/main")["object"]["sha"] != base
            ):
                return "BASE_CHANGED"
            tip = pr["head"]
            if (
                (tip["repo"] or {}).get("id") != REPO_ID
                or tip["ref"] != branch
                or tip["sha"] != head
            ):
                return "HEAD_CHANGED"
            if fetch(client, "/git/ref/heads/" + branch)["object"]["sha"] != head:
                return "HEAD_CHANGED"
            if ci:
                flag = pr.get("mergeable")
                result["conflicts"] = (
                    "NONE" if flag is True else "DETECTED" if flag is False else "UNKNOWN"
                )
            return "MATCH"

        status = check()
        if status == "MATCH":
            commit = fetch(client, "/git/commits/" + head)
            if (
                commit["sha"] != head
                or [p["sha"] for p in commit["parents"]] != [base]
                or fetch(client, f"/contents/{FILE}?ref={base}", True) != BASE
                or not equivalent(client, base, head)
            ):
                status = "CONTENT_CHANGED"
            else:
                if ci:
                    result.update(ci_summary(client, head))
                status = check()
                if ci and status == "MATCH":
                    result["draft"] = True
                    result["review_checks_passed"] = (
                        result["ci"] == "PASSED" and result["conflicts"] == "NONE"
                    )
                elif ci:
                    return {"status": status, "writes": 0, "merge_allowed": False}
        return dict(result, status=status)
