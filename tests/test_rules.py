import json
import shutil
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer import proposals
from automaintainer.cli import app, proposal_input
from automaintainer.operators import InvalidExamples
from automaintainer.pytest_cases import extract
from automaintainer.rules import rule_shape
from automaintainer.workflow import Store

SHIP = "total >= minimum and weight <= limit"
RESERVE = "stock >= requested or backorder > 0"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    shutil.copytree("examples/fulfillment", folder)
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    return folder


def inputs(root):
    return proposal_input(Path("examples/fulfillment-issues/shipping.json")), extract(
        root, "tests/test_shipping.py"
    )


def answer(req, choice):
    assert str(req.url) == "http://127.0.0.1:11434/api/chat"
    request = json.loads(req.content)
    data = json.loads(request["messages"][1]["content"])
    assert "solution" not in data and len(data["options"]) == 11
    assert data["options"] == request["format"]["properties"]["replacement"]["enum"]
    return httpx.Response(
        200,
        request=req,
        json={
            "done": True,
            "prompt_eval_count": 200,
            "eval_count": 15,
            "message": {"content": json.dumps({"replacement": choice})},
        },
    )


@pytest.mark.parametrize(
    "name,choice,failures", [("shipping", SHIP, 2), ("reservations", RESERVE, 4)]
)
def test_cli(repo, monkeypatch, name, choice, failures):
    monkeypatch.setattr(
        httpx.Client, "send", lambda self, request, **kwargs: answer(request, choice)
    )
    runner = CliRunner()
    file = f"tests/test_{name}.py"
    args = [
        "--repo",
        str(repo),
        "--issue",
        f"examples/fulfillment-issues/{name}.json",
        "--pytest-file",
        file,
    ]
    source = repo / f"src/fulfillment/{name}.py"
    original = source.read_bytes()
    proposed = runner.invoke(app, ["propose", *args])
    assert proposed.exit_code == 0, proposed.output
    result = json.loads(proposed.stdout)
    assert result["status"] == "WAITING_FOR_APPROVAL" and not result["publication_allowed"]
    assert result["cases"] == 7 and result["baseline_failures"] == failures
    assert "+    return " + choice in result["diff"]
    decision = ["decide", result["id"], "--approve", *args]
    assert runner.invoke(app, [*decision, "--publish"]).exit_code != 0
    tests = (repo / file).read_bytes()
    (repo / file).write_bytes(tests + b"# new")
    assert runner.invoke(app, decision).exit_code != 0
    (repo / file).write_bytes(tests)
    assert runner.invoke(app, decision).exit_code == 0
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    "choice",
    [
        "total >= minimum or weight <= limit",
        "total == minimum and weight <= limit",
        "total > minimum and weight <= limit",
        "True",
        "__import__('os')",
        None,
    ],
)
def test_bad_proposal(repo, tmp_path, choice):
    issue, checks = inputs(repo)
    with closing(Store(tmp_path / "trial.sqlite")) as store:
        with pytest.raises(ValueError):
            proposals.propose(
                repo,
                issue,
                store,
                transport=httpx.MockTransport(lambda req: answer(req, choice)),
                checks=checks,
            )
        assert not store.recent(None, 1)[0].proposal_digest


@pytest.mark.parametrize(
    "text",
    [
        "a < b < c",
        "a and b and c",
        "a < b and b < c and c > 0",
        "a < b or (b < c and c > 0)",
        "a < b or c() > 0",
        "a < b and d > c",
        "a < b and b > 0",
        "a < b and c > True",
        "a < b and c > 1000001",
        "a < b and c in b",
        "a < b and c > 0.1",
        "a < b and c + 1 > 0",
    ],
)
def test_invalid_shapes(text):
    with pytest.raises(ValueError):
        rule_shape(f"def f(a,b,c): return {text}", "f")


def test_second_boundary_and_negative_values():
    expr = rule_shape("def f(a,b,c): return a > b or b < c", "f")
    fixed = expr.candidates()["a > b or b <= c"]
    assert not expr.result((-3, -2, -2)) and fixed.result((-3, -2, -2))
    assert len(expr.candidates()) == 11


@pytest.mark.parametrize(
    "row",
    [
        "(True,50,5,5,True)",
        "(50,50,5,5,1)",
        "(50,50,5,True)",
        "(50,50,5,5,fn())",
        "(50,50,5,5,False)",
        "(49,50,2,5,False)",
    ],
)
def test_bad_cases(repo, row):
    test = repo / "tests/test_shipping.py"
    test.write_text(test.read_text().replace("(50, 50, 5, 5, True)", row))
    with pytest.raises(ValueError):
        proposals.collect(repo, *inputs(repo))


def test_ambiguous(repo):
    path = repo / "tests/test_shipping.py"
    path.write_text(
        path.read_text()
        .replace("(60, 50, 5, 5, True)", "(80, 80, 5, 5, True)")
        .replace("(80, 50, 1, 5, True)", "(10, 10, 1, 5, True)")
    )
    with pytest.raises(InvalidExamples, match="unique"):
        proposals.collect(repo, *inputs(repo))


def test_no_change(repo):
    source = repo / "src/fulfillment/shipping.py"
    source.write_text(source.read_text().replace("total > minimum", "total >= minimum"))
    with pytest.raises(InvalidExamples, match="already"):
        proposals.collect(repo, *inputs(repo))
