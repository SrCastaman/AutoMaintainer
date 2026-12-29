from contextlib import closing
from pathlib import Path

import pytest
from typer.testing import CliRunner

from automaintainer.cli import app
from automaintainer.domain import ExecutionState, Issue
from automaintainer.patches import git
from automaintainer.qa import FIX, verify
from automaintainer.rehearsal import Draft, LocalSession, Trigger, commit, head
from automaintainer.workflow import Store, execute

ROOT = Path("examples/sample_repository")
ISSUE = Path("examples/issues/bug.json")
TRIGGER = Path("examples/github/fix.json")


@pytest.fixture
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ExecutionState:
    monkeypatch.setenv("AM_DB", str(tmp_path / "cli.sqlite"))
    for name in ("AM_MAX_LEVEL", "AM_POLICY_SHA256", "AM_OLLAMA_MODEL"):
        monkeypatch.delenv(name, raising=False)
    with closing(Store(tmp_path / "runs.sqlite")) as db:
        return execute(Issue.model_validate_json(ISSUE.read_bytes()), db, ROOT)


def test_git_delivery(state: ExecutionState) -> None:
    command = Trigger.model_validate_json(TRIGGER.read_bytes())
    original = (ROOT / "calculator.py").read_bytes()
    qa = verify(state)
    with LocalSession() as session:
        draft = session.simulate(command, state, qa)
        assert session.simulate(command, state, qa) == draft and len(session.drafts) == 1
        assert head(session.mirror, "main") == draft.base
        assert git(session.mirror, "show", draft.head + ":calculator.py") == FIX
        assert git(session.mirror, "rev-list", "--count", "--all").strip() == "2"
        assert "Closes #7" in draft.body and "4/4" in draft.body
        assert not draft.publication_allowed and draft.dry_run
    assert not session.mirror.exists()
    assert original == (ROOT / "calculator.py").read_bytes()


@pytest.mark.parametrize("reason", ["actor", "command", "review", "policy", "stale"])
def test_block(state: ExecutionState, reason: str, monkeypatch: pytest.MonkeyPatch) -> None:
    command = Trigger.model_validate_json(TRIGGER.read_bytes())
    qa = verify(state)
    with LocalSession() as session:
        if reason == "actor":
            command.actor_id = 34
        if reason == "command":
            command.command = "/agent merge"
        if reason == "review":
            qa.attempts[-1].patch.diff += "unexpected"
        if reason == "policy":
            monkeypatch.setenv("AM_MAX_LEVEL", "1")
        if reason == "stale":
            (session.work / "calculator.py").write_text("# concurrent fixture change")
            commit(session.work, "test: simulate a newer base")
            git(session.mirror, "fetch", str(session.work), "main")
            git(session.mirror, "update-ref", "refs/heads/main", "FETCH_HEAD", session.base)
            assert head(session.mirror, "main") != session.base
        with pytest.raises(ValueError):
            session.simulate(command, state, qa)
        assert not session.drafts
        assert "automaintainer/" not in git(session.mirror, "branch", "--list")


def test_wrong_issue() -> None:
    trigger = Trigger.model_validate_json(TRIGGER.read_bytes())
    trigger.issue = 8
    with pytest.raises(ValueError):
        trigger.authorize()


def test_cli(state: ExecutionState, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AM_OLLAMA_MODEL", "must-not-run")
    monkeypatch.setenv("AM_TIMEOUT", "invalid")
    args = ["rehearse", "--issue", str(ISSUE), "--repo", str(ROOT), "--trigger", str(TRIGGER)]
    runner = CliRunner()
    failed = runner.invoke(app, [*args, "--proposal", "examples/partial.json", "--attempts", "1"])
    assert failed.exit_code == 1 and "CODE_FAILED" in failed.stdout
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert Draft.model_validate_json(result.stdout).head == "automaintainer/issue-7"
