from contextlib import closing
from pathlib import Path

import pytest
from typer.testing import CliRunner

from automaintainer.cli import app
from automaintainer.domain import Issue
from automaintainer.patches import git
from automaintainer.pull_review import FileChange, Snapshot, added, inspect_pr
from automaintainer.qa import verify
from automaintainer.rehearsal import LocalSession, Trigger, commit
from automaintainer.workflow import Store, execute

sample = Path("examples/github/pr.json")


def test_offsets() -> None:
    file = FileChange(
        filename="a.py",
        patch="@@ -2,2 +2,2 @@\n context\n-old\n+new\n@@ -9 +9,2 @@\n x\n+except:",
        additions=2,
        deletions=1,
    )
    assert added(file) == [(3, "new"), (10, "except:")]
    file.patch += "\n+extra"
    with pytest.raises(ValueError):
        added(file)


def test_deletion_cannot_rewind_added_lines() -> None:
    pr = Snapshot.model_validate_json(sample.read_bytes())
    file = FileChange(
        filename="a.py",
        patch="@@ -1 +1 @@\n-old\n+except:\n@@ -2 +0,0 @@\n-drop\n@@ -3 +1 @@\n-old\n+except:",
        additions=2,
        deletions=3,
    )
    pr.files = [file]
    result = inspect_pr(pr)
    assert result.skipped == ["a.py"] and not result.comments
    file.patch = "@@ -1 +0,0 @@\n-drop\n@@ -2,2 +1,2 @@\n-old\n+one\n-old\n+two"
    assert added(file) == [(1, "one"), (2, "two")]


def test_external_and_internal() -> None:
    pr = Snapshot.model_validate_json(sample.read_bytes())
    pr.branch = "automaintainer/issue-7"
    result = inspect_pr(pr, suggest=True)
    assert [c.line for c in result.comments] == [2, 1]
    assert all(c.suggestion is None for c in result.comments)
    pr.external = False
    assert inspect_pr(pr).comments[0].suggestion is None
    assert inspect_pr(pr, suggest=True).comments[0].suggestion == "    return left - right"
    pr.files.append(
        FileChange(
            filename="tests/test_calc.py",
            patch="@@ -0,0 +1 @@\n+assert True",
            additions=1,
            deletions=0,
        )
    )
    assert len(inspect_pr(pr).comments) == 1
    pr.files[0].patch = None
    assert inspect_pr(pr).skipped == ["calculator.py"]
    assert not inspect_pr(pr).comments


def test_local_cli() -> None:
    response = CliRunner().invoke(app, ["pr-review", "--snapshot", str(sample)])
    assert response.exit_code == 0 and "Addition contradicts" in response.stdout


@pytest.mark.parametrize("stale", [False, True])
def test_local_update(tmp_path: Path, stale: bool) -> None:
    with closing(Store(tmp_path / "qa.sqlite")) as db:
        state = execute(
            Issue.model_validate_json(Path("examples/issues/bug.json").read_bytes()),
            db,
            Path("examples/sample_repository"),
        )
    qa = verify(state)
    trigger = Trigger.model_validate_json(Path("examples/github/fix.json").read_bytes())
    with LocalSession() as session:
        session.seed_review_branch()
        if stale:
            (session.work / "calculator.py").write_text("# another change")
            commit(session.work, "test: simulate concurrent branch change")
            git(session.mirror, "fetch", str(session.work), "main")
            git(
                session.mirror,
                "update-ref",
                "refs/heads/automaintainer/issue-7",
                "FETCH_HEAD",
                session.base,
            )
            with pytest.raises(ValueError, match="Stale review"):
                session.simulate(trigger, state, qa, update_existing=True)
        else:
            assert session.simulate(trigger, state, qa, update_existing=True).updated_existing
