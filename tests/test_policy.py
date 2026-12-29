import hashlib
from contextlib import closing
from pathlib import Path

import pytest
from typer.testing import CliRunner

from automaintainer.cli import app
from automaintainer.policy import Policy, load_policy, security_review
from automaintainer.qa import BASE
from automaintainer.review import Review, review
from automaintainer.workflow import Store


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "calculator.py").write_text(BASE)
    for name in ("AM_MAX_LEVEL", "AM_POLICY_SHA256", "AM_OLLAMA_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AM_DB", str(tmp_path / "runs.sqlite"))
    return root


def pin(repo: Path, monkeypatch: pytest.MonkeyPatch, config: str) -> Path:
    path = repo / ".automaintainer.yml"
    path.write_bytes(config.encode())
    monkeypatch.setenv("AM_POLICY_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    return path


def invoke(repo: Path, command: str, *extra: str):
    return CliRunner().invoke(
        app, [command, "--repo", str(repo), "--issue", "examples/issues/bug.json", *extra]
    )


@pytest.mark.parametrize(
    "config",
    [
        "autonomy_level: 3",
        "autonomy_level: true",
        "autonomy_level: 1\nautonomy_level: 2",
        "autonomy_level: 2\ndry_run: false",
        "autonomy_level: 0\nunknown: 1",
    ],
)
def test_invalid(repo: Path, monkeypatch: pytest.MonkeyPatch, config: str) -> None:
    pin(repo, monkeypatch, "version: 1\n" + config)
    with pytest.raises(ValueError):
        load_policy(repo)


def test_levels(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = pin(repo, monkeypatch, "version: 1\nautonomy_level: 1")
    assert invoke(repo, "plan").exit_code == 0
    patch = invoke(repo, "patch", "--allow", "calculator.py")
    assert patch.exit_code == 0 and '"branch": null' in patch.stdout
    assert invoke(repo, "qa").exit_code == 1
    monkeypatch.setenv("AM_MAX_LEVEL", "0")
    assert invoke(repo, "plan").exit_code == 1
    assert invoke(repo, "patch", "--allow", "calculator.py").exit_code == 1
    path.write_text("version: 1\nautonomy_level: 2")
    with pytest.raises(ValueError):
        load_policy(repo)
    path.unlink()
    with pytest.raises(ValueError):
        load_policy(repo)


@pytest.mark.parametrize(
    ("field", "status"),
    [("require_approval", "WAITING_FOR_APPROVAL"), ("forbidden_paths", "REJECTED")],
)
def test_preflight(repo: Path, monkeypatch: pytest.MonkeyPatch, field: str, status: str) -> None:
    pin(
        repo,
        monkeypatch,
        f"version: 1\nautonomy_level: 2\nsecurity:\n  {field}: ['**/calculator.py']",
    )
    monkeypatch.setenv("AM_OLLAMA_MODEL", "must-not-run")
    result = invoke(repo, "review-patch")
    assert result.exit_code == 1 and status in result.stdout
    assert not (repo.parent / "runs.sqlite").exists()


def test_security() -> None:
    policy = Policy(version=1, autonomy_level=2)
    for path in (".env.local", "data/priv.KEY", ".automaintainer.yml", "a/x.pem"):
        assert security_review(policy, path).status == "REJECTED"
    for path in ("auth/login.py", "src/migrations/new.py", ".github/workflows/test.yml"):
        assert security_review(policy, path).status == "WAITING_FOR_APPROVAL"
    assert security_review(policy, "a.py", 'token = "example"').status == "REJECTED"


def test_final_review(repo: Path) -> None:
    result = invoke(repo, "review-patch")
    assert result.exit_code == 0, result.output
    output = Review.model_validate_json(result.stdout)
    assert output.decision.status == "APPROVED" and not output.decision.publication_allowed
    with closing(Store(repo.parent / "runs.sqlite")) as store:
        state = store.get(output.execution_id)
    policy = load_policy(repo)
    incompatible = state.model_copy(deep=True)
    assert incompatible.plan
    incompatible.plan.steps[0] = incompatible.plan.steps[0].replace("return 3", "return 30")
    assert review(incompatible, output.qa, policy).decision.status == "REJECTED"
    policy.security.require_approval = ["calculator.py"]
    assert review(state, output.qa, policy).decision.status == "WAITING_FOR_APPROVAL"
    policy.security.require_approval = []
    output.qa.attempts[-1].patch.diff += "\n+unexpected"
    assert review(state, output.qa, policy).decision.status == "REJECTED"
    failed = invoke(repo, "review-patch", "--attempts", "1", "--proposal", "examples/partial.json")
    assert failed.exit_code == 1
    assert Review.model_validate_json(failed.stdout).decision.status == "REJECTED"
