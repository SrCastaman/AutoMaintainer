import json
import runpy
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer.cli import app
from automaintainer.expressions import shape
from automaintainer.pytest_cases import extract


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    issue = tmp_path / "issue.json"
    cases = runpy.run_path("scripts/audit_scope.py")["CASES"]

    def setup(case: str, reply: str):
        source, table, body = cases[case]
        issue.write_text(json.dumps({"title": "Eligibility", "body": body}), encoding="utf8")
        (root / "eligibility.py").write_bytes(source.encode())
        (root / "test_eligibility.py").write_bytes(table.encode())

        def send(client, request, **kwargs):
            payload = json.loads(request.content)
            assert "enum" not in json.dumps(payload["format"])
            assert "import" not in payload["messages"][1]["content"]
            return httpx.Response(
                200,
                request=request,
                json={
                    "done": True,
                    "prompt_eval_count": 10,
                    "eval_count": 3,
                    "message": {"content": json.dumps({"expression": reply})},
                },
            )

        monkeypatch.setattr(httpx.Client, "send", send)
        return ["--repo", str(root), "--issue", str(issue), "--pytest-file", "test_eligibility.py"]

    return root, setup


@pytest.mark.parametrize("case", ["threshold", "import", "alias", "intermediate"])
def test_expression_cli(workspace, case):
    repo, setup = workspace
    args = setup(case, "days >= minimum")
    runner = CliRunner()
    file = repo / "eligibility.py"
    source = file.read_bytes()
    proposed = runner.invoke(app, ["propose", "--expression", *args])
    assert proposed.exit_code == 0, proposed.output
    result = json.loads(proposed.stdout)
    assert result["validation"] == "STATIC_EXAMPLES" and not result["publication_allowed"]
    assert result["baseline_failures"] == 2
    decision = ["decide", result["id"], "--approve", *args]
    assert runner.invoke(app, decision).exit_code != 0
    assert runner.invoke(app, [*decision, "--replacement", "minimum <= days"]).exit_code != 0
    approve = [*decision, "--replacement", result["replacement"]]
    assert file.read_bytes() == source
    file.write_bytes(source + b"# drift\n")
    assert runner.invoke(app, approve).exit_code != 0
    file.write_bytes(source)
    assert runner.invoke(app, approve).exit_code == 0
    assert file.read_bytes() == source


@pytest.mark.parametrize(
    "reply",
    [
        "days > minimum",
        "days <= minimum",
        "days >= minimum\nprint(1)",
        "days >= abs(minimum)",
        "days ** minimum",
        "days >= other",
        "days >= minimum # ok",
        "days >= minimum + 101",
        "days + minimum",
        "days >= minimum >= 0",
    ],
)
def test_reject_bad_model_output(workspace, reply):
    repo, setup = workspace
    args = setup("threshold", reply)
    original = (repo / "eligibility.py").read_bytes()
    result = CliRunner().invoke(app, ["propose", "--expression", *args])
    assert result.exit_code == 2, result.output
    assert (repo / "eligibility.py").read_bytes() == original


def test_composite(workspace):
    repo, setup = workspace
    args = setup("threshold", "days * 2 + minimum")
    file = repo / "eligibility.py"
    file.write_text("def eligible(days, minimum):\n    return days + minimum\n")
    table = repo / "test_eligibility.py"
    table.write_text(
        table.read_text().replace(
            "(30, 30, True), (29, 30, False), (31, 30, True), (0, 0, True), (7, 5, True)",
            "(30, 30, 90), (29, 30, 88), (31, 30, 92), (0, 0, 0), (7, 5, 19)",
        )
    )
    result = CliRunner().invoke(app, ["propose", "--expression", *args])
    assert result.exit_code == 0, result.output
    assert "+    return days * 2 + minimum" in json.loads(result.stdout)["diff"]


def test_shadowed_alias(workspace):
    repo, setup = workspace
    setup("alias", "")
    file = repo / "test_eligibility.py"
    file.write_text(file.read_text().replace("allowed", "days"))
    with pytest.raises(ValueError):
        extract(repo, file.name, aliases=True)


@pytest.mark.parametrize(
    "prefix", ["import os\n", "@run\n", "print(1)\n", "# coding: unicode_escape\n"]
)
def test_forbidden_source(prefix):
    with pytest.raises(ValueError):
        shape(prefix + "def f(a,b):\n    return a + b\n", "f")
