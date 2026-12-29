import os
from collections.abc import Iterator
from contextlib import AbstractContextManager, closing
from pathlib import Path

import pytest
from typer.testing import CliRunner

from automaintainer.analysis import FakeProvider
from automaintainer.cli import app
from automaintainer.domain import AnalysisResult, ExecutionState, Issue
from automaintainer.research import read, research
from automaintainer.workflow import Store, execute

repo = Path("examples/sample_repository")


def issue(name: str) -> Issue:
    return Issue.model_validate_json(Path(f"examples/issues/{name}.json").read_bytes())


@pytest.fixture
def store(tmp_path: Path, request: pytest.FixtureRequest) -> Store:
    db = Store(tmp_path / "runs.sqlite")
    request.addfinalizer(db.close)
    return db


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("bug", "COMPLETED"),
        ("feature", "COMPLETED"),
        ("infeasible", "REJECTED"),
        ("approval", "WAITING_FOR_APPROVAL"),
        ("ambiguous", "NEEDS_CLARIFICATION"),
    ],
)
def test_routes(name: str, expected: str, store: Store) -> None:
    before = {p: p.read_bytes() for p in repo.glob("*.py")}
    result = execute(issue(name), store, repo)
    assert result.status == expected
    assert store.get(result.id) == result
    if expected == "COMPLETED":
        assert result.plan and result.plan.files[0] == "calculator.py"
        assert all((repo / path).is_file() for path in result.plan.files)
        assert result.history[-2] == "POLICY_CHECK"
        assert "subtract" in result.evidence[0].symbols
    else:
        assert result.repository is None
    assert all(p.read_bytes() == content for p, content in before.items())


class Broken:
    def analyze(self, request: Issue) -> AnalysisResult:
        raise TimeoutError


def test_limits(store: Store) -> None:
    class PreviouslyUsed(FakeProvider):
        usage = {"tokens": 100}

    assert execute(issue("approval"), store, provider=PreviouslyUsed()).usage == {}
    request = issue("bug")
    result = execute(request, store, provider=Broken())
    assert result.attempts == 3 and result.status == "FAILED"
    assert result.history.count("RETRYING") == 2
    assert execute(request, store, seconds=0).status == "TIMEOUT"
    state = ExecutionState()
    store.save(state)
    store.cancel(state.id)
    assert execute(request, store, state=state).status == "CANCELLED"
    assert execute(request, store, provider=None).status == "COMPLETED"


def test_filter(tmp_path: Path, store: Store) -> None:
    for path in [".env", "vendor/a.py", ".hidden/b.py", "credentials.txt", "a.bin"]:
        file = tmp_path / path
        file.parent.mkdir(exist_ok=True)
        file.write_text("subtract")
    with pytest.raises(ValueError):
        read(tmp_path, Path("../escape"), 100)
    assert execute(issue("bug"), store, tmp_path).status == "BLOCKED"
    (tmp_path / "a.py").write_text("subtract")
    assert not research(issue("bug"), tmp_path, 2)[1]
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/HEAD").write_text("a" * 40)
    assert research(issue("bug"), tmp_path)[0].revision == "a" * 40


def test_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AM_DB", str(tmp_path / "cli.sqlite"))
    monkeypatch.delenv("AM_OLLAMA_MODEL", raising=False)
    runner = CliRunner()
    args = ["analyze", "--issue", "examples/issues/bug.json"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0
    key = ExecutionState.model_validate_json(result.stdout).id
    assert runner.invoke(app, ["status", key]).stdout == result.stdout
    assert runner.invoke(app, ["cancel", key]).exit_code == 0
    assert runner.invoke(app, [*args, "--max-bytes", "2"]).exit_code == 2
    assert runner.invoke(app, ["analyze", "--issue", "pyproject.toml"]).exit_code == 2


def test_exact_paths(store: Store, tmp_path: Path) -> None:
    root = tmp_path / "repo"
    for folder in (" vendor", "vendor"):
        (root / folder).mkdir(parents=True)
        (root / folder / "file.py").write_text("subtract")
    result = store.get(execute(issue("bug"), store, root).id)
    assert [item.path for item in result.evidence] == [" vendor/file.py"]
    assert result.plan and result.plan.files == [" vendor/file.py"]


def test_database_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("AM_DB", str(root / ".." / "repo" / "history.sqlite"))
    args = ["plan", "--issue", "examples/issues/bug.json", "--repo", str(root)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 2 and "AM_DB" in result.output
    assert not list(root.iterdir())
    source = root / "calculator.py"
    source.write_text("subtract")
    link = tmp_path / "outside.sqlite"
    link.hardlink_to(source)
    monkeypatch.setenv("AM_DB", str(link))
    assert CliRunner().invoke(app, args).exit_code == 2
    assert source.read_text() == "subtract"
    assert not research(issue("bug"), root)[1]


def test_link_filter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "calculator.py").write_text("subtract")
    monkeypatch.setattr(Path, "is_junction", lambda path: path == linked)
    assert not research(issue("bug"), tmp_path)[1]
    with pytest.raises(ValueError, match="Linked"):
        read(tmp_path, Path("linked/calculator.py"), 100)


def test_walk_error(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    original = os.scandir

    def denied(path: str | Path | int) -> AbstractContextManager[Iterator[os.DirEntry[str]]]:
        if not isinstance(path, int) and Path(path) == repo.resolve():
            raise PermissionError
        return original(path)

    monkeypatch.setattr(os, "scandir", denied)
    result = execute(issue("bug"), store, repo)
    assert (result.status, result.failure) == ("FAILED", "PermissionError")


def test_active_cancel(store: Store, tmp_path: Path) -> None:
    state = ExecutionState()

    class Canceller:
        def analyze(self, request: Issue) -> AnalysisResult:
            with closing(Store(tmp_path / "runs.sqlite")) as other:
                assert other.get(state.id).status == "ANALYZING_ISSUE"
                other.cancel(state.id)
            return FakeProvider().analyze(request)

    result = execute(issue("bug"), store, repo, Canceller(), state=state)
    assert store.get(result.id).status == "CANCELLED"
    assert result.repository is None


def test_recovery(store: Store) -> None:
    class Recovering:
        attempts = 0

        def analyze(self, request: Issue) -> AnalysisResult:
            self.attempts += 1
            if self.attempts == 1:
                raise TimeoutError
            return FakeProvider().analyze(request)

    result = execute(issue("bug"), store, provider=Recovering())
    assert result.status == "COMPLETED" and result.attempts == 2
    assert store.get(result.id).failure is None
