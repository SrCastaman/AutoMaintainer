"""Unauthenticated, read-only validation of the designated public sandbox."""

import json
import re
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx

from .domain import Issue
from .pull_review import FileChange, Snapshot, inspect_files, inspect_pr
from .research import read, revision
from .workflow import Store, execute

REPO = "SrCastaman/AutoMaintainer-Sandbox"
REPO_ID = 1518286573
CASES = {
    "bug": "COMPLETED",
    "feature": "COMPLETED",
    "ambiguous": "NEEDS_CLARIFICATION",
    "infeasible": "REJECTED",
    "approval": "WAITING_FOR_APPROVAL",
}


def fetch(client: httpx.Client, path: str, raw: bool = False) -> Any:
    with client.stream(
        "GET",
        f"/repos/{REPO}{path}",
        headers={
            "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json"
        },
    ) as response:
        response.raise_for_status()
        data = bytearray()
        for block in response.iter_bytes(65536):
            if len(data) + len(block) > 1048576:
                raise ValueError("Oversized sandbox response")
            data.extend(block)
        return data.decode("utf8") if raw else json.loads(data)


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("Unexpected sandbox identity, revision or data")


def changes(files: list[dict[str, Any]]) -> list[FileChange]:
    return [
        FileChange(
            filename=f["filename"],
            patch=f.get("patch"),
            additions=f["additions"],
            deletions=f["deletions"],
        )
        for f in files
    ]


def check(
    root: Path,
    store: Store,
    issue: int | None = None,
    pull: int | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    sha = revision(root)
    if not sha:
        raise ValueError("Missing checkout revision")
    with httpx.Client(
        base_url="https://api.github.com",
        transport=transport,
        trust_env=False,
        follow_redirects=False,
        timeout=12,
    ) as client:
        repo = fetch(client, "")
        require(
            repo["id"] == REPO_ID
            and repo["full_name"] == REPO
            and repo["default_branch"] == "main"
            and repo["private"] is False
        )
        require(fetch(client, "/git/ref/heads/main")["object"]["sha"] == sha)
        commit = fetch(client, f"/commits/{sha}")
        require(
            commit["sha"] == sha
            and isinstance(commit["files"], list)
            and len(commit["files"]) <= 100
        )
        inspected = inspect_files(sha, changes(commit["files"]))
        cases = {}
        for path in [
            "calculator.py",
            "test_calculator.py",
            *[f"issues/{case}.json" for case in CASES],
        ]:
            source = fetch(client, f"/contents/{path}?ref={sha}", True)
            require(
                bool(source)
                and read(root, Path(path), 64000).replace("\r\n", "\n")
                == source.replace("\r\n", "\n")
            )
            if path.startswith("issues/"):
                cases[Path(path).stem] = Issue.model_validate_json(source)
        report: dict[str, Any] = {
            "repository": REPO,
            "base": sha,
            "publication_allowed": False,
            "fixtures": {},
            "commit_review": {
                "files": len(commit["files"]),
                "comments": [c.model_dump() for c in inspected.comments],
                "skipped": len(inspected.skipped),
            },
        }
        if issue is not None:
            data = fetch(client, f"/issues/{issue}")
            require(
                data["number"] == issue and "pull_request" not in data and data["state"] == "open"
            )
            live_issue = Issue(issue_number=issue, title=data["title"], body=data["body"])
        if pull is not None:
            path = f"/pulls/{pull}"
            pr = fetch(client, path)
            head = pr["head"]["sha"]
            require(
                pr["number"] == pull
                and pr["state"] == "open"
                and pr["base"]["sha"] == sha
                and bool(re.fullmatch("[0-9a-f]{40}", head))
            )
            files = fetch(client, path + "/files?per_page=100")
            require(
                isinstance(files, list)
                and len(files) == pr["changed_files"]
                and 0 < len(files) <= 100
            )
            snapshot = Snapshot(
                number=pull,
                head=head,
                branch=pr["head"]["ref"],
                external=True,
                files=changes(files),
            )
            findings = inspect_pr(snapshot)
            report["pull"] = {
                "number": pull,
                "head": head,
                "draft": pr.get("draft"),
                "merged": pr.get("merged"),
                "changed_files": len(files),
                "comments": len(findings.comments),
                "skipped": len(findings.skipped),
                "review_only": True,
            }
        # Only commit a final live snapshot after checking every result and remote revision.
        with closing(Store(Path(":memory:"))) as staging:
            for name, item in cases.items():
                state = execute(item, staging, root)
                report["fixtures"][name] = state.status
                require(state.status == CASES[name])
                if name == "bug":
                    require(bool(state.plan and state.plan.files[0] == "calculator.py"))
            if issue is not None:
                live = execute(live_issue, staging, root)
                require(live.status not in {"FAILED", "TIMEOUT", "CANCELLED"})
                current = fetch(client, f"/issues/{issue}")
                require(
                    "pull_request" not in current
                    and all(
                        current.get(k) == data.get(k)
                        for k in ("number", "state", "title", "body", "updated_at")
                    )
                )
                report["issue"] = {
                    "number": issue,
                    "status": live.status,
                    "files": live.plan.files if live.plan else [],
                }
            if pull is not None:
                latest = fetch(client, f"/pulls/{pull}")
                require(
                    latest["number"] == pull
                    and latest["state"] == "open"
                    and latest["head"]["sha"] == head
                    and latest["base"]["sha"] == sha
                    and latest.get("draft") == pr.get("draft")
                )
            require(fetch(client, "/git/ref/heads/main")["object"]["sha"] == sha == revision(root))
            if issue is not None:
                store.save(live)
        return report
