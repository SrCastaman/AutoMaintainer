import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from automaintainer import patches
from automaintainer.cli import app
from automaintainer.patches import Change, Preview, rewrite


@pytest.fixture
def sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calculator.py").write_bytes(
        Path("examples/sample_repository/calculator.py").read_bytes()
    )
    monkeypatch.setenv("AM_DB", str(tmp_path / "history.sqlite"))
    monkeypatch.delenv("AM_OLLAMA_MODEL", raising=False)
    return [
        "patch",
        "--issue",
        "examples/issues/bug.json",
        "--repo",
        str(root),
        "--allow",
        "calculator.py",
    ]


@pytest.mark.parametrize("fail", [True, False])
def test_rollback(sample: list[str], monkeypatch: pytest.MonkeyPatch, fail: bool) -> None:
    root = Path(sample[4])
    original = (root / "calculator.py").read_bytes()
    git = patches.git
    restored = []

    def watch(cwd: Path, *args: str) -> str:
        assert not cwd.is_relative_to(root)
        if fail and args[0] == "diff":
            raise subprocess.TimeoutExpired("git", 15)
        result = git(cwd, *args)
        if args[0] == "restore":
            assert (cwd / "calculator.py").read_text() == original.decode().replace("\r\n", "\n")
            restored.append(cwd)
        return result

    monkeypatch.setattr(patches, "git", watch)
    result = CliRunner().invoke(app, sample)
    if fail:
        assert result.exit_code == 2 and "TimeoutExpired" in result.output
    else:
        assert result.exit_code == 0, result.output
        preview = Preview.model_validate_json(result.stdout)
        assert preview.branch == "automaintainer/" + preview.execution_id
        assert "+    return left - right" in preview.diff
    assert len(restored) == 1 and not restored[0].exists()
    assert list(root.iterdir()) == [root / "calculator.py"]
    assert (root / "calculator.py").read_bytes() == original


@pytest.mark.parametrize(
    "path", ["../calculator.py", ".git/config", "test_calculator.py", "C:/other.py", "other.py"]
)
def test_permissions(sample: list[str], path: str, tmp_path: Path) -> None:
    proposal = tmp_path / "proposal.json"
    proposal.write_text(Change(path=path, before="+", after="-").model_dump_json())
    for allowed in ("calculator.py", path):
        result = CliRunner().invoke(app, [*sample[:-1], allowed, "--proposal", str(proposal)])
        assert result.exit_code == 2 and "Patch rejected" in result.output


@pytest.mark.parametrize(
    ("before", "after"), [("a", "b"), ("x", "("), ("x", "x"), ("z", "x"), ("x", "1\n" * 21)]
)
def test_invalid_edit(before: str, after: str) -> None:
    with pytest.raises(ValueError):
        rewrite("x = a + a", Change(path="example.py", before=before, after=after))


def test_wrong_function(sample: list[str]) -> None:
    file = Path(sample[4]) / "calculator.py"
    file.write_text("def add(left, right):\n    return left + right\n")
    result = CliRunner().invoke(app, sample)
    assert result.exit_code == 2 and "Patch rejected" in result.output


def test_wrong_position(sample: list[str]) -> None:
    file = Path(sample[4]) / "calculator.py"
    file.write_text(
        "def subtract(left,right): return left + right\ndef add(left,right):\n    return left + right\n"
    )
    assert CliRunner().invoke(app, sample).exit_code == 2


def test_bad_encoding() -> None:
    with pytest.raises(ValueError):
        rewrite("x = 1", Change(path="a.py", before="x", after="# coding: invalid-codec\nx"))


def test_policy_stop(sample: list[str]) -> None:
    sample[2] = "examples/issues/approval.json"
    result = CliRunner().invoke(app, sample)
    assert result.exit_code == 1 and "WAITING_FOR_APPROVAL" in result.stdout


def test_explicit_proposal(sample: list[str], tmp_path: Path) -> None:
    proposal = tmp_path / "edit.json"
    proposal.write_text(
        Change(path="calculator.py", before="left + right", after="left - right").model_dump_json()
    )
    result = CliRunner().invoke(app, [*sample, "--proposal", str(proposal)])
    assert result.exit_code == 0 and "left - right" in result.stdout
