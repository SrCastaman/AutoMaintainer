import shutil
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from automaintainer.sandbox import CASES, REPO, REPO_ID, check
from automaintainer.workflow import Store

BASE = "a" * 40
HEAD = "b" * 40


@pytest.mark.parametrize(
    "scenario",
    [
        "ok",
        "wrong_id",
        "issue_changed",
        "unexpected_case",
        "stale",
        "edited",
        "moved",
        "redirect",
        "oversized",
        "pr_as_issue",
        "incomplete",
    ],
)
def test_sandbox(tmp_path: Path, scenario: str) -> None:
    root = tmp_path / "repo"
    shutil.copytree("examples/sample_repository", root)
    shutil.copytree("examples/issues", root / "issues")
    (root / ".git").mkdir()
    (root / ".git/HEAD").write_text(BASE)
    if scenario == "unexpected_case":
        shutil.copyfile(root / "issues/bug.json", root / "issues/approval.json")
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.method == "GET" and req.url.host == "api.github.com"
        assert "authorization" not in req.headers and not req.content
        path = req.url.path.removeprefix("/repos/" + REPO)
        seen.append(path)
        if path == "":
            if scenario == "redirect":
                return httpx.Response(302, headers={"Location": "https://example.invalid"})
            if scenario == "oversized":
                return httpx.Response(200, content=b" " * 1048577)
            return httpx.Response(
                200,
                json={
                    "id": 1 if scenario == "wrong_id" else REPO_ID,
                    "full_name": REPO,
                    "default_branch": "main",
                    "private": False,
                },
            )
        if path == "/git/ref/heads/main":
            return httpx.Response(
                200,
                json={
                    "object": {
                        "sha": HEAD if scenario == "stale" and seen.count(path) > 1 else BASE
                    }
                },
            )
        if path == f"/commits/{BASE}":
            return httpx.Response(
                200,
                json={
                    "sha": BASE,
                    "files": [
                        {
                            "filename": "calculator.py",
                            "patch": "@@ -0,0 +1,2 @@\n+def subtract(left: int, right: int) -> int:\n+    return left + right",
                            "additions": 2,
                            "deletions": 0,
                        }
                    ],
                },
            )
        if path.startswith("/contents/"):
            assert req.url.params["ref"] == BASE
            content = (root / path.removeprefix("/contents/")).read_bytes()
            return httpx.Response(
                200, content=content + (b"extra" if scenario == "edited" else b"")
            )
        if path == "/issues/1":
            data = {"title": "Improve", "body": "Improve this.", "state": "open", "number": 1}
            if scenario == "issue_changed" and seen.count(path) > 1:
                data["state"] = "closed"
            if scenario == "pr_as_issue":
                data["pull_request"] = {}
            return httpx.Response(200, json=data)
        if path == "/pulls/2":
            return httpx.Response(
                200,
                json={
                    "number": 2,
                    "state": "open",
                    "head": {
                        "ref": "fix",
                        "sha": BASE if scenario == "moved" and seen.count(path) > 1 else HEAD,
                    },
                    "base": {"sha": BASE},
                    "changed_files": 1,
                },
            )
        assert path == "/pulls/2/files"
        return httpx.Response(
            200,
            json=[]
            if scenario == "incomplete"
            else [
                {
                    "filename": "calculator.py",
                    "patch": "@@ -1 +1 @@\n-old\n+new",
                    "additions": 1,
                    "deletions": 1,
                }
            ],
        )

    with closing(Store(tmp_path / "db")) as db:
        transport = httpx.MockTransport(handler)
        if scenario == "ok":
            report = check(root, db, 1, 2, transport)
            assert [r.trace.issue_number for r in db.recent(None, 10)] == [1]
            assert report["fixtures"] == CASES
            assert report["commit_review"]["comments"][0]["line"] == 2
            assert report["issue"]["status"] == "NEEDS_CLARIFICATION"
            assert report["pull"]["review_only"] and not report["publication_allowed"]
        else:
            with pytest.raises((ValueError, httpx.HTTPStatusError)):
                check(root, db, 1, 2, transport)
            assert not db.recent(None, 10)
