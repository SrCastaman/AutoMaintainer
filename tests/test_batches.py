import json
import shutil
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer import proposals
from automaintainer.cli import app, proposal_input
from automaintainer.operators import Batch, inspect, load_checks, structure
from automaintainer.workflow import Store

BASE = Path("examples/orders")
ISSUE = proposal_input(BASE / "issue.json")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    shutil.copytree(BASE / "repo", folder)
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.setenv("AM_STORE_DIFFS", "1")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    return folder


@pytest.fixture
def batch():
    tasks = load_checks(BASE / "checks.json")
    assert isinstance(tasks, Batch)
    return tasks


def answers(wrong=None):
    def handler(req):
        assert str(req.url) == "http://127.0.0.1:11434/api/chat"
        content = json.loads(json.loads(req.content)["messages"][1]["content"])
        name = content["function"]
        symbol = {"validate_quantity": "<", "discount_rate": ">=", "subtotal": "*"}[name]
        if name == wrong:
            symbol = "!="
        return httpx.Response(
            200,
            json={
                "done": True,
                "prompt_eval_count": 17,
                "eval_count": 3,
                "message": {"content": json.dumps({"replacement": symbol})},
            },
        )

    return httpx.MockTransport(handler)


def test_joint_review(repo, tmp_path, batch):
    originals = {p: p.read_bytes() for p in repo.rglob("*.py")}
    with closing(Store(tmp_path / "local.db")) as store:
        result = proposals.propose(repo, ISSUE, store, transport=answers(), checks=batch)
        assert result["cases"] == 15 and result["baseline_failures"] == 8
        assert result["usage"]["tokens"] == 60 and result["diff"].count("diff --git") == 2
        assert not result["publication_allowed"]
        key = result["id"]
        state = store.get(key)
        assert state.status == "WAITING_FOR_APPROVAL"
        assert state.trace.files_changed == 2 and state.trace.lines_changed == 6
        assert state.dashboard_diff == result["diff"]
        assert state.plan.files[:2] == ["orders/validation.py", "orders/pricing.py"]
        with pytest.raises(ValueError):
            proposals.decide(repo, key, store, True, ISSUE, batch.targets[0])
        args = [
            "decide",
            key,
            "--repo",
            str(repo),
            "--issue",
            str(BASE / "issue.json"),
            "--checks",
            str(BASE / "checks.json"),
            "--approve",
        ]
        verdict = CliRunner().invoke(app, args)
        assert verdict.exit_code == 0, verdict.output
        assert store.get(key).status == "APPROVED"
        assert CliRunner().invoke(app, args).exit_code != 0
    assert all(p.read_bytes() == data for p, data in originals.items())


@pytest.mark.parametrize("wrong", ["validate_quantity", "discount_rate", "subtotal"])
def test_no_partial_success(repo, tmp_path, batch, wrong):
    with closing(Store(tmp_path / "local.db")) as store:
        with pytest.raises(ValueError):
            proposals.propose(repo, ISSUE, store, transport=answers(wrong), checks=batch)
        state = store.recent(None, 1)[0]
        assert state.status == "FAILED" and not state.proposal_digest and not state.dashboard_diff
        assert not state.trace.files_changed


@pytest.mark.parametrize("drift", ["source", "checks", "policy"])
def test_stale_batch(repo, tmp_path, batch, drift, monkeypatch):
    with closing(Store(tmp_path / "local.db")) as store:
        key = proposals.propose(repo, ISSUE, store, transport=answers(), checks=batch)["id"]
        if drift == "source":
            path = repo / "orders/pricing.py"
            path.write_text(path.read_text() + "\n# changed\n")
        elif drift == "checks":
            batch.targets[-1].cases.reverse()
        else:
            monkeypatch.setenv("AM_MAX_LEVEL", "1")
        with pytest.raises(ValueError):
            proposals.decide(repo, key, store, True, ISSUE, batch)
        assert store.get(key).status == "WAITING_FOR_APPROVAL"
        assert proposals.decide(repo, key, store, False) == "REJECTED"


@pytest.mark.parametrize("bad", ["duplicate", "missing", "invalid", "secret", "changed"])
def test_all_targets_validated_before_model(repo, tmp_path, batch, bad, monkeypatch):
    def unexpected(*args):
        pytest.fail("unexpected inference")

    monkeypatch.setattr(proposals, "generate_operator", unexpected)
    path = repo / "orders/pricing.py"
    if bad == "duplicate":
        batch.targets.append(batch.targets[0])
    elif bad == "missing":
        path.unlink()
    elif bad == "invalid":
        batch.targets[1].cases[0].expected = "ValueError"
    elif bad == "secret":
        path.write_text(path.read_text() + "\n# access_token=example\n")
    else:
        path.write_text(path.read_text().replace("return 15", "return compute()"))
    with closing(Store(tmp_path / "local.db")) as store, pytest.raises(ValueError):
        proposals.propose(repo, ISSUE, store, checks=batch)


@pytest.mark.parametrize(
    "statement",
    [
        "raise ValueError(fetch())",
        "raise RuntimeError()",
        "return True",
        "return a + 1",
        "return int(b)",
    ],
)
def test_unsupported_branches(statement):
    with pytest.raises(ValueError):
        structure(f"def calc(a,b):\n    if a < b:\n        {statement}\n    return b\n", "calc")


def test_explicit_else(repo, batch):
    path = repo / "orders/validation.py"
    path.write_text(
        path.read_text().replace("    return quantity", "    else:\n        return quantity")
    )
    target = inspect(repo, ISSUE, batch.targets[0])
    assert target.conditional and target.solution == "<"
