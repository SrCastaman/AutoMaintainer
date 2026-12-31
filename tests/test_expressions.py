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


def test_isolated_cli(workspace, monkeypatch):
    import io
    import zipfile

    from automaintainer import isolated

    root, setup = workspace
    args = setup("alias", "days >= minimum")
    monkeypatch.delenv("AM_QA_RUNTIME", raising=False)
    (root / "unrelated.txt").write_text("private")
    snapshots = []

    def run(data, root):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            assert all(x.startswith("tools/") or x == "payload.json" for x in archive.namelist())
            name, source, table = json.loads(archive.read("payload.json"))
            assert name == "eligibility" and "as allowed" in table
            snapshots.append(source)
        rows = ["passed"] * 5
        if len(snapshots) == 1:
            rows[0] = rows[3] = "failed"
        return json.dumps({"pytest": "9.2.0", "rows": rows}).encode()

    monkeypatch.setattr(isolated, "docker", run)
    runner = CliRunner()
    assert runner.invoke(app, ["propose", "--run-isolated", *args]).exit_code == 2
    assert not snapshots
    result = runner.invoke(app, ["propose", "--expression", "--run-isolated", *args])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["validation"] == "DOCKER_PYTEST" and not report["publication_allowed"]
    assert report["pytest_report"]["baseline"].count("failed") == 2
    assert len(snapshots) == 2 and snapshots[0].replace(" > ", " >= ") == snapshots[1]
    assert (root / "eligibility.py").read_text() == snapshots[0]


@pytest.mark.parametrize(
    "failure", ["disabled", "wrong_rows", "skipped", "candidate", "timeout", "missing", "invalid"]
)
def test_isolated_closed(workspace, monkeypatch, failure):
    import subprocess

    from automaintainer import isolated

    root, setup = workspace
    args = setup("threshold", "days >= minimum")
    monkeypatch.setenv("AM_QA_RUNTIME", "disabled" if failure == "disabled" else "docker")
    calls = []

    def run(data, root):
        calls.append(data)
        if failure == "missing":
            raise OSError("no daemon")
        if failure == "timeout":
            raise subprocess.TimeoutExpired("docker", 30)
        if failure == "invalid":
            return b"{}"
        rows = ["failed", "passed", "passed", "failed", "passed"]
        if failure == "wrong_rows":
            rows.reverse()
        if failure == "skipped":
            rows[1] = "skipped"
        return json.dumps({"pytest": "9.2.0", "rows": rows}).encode()

    monkeypatch.setattr(isolated, "payload", lambda *a: b"pair")
    monkeypatch.setattr(isolated, "docker", run)
    result = CliRunner().invoke(app, ["propose", "--expression", "--run-isolated", *args])
    assert result.exit_code == 2, result.output
    assert len(calls) == {"disabled": 0, "candidate": 2}.get(failure, 1)


def test_docker_limits_and_timeout(tmp_path, monkeypatch):
    import subprocess

    from automaintainer import isolated

    calls = []
    monkeypatch.setenv("AM_SANDBOX_TOKEN", "never-forward")
    monkeypatch.setattr(isolated.shutil, "which", lambda _: str(tmp_path / "docker.exe"))

    def run(cmd, **kwargs):
        calls.append(cmd)
        assert "AM_SANDBOX_TOKEN" not in kwargs["env"]
        if len(calls) == 1:
            assert kwargs["timeout"] == 30 and kwargs["input"] == b"data"
            raise subprocess.TimeoutExpired("docker", 30)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(subprocess.TimeoutExpired):
        isolated.docker(b"data", tmp_path / "repo")
    cmd, cleanup = calls
    assert {
        "--network=none",
        "--pull=never",
        "--read-only",
        "--cap-drop=ALL",
        "--user=65534:65534",
        "--security-opt=no-new-privileges",
        "--pids-limit=16",
        "--memory=256m",
        "--cpus=0.5",
        isolated.IMAGE,
    } <= set(cmd)
    assert not any(x.startswith(("-v", "--volume", "--mount")) for x in cmd)
    assert cleanup[-3:] == ["rm", "-f", cmd[cmd.index("--name") + 1]]


def test_reject_docker_inside_target(tmp_path, monkeypatch):
    from automaintainer import isolated

    monkeypatch.setattr(isolated.shutil, "which", lambda _: str(tmp_path / "docker.exe"))
    monkeypatch.setattr(
        isolated.subprocess, "run", lambda *a, **kw: pytest.fail("Unexpected launch")
    )
    with pytest.raises(OSError):
        isolated.docker(b"data", tmp_path)


@pytest.mark.parametrize(
    "scenario,models,runs",
    [
        ("corrected", 2, 4),
        ("first_pass", 1, 2),
        ("exhausted", 2, 2),
        ("unchanged", 2, 4),
        ("unsafe", 1, 0),
        ("drift", 1, 2),
        ("infra", 1, 1),
        ("mismatch", 1, 2),
        ("version", 2, 4),
        ("static_only", 0, 0),
        ("no_optin", 1, 0),
        ("final_failure", 2, 4),
    ],
)
def test_retry(workspace, monkeypatch, scenario, models, runs):
    from automaintainer import isolated

    root, setup = workspace
    args = setup("threshold", "")
    monkeypatch.delenv("AM_QA_RUNTIME", raising=False)
    first = {
        "first_pass": "days >= minimum",
        "unchanged": "days > minimum",
        "unsafe": "abs(days) >= minimum",
    }.get(scenario, "days == minimum")
    second = first if scenario == "exhausted" else "days >= minimum"
    prompts = []

    def send(client, request, **kwargs):
        prompts.append(json.loads(json.loads(request.content)["messages"][1]["content"]))
        reply = [first, second][len(prompts) - 1]
        return httpx.Response(
            200,
            request=request,
            json={
                "done": True,
                "prompt_eval_count": 5,
                "eval_count": 2,
                "message": {"content": json.dumps({"expression": reply})},
            },
        )

    monkeypatch.setattr(httpx.Client, "send", send)
    snapshots = []
    monkeypatch.setattr(isolated, "payload", lambda name, source, test: source.encode())

    def run(data, root):
        snapshots.append(data)
        if scenario == "infra":
            raise OSError()
        if scenario == "drift" and len(snapshots) == 2:
            (root / "eligibility.py").write_bytes(data)
        failures = (
            [0, 3] if b"days > minimum" in data else [2, 4] if b"days == minimum" in data else []
        )
        if scenario == "mismatch" and len(snapshots) == 2:
            failures = [1, 4]
        if scenario == "final_failure" and len(snapshots) == 4:
            failures = [4]
        version = "9.1.0" if scenario == "version" and len(snapshots) > 2 else "9.2.0"
        return json.dumps(
            {"pytest": version, "rows": ["failed" if i in failures else "passed" for i in range(5)]}
        ).encode()

    monkeypatch.setattr(isolated, "docker", run)
    flags = ["--expression"]
    if scenario != "static_only":
        flags.append("--run-isolated")
    if scenario != "no_optin":
        flags.append("--retry")
    runner = CliRunner()
    result = runner.invoke(app, ["propose", *flags, *args])
    assert (len(prompts), len(snapshots)) == (models, runs), result.output
    if scenario not in ("corrected", "first_pass", "unchanged"):
        assert result.exit_code == 2, result.output
        return
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["attempts"] == models and report["publication_allowed"] is False
    assert report["replacement"] == second
    if scenario == "corrected":
        assert prompts[1]["failed_attempt"] == {
            "expression": first,
            "failed_rows": [[31, 30, True], [7, 5, True]],
            "regressions": [3, 5],
        }
        assert snapshots[0] == snapshots[2]
        decision = ["decide", report["id"], "--approve", *args, "--replacement"]
        assert runner.invoke(app, [*decision, first]).exit_code == 2
        assert runner.invoke(app, [*decision, second]).exit_code == 0
        assert len(snapshots) == 4
