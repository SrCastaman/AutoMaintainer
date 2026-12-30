"""Compare an approved Sandbox publication with public GitHub state."""

import re
from typing import Any

import httpx

from .drafts import BRANCH, equivalent, oid
from .proposals import FILE
from .qa import BASE
from .sandbox import REPO, REPO_ID, fetch, require


def audit(record: dict[str, Any], transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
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
                status = check()
        return dict(result, status=status)
