import json
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from automaintainer.ci_repair import STEP, repair
from automaintainer.domain import Issue
from automaintainer.proposals import decide
from automaintainer.qa import BASE, FIX
from automaintainer.sandbox import REPO, REPO_ID
from automaintainer.workflow import Store

HEAD = "a" * 40


@pytest.mark.parametrize(
    "mode",
    [
        "normal",
        "webhook",
        "mismatch",
        "wrong_actor",
        "green",
        "queued",
        "unrelated",
        "wrong_job",
        "branch",
        "checkout",
        "workflow",
        "remote",
        "local",
        "rerun",
        "changed",
    ],
)
def test_repair(mode, tmp_path, monkeypatch):
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    root = tmp_path / "sandbox"
    (root / ".git").mkdir(parents=True)
    (root / ".git/HEAD").write_text(HEAD)
    source = root / "calculator.py"
    source.write_text(FIX if mode == "local" else BASE)
    calls = 0
    reads = 0

    def github(req):
        nonlocal reads
        assert req.method == "GET" and "authorization" not in req.headers
        assert req.url.host == "api.github.com"
        path = req.url.path.removeprefix("/repos/" + REPO)
        if not path:
            return httpx.Response(200, json={"id": REPO_ID})
        if path == f"/commits/{HEAD}/check-runs":
            reads += 1
            run = {
                "name": "other" if mode == "unrelated" else "Signed subtraction",
                "app": {"slug": "github-actions"},
                "head_sha": HEAD,
                "id": 2 if mode == "rerun" and reads > 1 else 1,
                "status": "queued" if mode == "queued" else "completed",
                "conclusion": "success" if mode == "green" else "failure",
            }
            return httpx.Response(200, json={"total_count": 1, "check_runs": [run]})
        if path == f"/commits/{HEAD}/status":
            return httpx.Response(200, json={"total_count": 0, "statuses": [], "sha": HEAD})
        if path == "/actions/runs/42":
            return httpx.Response(
                200,
                json={
                    "id": 42,
                    "head_sha": HEAD,
                    "event": "push",
                    "path": ".github/workflows/calculator.yml",
                    "actor": {"id": 1 if mode == "wrong_actor" else 58089737},
                    "head_repository": {"id": REPO_ID},
                },
            )
        if path == "/actions/jobs/1":
            return httpx.Response(
                200,
                json={
                    "id": 1,
                    "run_id": 42,
                    "head_sha": "b" * 40 if mode == "wrong_job" else HEAD,
                    "head_branch": "main" if mode == "branch" else "automaintainer/phase28-ci",
                    "workflow_name": "Sandbox arithmetic",
                    "conclusion": "failure",
                    "steps": [
                        {
                            "name": "checkout" if mode == "checkout" else STEP,
                            "conclusion": "failure",
                        }
                    ],
                },
            )
        assert req.url.params["ref"] == HEAD
        if path == "/contents/.github/workflows/calculator.yml":
            workflow = (Path(__file__).parents[1] / "reports/phase28/calculator.yml").read_text()
            return httpx.Response(200, text="changed" if mode == "workflow" else workflow)
        assert path == "/contents/calculator.py"
        return httpx.Response(200, text=FIX if mode == "remote" else BASE)

    def model(req):
        nonlocal calls
        calls += 1
        if mode == "changed":
            (root / ".git/HEAD").write_text("b" * 40)
        change = {"path": "calculator.py", "before": "left + right", "after": "left - right"}
        return httpx.Response(
            200,
            json={
                "done": True,
                "prompt_eval_count": 10,
                "eval_count": 4,
                "message": {"content": json.dumps(change)},
            },
        )

    with closing(Store(tmp_path / "trial.sqlite")) as store:

        def run():
            return repair(
                root,
                store,
                httpx.MockTransport(github),
                httpx.MockTransport(model),
                expected_job=(HEAD, 2 if mode == "mismatch" else 1)
                if mode in ("webhook", "mismatch", "wrong_actor")
                else None,
            )

        if mode in ("normal", "webhook"):
            result = run()
            assert result["status"] == "WAITING_FOR_APPROVAL" and not result["publication_allowed"]
            assert result["tests"] == ["FAIL", "PASS"] and reads == 2
            assert not store.get(result["id"]).sandbox_proposal
            assert decide(root, result["id"], store, True, Issue(**result["issue"])) == "APPROVED"
        elif mode in ("green", "queued", "unrelated"):
            assert run()["status"] == "NO_PROPOSAL"
        else:
            with pytest.raises(ValueError):
                run()
        assert calls == int(mode in ("normal", "webhook", "rerun", "changed"))
        assert source.read_text() == (FIX if mode == "local" else BASE)
