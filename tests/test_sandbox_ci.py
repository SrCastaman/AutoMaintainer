import json
import subprocess
import sys
import textwrap
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer.cli import app
from automaintainer.qa import BASE, FIX
from automaintainer.sandbox import REPO, REPO_ID

HEAD = "a" * 40


@pytest.mark.parametrize(
    "source,exit_code,expected",
    [
        (BASE, 1, "2 failures in 4 cases"),
        (FIX, 0, "0 failures in 4 cases"),
        ("raise RuntimeError()", 1, "Unexpected calculator source"),
    ],
)
def test_trusted_job(tmp_path, source, exit_code, expected):
    workflow = (Path(__file__).parents[1] / "reports/phase28/calculator.yml").read_text()
    script = textwrap.dedent(workflow.split("<<'PY'\n")[1].split("\n          PY")[0])
    (tmp_path / "calculator.py").write_bytes(source.encode())
    result = subprocess.run(
        [sys.executable, "-I", "-"],
        input=script,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        timeout=10,
    )
    assert result.returncode == exit_code and expected in result.stdout + result.stderr


@pytest.mark.parametrize(
    "mode,job,code",
    [
        ("success", "PASSED", 0),
        ("failure", "FAILED", 1),
        ("pending", "PENDING", 1),
        ("cancelled", "INCONCLUSIVE", 1),
        ("absent", "MISSING", 1),
        ("other", "MISSING", 1),
        ("app", "MISSING", 1),
        ("duplicate", None, 2),
        ("foreign", None, 2),
        ("blocked", "PASSED", 1),
    ],
)
def test_commit_ci(mode, job, code, monkeypatch):
    def send(self, request, **kwargs):
        assert request.method == "GET" and "authorization" not in request.headers
        assert request.url.host == "api.github.com"
        path = request.url.path.removeprefix("/repos/" + REPO)
        if path == "":
            payload = {"id": REPO_ID}
        elif path == f"/commits/{HEAD}/check-runs":
            run = {
                "head_sha": "b" * 40 if mode == "foreign" else HEAD,
                "app": {"slug": "other" if mode == "app" else "github-actions"},
                "name": "unrelated" if mode == "other" else "Signed subtraction",
                "status": "queued" if mode == "pending" else "completed",
                "conclusion": mode if mode in ("failure", "cancelled") else "success",
            }
            runs = [] if mode == "absent" else [run] * (2 if mode == "duplicate" else 1)
            payload = {"check_runs": runs, "total_count": len(runs)}
        else:
            assert path == f"/commits/{HEAD}/status"
            states = [{"state": "error"}] if mode == "blocked" else []
            payload = {
                "sha": HEAD,
                "statuses": states,
                "total_count": len(states),
                "state": "error" if states else "pending",
            }
        return httpx.Response(200, json=payload, request=request)

    monkeypatch.setattr(httpx.Client, "send", send)
    result = CliRunner().invoke(app, ["sandbox-ci", HEAD])
    assert result.exit_code == code
    if job:
        data = json.loads(result.stdout)
        assert data["arithmetic"] == job and not data["merge_allowed"] and data["writes"] == 0
