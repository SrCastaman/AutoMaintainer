import json

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer.audit_draft import audit, ci_summary
from automaintainer.cli import app
from automaintainer.qa import BASE, FIX
from automaintainer.sandbox import REPO, REPO_ID

A = "a" * 40
B = "b" * 40
BR = "automaintainer/issue-1-" + A[:12]
RECORD = {
    "base": A,
    "head": B,
    "branch": BR,
    "status": "CREATED",
    "url": f"https://github.com/{REPO}/pull/3",
}


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("normal", "MATCH"),
        ("ci_pass", "MATCH"),
        ("ci_conflict", "MATCH"),
        ("ci_unknown", "MATCH"),
        ("ci_move", "BASE_CHANGED"),
        ("closed", "CLOSED"),
        ("merged", "MERGED"),
        ("ready", "NOT_DRAFT"),
        ("move", "BASE_CHANGED"),
        ("fork", "HEAD_CHANGED"),
        ("force", "HEAD_CHANGED"),
        ("extra", "CONTENT_CHANGED"),
        ("parent", "CONTENT_CHANGED"),
        ("wrong", "CONTENT_CHANGED"),
        ("target", "WRONG_TARGET"),
    ],
)
def test_audit(mode, expected, monkeypatch):
    monkeypatch.setenv("AM_SANDBOX_TOKEN", "unused")
    reads = 0

    def request(req):
        nonlocal reads
        assert req.method == "GET" and "authorization" not in req.headers
        assert req.url.host == "api.github.com"
        path = req.url.path.removeprefix("/repos/" + REPO)
        if path == f"/commits/{B}/check-runs":
            assert mode.startswith("ci_")
            return httpx.Response(200, json={"check_runs": [], "total_count": 0})
        if path == f"/commits/{B}/status":
            return httpx.Response(
                200,
                json={
                    "sha": B,
                    "statuses": [{"state": "success"}],
                    "total_count": 1,
                    "state": "success",
                },
            )
        if path == "/pulls/3":
            reads += 1
            return httpx.Response(
                200,
                json={
                    "number": 3,
                    "mergeable": None if mode == "ci_unknown" else mode != "ci_conflict",
                    "state": "closed" if mode == "closed" else "open",
                    "merged": mode == "merged",
                    "draft": mode != "ready",
                    "base": {
                        "ref": "main",
                        "sha": A,
                        "repo": {"id": 0 if mode == "target" else REPO_ID},
                    },
                    "head": {"ref": BR, "sha": B, "repo": {"id": 0 if mode == "fork" else REPO_ID}},
                },
            )
        if path == "/git/ref/heads/main":
            return httpx.Response(
                200,
                json={"object": {"sha": B if mode in ("move", "ci_move") and reads == 2 else A}},
            )
        if path == "/git/ref/heads/" + BR:
            return httpx.Response(200, json={"object": {"sha": A if mode == "force" else B}})
        if path == "/git/commits/" + B:
            return httpx.Response(
                200, json={"sha": B, "parents": [{"sha": B if mode == "parent" else A}]}
            )
        if path == "/contents/calculator.py":
            return httpx.Response(
                200, text=BASE if req.url.params["ref"] == A or mode == "wrong" else FIX
            )
        assert path in ("/git/trees/" + A, "/git/trees/" + B)
        entries = [{"path": "calculator.py", "mode": "100644", "type": "blob", "sha": path[-40:]}]
        if mode == "extra" and path.endswith(B):
            entries.append(dict(entries[0], path="extra.py"))
        return httpx.Response(200, json={"tree": entries, "truncated": False})

    result = audit(RECORD, httpx.MockTransport(request), ci=mode.startswith("ci_"))
    if mode.startswith("ci_"):
        assert not result["merge_allowed"]
        if mode == "ci_move":
            assert "ci" not in result
        else:
            assert result["review_checks_passed"] is (mode == "ci_pass")
    assert result["status"] == expected and result["writes"] == 0 and not result["merge_allowed"]
    if mode == "normal":
        assert reads == 2


@pytest.mark.parametrize("bad", [True, False])
def test_unavailable(tmp_path, monkeypatch, bad):
    def offline(*args, **kwargs):
        assert not bad
        return httpx.Response(
            403, request=httpx.Request("GET", "https://api.github.com"), text="private detail"
        )

    monkeypatch.setattr(httpx.Client, "send", offline)
    path = tmp_path / "report.json"
    path.write_text(
        json.dumps({"creation": dict(RECORD, url="https://invalid/3") if bad else RECORD})
    )
    result = CliRunner().invoke(app, ["sandbox-audit", str(path)])
    assert (
        result.exit_code == 2
        and "Audit unavailable" in result.output
        and "private detail" not in result.output
    )


@pytest.mark.parametrize(
    "conclusion,state,expected",
    [
        (None, None, "NO_CHECKS"),
        ("success", None, "PASSED"),
        ("failure", "pending", "FAILED"),
        ("success", "error", "FAILED"),
        ("cancelled", "success", "INCONCLUSIVE"),
        ("skipped", None, "INCONCLUSIVE"),
        ("running", "success", "PENDING"),
        ("success", "pending", "PENDING"),
        ("success", "success", "PASSED"),
        ("partial", None, None),
        ("foreign", None, None),
        ("success", "foreign", None),
    ],
)
def test_ci(conclusion, state, expected):
    def request(req):
        assert req.method == "GET" and "authorization" not in req.headers
        if req.url.path.endswith("/check-runs"):
            runs = (
                []
                if conclusion is None
                else [
                    {
                        "head_sha": A if conclusion == "foreign" else B,
                        "status": "in_progress" if conclusion == "running" else "completed",
                        "conclusion": conclusion,
                    }
                ]
            )
            return httpx.Response(
                200,
                json={
                    "total_count": 101 if conclusion == "partial" else len(runs),
                    "check_runs": runs,
                },
            )
        statuses = [] if state is None else [{"state": state}]
        return httpx.Response(
            200,
            json={
                "sha": A if state == "foreign" else B,
                "statuses": statuses,
                "total_count": len(statuses),
                "state": state or "pending",
            },
        )

    with httpx.Client(
        base_url="https://api.github.com", transport=httpx.MockTransport(request)
    ) as client:
        if expected is None:
            with pytest.raises(ValueError):
                ci_summary(client, B)
        else:
            assert ci_summary(client, B)["ci"] == expected
