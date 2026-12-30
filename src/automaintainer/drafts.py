"""Explicit, read-first draft publication for the designated public Sandbox."""

import os
import re
from pathlib import Path
from typing import Any

import httpx

from .domain import ExecutionState, Issue, Repository
from .observability import repo_id
from .patches import BENCHMARK, Change
from .policy import load_policy, security_review
from .proposals import FILE, guard, stamp
from .qa import BASE, FIX, verify
from .research import revision
from .review import review
from .sandbox import REPO, REPO_ID, fetch, require
from .workflow import Store

BRANCH = "automaintainer/issue-{number}-{base}"
TITLE = "Fix signed subtraction in calculator.py"


def oid(value: str) -> str:
    require(bool(re.fullmatch("[0-9a-f]{40}", value)))
    return value


def approved(store: Store, key: str, root: Path) -> ExecutionState:
    state = store.get(key)
    require(
        bool(re.fullmatch("[0-9a-f]{32}", key))
        and key == state.id
        and state.sandbox_proposal
        and bool(state.proposal_digest)
        and state.status == state.trace.outcome == state.trace.review == "APPROVED"
        and state.trace.repo_id == repo_id(root)
        and state.trace.tests == ["FAIL", "PASS"]
        and bool(state.trace.spans)
        and state.trace.spans[-1].agent == "HUMAN"
        and state.trace.spans[-1].outcome == "APPROVED"
        and not store.cancelled(key)
    )
    guard(root)
    return state


def current(
    client: httpx.Client, root: Path, state: ExecutionState, base: str, number: int
) -> None:
    repo = fetch(client, "")
    require(
        repo["id"] == REPO_ID
        and repo["full_name"] == REPO
        and repo["default_branch"] == "main"
        and repo["private"] is False
        and not repo["archived"]
    )
    data = fetch(client, f"/issues/{number}")
    require(data["number"] == number and data["state"] == "open" and "pull_request" not in data)
    issue = Issue(issue_number=number, title=data["title"], body=data["body"])
    require(
        "Reproduce: " + issue.body == BENCHMARK
        and stamp(root, issue, True) == state.proposal_digest
    )
    require(revision(root) == base == fetch(client, "/git/ref/heads/main")["object"]["sha"])


def tree(client: httpx.Client, sha: str) -> dict[str, tuple[str, str, str]]:
    data = fetch(client, "/git/trees/" + oid(sha))
    require(data["truncated"] is False)
    entries = {r["path"]: (r["mode"], r["type"], oid(r["sha"])) for r in data["tree"]}
    require(len(entries) == len(data["tree"]) and entries[FILE][:2] == ("100644", "blob"))
    return entries


def equivalent(client: httpx.Client, base: str, head: str) -> bool:
    original = tree(client, base)
    changed = tree(client, head)
    if changed.pop(FILE) == original.pop(FILE) or original != changed:
        return False
    return bool(fetch(client, f"/contents/{FILE}?ref={head}", True) == FIX)


def existing(client: httpx.Client, base: str, branch: str) -> tuple[int, str] | None:
    pulls = fetch(client, "/pulls?state=all&base=main&per_page=100")
    require(isinstance(pulls, list) and len(pulls) < 100)
    for row in pulls:
        head = row["head"]
        if (head.get("repo") or {}).get("id") != REPO_ID:
            continue
        own = head["ref"] == branch
        if row["state"] != "open" or row["base"]["sha"] != base:
            require(not own)
            continue
        if equivalent(client, base, oid(head["sha"])):
            number = int(row["number"])
            live = fetch(client, f"/pulls/{number}")
            require(
                live["head"]["sha"] == head["sha"]
                and live["base"]["sha"] == base
                and live["state"] == "open"
                and live["base"]["ref"] == "main"
            )
            require(live["head"]["repo"]["id"] == REPO_ID and live["head"]["ref"] == head["ref"])
            return number, head["ref"]
        require(not own)
    return None


def draft(
    root: Path,
    store: Store,
    key: str,
    publish: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    state = approved(store, key, root)
    number = state.trace.issue_number
    if number is None or number < 1:
        raise ValueError("Missing issue")
    base = oid(revision(root) or "")
    branch = BRANCH.format(number=number, base=base[:12])
    result: dict[str, Any] = {
        "repository": REPO,
        "issue": number,
        "base": base,
        "branch": branch,
        "merge_allowed": False,
        "writes": 0,
    }

    def linked(status: str, n: int) -> dict[str, Any]:
        return {**result, "status": status, "url": f"https://github.com/{REPO}/pull/{n}"}

    # Reconstruct the one trusted fixture from the approval, never from arbitrary stored text.
    run = state.model_copy(
        update={"status": "COMPLETED", "repository": Repository(root=root.resolve(), revision=base)}
    )
    report = verify(run, Change(path=FILE, before="left + right", after="left - right"), limit=1)
    require(review(run, report, load_policy(root)).decision.status == "APPROVED")
    diff = report.attempts[0].patch.diff
    require(not state.dashboard_diff or state.dashboard_diff == diff)
    result["checks_passed"] = 4
    with httpx.Client(
        base_url="https://api.github.com",
        transport=transport,
        trust_env=False,
        follow_redirects=False,
        timeout=12,
    ) as client:
        # Use the authorized session for preflight as well as writes during publication.
        token = os.environ.get("AM_SANDBOX_TOKEN") if publish else None
        if token:
            client.headers.update({"Authorization": "Bearer " + token})
        current(client, root, state, base, number)
        require(fetch(client, f"/contents/{FILE}?ref={base}", True) == BASE)
        found = existing(client, base, branch)
        if found is not None:
            current(client, root, state, base, number)
            result["branch"] = found[1]
            return linked("EXISTING", found[0])
        if not publish:
            return {**result, "status": "PREVIEW", "diff": diff}
        if not token:
            raise ValueError("Missing dedicated token")

        def post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
            require(approved(store, key, root) == state)
            require(
                not (root / ".automaintainer.yml").exists()
                and security_review(load_policy(root), FILE, diff).status == "APPROVED"
            )
            response = client.post(f"/repos/{REPO}" + path, json=payload)
            response.raise_for_status()
            value = response.json()
            require(isinstance(value, dict))
            result["writes"] += 1
            return dict(value)

        refpath = "/git/ref/heads/" + branch

        def ref() -> str | None:
            try:
                value = fetch(client, refpath)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    return None
                raise
            require(value["ref"] == "refs/heads/" + branch and value["object"]["type"] == "commit")
            return oid(value["object"]["sha"])

        head = ref()
        missing = head is None
        message = f"{TITLE} (#{number})"
        if head is None:
            parent = fetch(client, "/git/commits/" + base)
            require(parent["sha"] == base)
            tree(client, base)
            new_tree = post(
                "/git/trees",
                {
                    "base_tree": oid(parent["tree"]["sha"]),
                    "tree": [{"path": FILE, "mode": "100644", "type": "blob", "content": FIX}],
                },
            )
            commit = post(
                "/git/commits",
                {"message": message, "tree": oid(new_tree["sha"]), "parents": [base]},
            )
            head = oid(commit["sha"])
        commit = fetch(client, "/git/commits/" + head)
        require(
            commit["message"] == message
            and [p["sha"] for p in commit["parents"]] == [base]
            and equivalent(client, base, head)
        )
        if missing:
            current(client, root, state, base, number)
            post("/git/refs", {"ref": "refs/heads/" + branch, "sha": head})
        require(ref() == head)
        found = existing(client, base, branch)
        if found is not None:
            result["branch"] = found[1]
            return linked("EXISTING", found[0])
        current(client, root, state, base, number)
        require(ref() == head)
        pr = post(
            "/pulls",
            {
                "title": TITLE,
                "head": branch,
                "base": "main",
                "draft": True,
                "body": f"Refs #{number}. Restore signed subtraction. Four local checks passed. Please review before merging.",
            },
        )
        require(
            pr["draft"] is True
            and pr["base"]["sha"] == base
            and pr["base"]["ref"] == "main"
            and pr["head"]["sha"] == head
            and pr["head"]["ref"] == branch
            and pr["head"]["repo"]["id"] == REPO_ID
        )
        return linked("CREATED", int(pr["number"]))
