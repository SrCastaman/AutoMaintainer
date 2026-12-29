import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from automaintainer import qa
from automaintainer.cli import app


@pytest.fixture
def args(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    monkeypatch.setenv("AM_DB", str(tmp_path / "db.sqlite"))
    monkeypatch.delenv("AM_OLLAMA_MODEL", raising=False)
    return ["qa", "--issue", "examples/issues/bug.json", "--repo", "examples/sample_repository"]


def test_changed_source(args: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "sample"
    root.mkdir()
    args[-1] = str(root)
    source = root / "calculator.py"
    source.write_text(qa.BASE)
    check = qa.check

    def change_after_baseline(text: str) -> qa.Result:
        result = check(text)
        source.write_text(qa.BASE + "# concurrent edit\n")
        return result

    monkeypatch.setattr(qa, "check", change_after_baseline)
    result = CliRunner().invoke(app, args)
    report = qa.Report.model_validate_json(result.stdout)
    assert result.exit_code == 1 and report.status == "REJECTED"
    assert not report.attempts and source.read_text().endswith("# concurrent edit\n")


def test_baseline_and_fix(args: list[str]) -> None:
    file = Path(args[-1]) / "calculator.py"
    original = file.read_bytes()
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    report = qa.Report.model_validate_json(result.stdout)
    assert report.baseline.actual == [7, 5, 7, 0]
    assert len(report.attempts) == 1
    assert report.attempts[0].result.actual == [3, 5, -3, 0]
    assert file.read_bytes() == original and not report.publication_allowed


@pytest.mark.parametrize("limit", [1, 2])
def test_feedback(args: list[str], limit: int) -> None:
    result = CliRunner().invoke(
        app, args + ["--proposal", "examples/partial.json", "--attempts", str(limit)]
    )
    report = qa.Report.model_validate_json(result.stdout)
    assert len(report.attempts) == limit
    assert report.attempts[0].result.failures == ["subtract(2, 5) expected -3, got 3"]
    assert report.status == ("VERIFIED" if limit == 2 else "CODE_FAILED")
    assert result.exit_code == 2 - limit
    assert not report.publication_allowed


@pytest.mark.parametrize(("after", "status"), [("3", "CODE_FAILED"), ("print(1)", "REJECTED")])
def test_block(args: list[str], tmp_path: Path, after: str, status: str) -> None:
    proposal = tmp_path / "edit.json"
    proposal.write_text(
        qa.Change(path="calculator.py", before="left + right", after=after).model_dump_json()
    )
    result = CliRunner().invoke(app, args + ["--proposal", str(proposal), "--attempts", "1"])
    report = qa.Report.model_validate_json(result.stdout)
    assert report.status == status and result.exit_code == 1
    if status == "CODE_FAILED":
        assert report.attempts[0].regressions == ["subtract(5, 0)", "subtract(0, 0)"]
    else:
        assert not report.attempts


@pytest.mark.parametrize("status", ["TIMEOUT", "INFRA_ERROR"])
def test_worker_failure(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    paths = []

    def broken(*args, **kwargs):
        paths.append(kwargs["cwd"])
        assert kwargs["timeout"] == 5
        if status == "TIMEOUT":
            raise subprocess.TimeoutExpired("python", 5)
        return subprocess.CompletedProcess(args, 0, stdout=b"invalid")

    monkeypatch.setattr(subprocess, "run", broken)
    assert qa.check(qa.BASE).status == status
    assert not paths[0].exists()


def test_unknown_source(args: list[str], tmp_path: Path) -> None:
    tmp_path = tmp_path / "target"
    tmp_path.mkdir()
    (tmp_path / "calculator.py").write_text("def subtract(a,b): return a+b")
    args[-1] = str(tmp_path)
    assert CliRunner().invoke(app, args).exit_code == 2
    with pytest.raises(ValueError):
        qa.check(qa.BASE + "print(42)")
