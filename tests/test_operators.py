import json
import shutil
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer import proposals
from automaintainer.cli import app, proposal_input
from automaintainer.operators import Checks, expression, inspect, load_checks
from automaintainer.workflow import Store

BASE = Path("examples/operators")
TASKS = BASE / "tasks"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    shutil.copytree(BASE / "repo", folder)
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    return folder


def inputs(task):
    return proposal_input(TASKS / f"{task}.json"), load_checks(TASKS / f"{task}.checks.json")


def answer(symbol):
    def handler(req):
        assert str(req.url) == "http://127.0.0.1:11434/api/chat"
        data = json.loads(req.content)
        assert "solution" not in data["messages"][1]["content"]
        assert data["model"] == "qwen2.5:7b"
        return httpx.Response(
            200,
            json={
                "done": True,
                "prompt_eval_count": 20,
                "eval_count": 4,
                "message": {"content": json.dumps({"replacement": symbol})},
            },
        )

    return httpx.MockTransport(handler)


@pytest.mark.parametrize(
    "name,symbol,failures",
    [("total_price", "*", 4), ("meets_minimum", ">=", 2), ("comes_before", "<", 4)],
)
def test_verified_operator(repo, tmp_path, name, symbol, failures):
    issue, checks = inputs(name)
    source = (repo / checks.path).read_bytes()
    with closing(Store(tmp_path / "local.db")) as store:
        result = proposals.propose(repo, issue, store, transport=answer(symbol), checks=checks)
        assert result["status"] == "WAITING_FOR_APPROVAL"
        assert not result["publication_allowed"]
        assert result["baseline_failures"] == failures and result["tests"] == ["FAIL", "PASS"]
        assert f"+++ b/{checks.path}" in result["diff"]
        key = result["id"]
        checks.cases.reverse()
        with pytest.raises(ValueError):
            proposals.decide(repo, key, store, True, issue, checks)
        args = [
            "decide",
            key,
            "--repo",
            str(repo),
            "--issue",
            str(TASKS / f"{name}.json"),
            "--approve",
        ]
        assert CliRunner().invoke(app, args).exit_code != 0
        assert (
            CliRunner()
            .invoke(app, args + ["--checks", str(TASKS / f"{name}.checks.json")])
            .exit_code
            == 0
        )
        assert store.get(key).status == "APPROVED"
    assert (repo / checks.path).read_bytes() == source


@pytest.mark.parametrize("symbol", ["<=", "==", "__import__('os')", ">", "*"])
def test_no_fallback(repo, tmp_path, symbol):
    issue, checks = inputs("comes_before")
    with closing(Store(tmp_path / "local.db")) as store:
        with pytest.raises(ValueError):
            proposals.propose(repo, issue, store, transport=answer(symbol), checks=checks)
        assert not store.recent(None, 1)[0].proposal_digest


@pytest.mark.parametrize("bad", ["../pricing.py", "/tmp/demo.py", "C:/demo.py", "a\\b.py"])
def test_invalid_path(bad):
    _, checks = inputs("total_price")
    with pytest.raises(ValueError):
        Checks.model_validate({**checks.model_dump(), "path": bad})


@pytest.mark.parametrize(
    "src",
    [
        "def f(a,b): return b - a",
        "def f(a,b): return a < b < 9",
        "def f(a,b): return abs(a - b)",
        "def f(a,b=0): return a + b",
        "@wrap\ndef f(a,b): return a * b",
        "print('unexpected')\ndef f(a,b): return a * b",
        "def f(a,b): return a + b\ndef g(a,b): return a + b",
    ],
)
def test_unsupported_python(src):
    with pytest.raises(ValueError):
        expression(src, "f")


def test_ambiguous_checks_and_permissions(repo, monkeypatch):
    issue, checks = inputs("meets_minimum")
    for n, c in enumerate(checks.cases):
        c.a = n
        c.b = n
        c.expected = True
    with pytest.raises(ValueError):
        inspect(repo, issue, checks)
    issue, checks = inputs("total_price")
    checks.cases[0].expected = True
    with pytest.raises(ValueError):
        inspect(repo, issue, checks)
    issue, checks = inputs("total_price")
    monkeypatch.setenv("AM_MAX_LEVEL", "1")
    with pytest.raises(ValueError):
        inspect(repo, issue, checks)


def test_drift(repo, tmp_path):
    issue, checks = inputs("total_price")
    with closing(Store(tmp_path / "local.db")) as store:
        result = proposals.propose(repo, issue, store, transport=answer("*"), checks=checks)
        target = repo / checks.path
        target.write_text(target.read_text() + "\n# changed\n")
        with pytest.raises(ValueError):
            proposals.decide(repo, result["id"], store, True, issue, checks)
        assert store.get(result["id"]).status == "WAITING_FOR_APPROVAL"
