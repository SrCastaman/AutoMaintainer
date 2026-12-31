import json
import shutil
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer import proposals
from automaintainer.branches import tree_shape
from automaintainer.cli import app, proposal_input
from automaintainer.pytest_cases import extract
from automaintainer.workflow import Store

TEST = "tests/test_fees.py"
ISSUE = "examples/delivery-issue.json"
SOURCE = "src/delivery/fees.py"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    shutil.copytree("examples/delivery", folder)
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    return folder


def inputs(root):
    return proposal_input(Path(ISSUE)), extract(root, TEST)


def answer(request, choice):
    assert request.url.host == "127.0.0.1"
    payload = json.loads(request.content)
    assert payload["format"]["required"] == ["test1", "test2"]
    assert "solution" not in payload["messages"][1]["content"]
    return httpx.Response(
        200,
        request=request,
        json={
            "done": True,
            "prompt_eval_count": 200,
            "eval_count": 15,
            "message": {"content": json.dumps(choice)},
        },
    )


def test_cli(repo, monkeypatch, tmp_path):
    monkeypatch.setattr(
        httpx.Client,
        "send",
        lambda self, request, **kwargs: answer(request, {"test2": "<=", "test1": ">="}),
    )
    runner = CliRunner()
    args = ["--repo", str(repo), "--issue", ISSUE, "--pytest-file", TEST]
    source = repo / SOURCE
    original = source.read_bytes()
    proposed = runner.invoke(app, ["propose", *args])
    assert proposed.exit_code == 0, proposed.output
    result = json.loads(proposed.stdout)
    assert result["status"] == "WAITING_FOR_APPROVAL" and not result["publication_allowed"]
    assert result["cases"] == 10 and result["baseline_failures"] == 4
    assert (
        "+    if total >= 100:" in result["diff"] and "+        if weight <= 5:" in result["diff"]
    )
    with closing(Store(tmp_path / "local.db")) as store:
        assert store.get(result["id"]).trace.lines_changed == 4
    decision = ["decide", result["id"], "--approve", *args]
    assert runner.invoke(app, [*decision, "--publish"]).exit_code != 0
    tests = (repo / TEST).read_bytes()
    (repo / TEST).write_bytes(tests + b"# new")
    assert runner.invoke(app, decision).exit_code != 0
    (repo / TEST).write_bytes(tests)
    source.write_bytes(original + b"# changed")
    assert runner.invoke(app, decision).exit_code != 0
    source.write_bytes(original)
    assert runner.invoke(app, decision).exit_code == 0
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    "choice",
    [
        {"test1": ">=", "test2": "<=", "test3": "<"},
        {"test1": ">="},
        {"test1": ">=", "test2": "<"},
        {"test1": ">", "test2": "<"},
        {"test1": ">=", "test2": "=="},
        {"test1": "exec()", "test2": "<="},
        None,
    ],
)
def test_bad_choice(repo, tmp_path, choice):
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
    "old,new",
    [
        ("total > 100", "total > compute()"),
        ("weight < 5", "0 < weight < 5"),
        ("points >= 50", "points >= 50 and total > 2"),
        ("return 9", "return 4"),
        ("return 6", "return 6 + 1"),
        ("return 9", "return True"),
        ("return 4", "raise ValueError()"),
        ("return 9", "return -1"),
        ("total > 100", "other > 100"),
        ("points >= 50", "points > 1000001"),
        ("points: int", "points: int = 0"),
        ("def delivery_fee", "@wrap\ndef delivery_fee"),
        ("def delivery_fee", "import sys\ndef delivery_fee"),
        ("return 0", "print(1)\n            return 0"),
    ],
)
def test_reject_unsupported(repo, old, new):
    source = (repo / SOURCE).read_text()
    assert old in source
    with pytest.raises(ValueError):
        tree_shape(source.replace(old, new), "delivery_fee")


@pytest.mark.parametrize("case", ["missing", "mixed", "ambiguous", "duplicate", "three", "correct"])
def test_insufficient_evidence(repo, case):
    p = repo / TEST
    source = repo / SOURCE
    tests = p.read_text()
    if case == "missing":
        tests = tests.replace(", 9),", ", 4),")
    elif case == "mixed":
        tests = tests.replace("(100, 5, 0, 0)", "(100, 5, 0, False)")
    elif case == "ambiguous":
        tests = tests.replace("(150, 4, 80, 0)", "(150, 5, 80, 0)").replace(
            "(100, 3, 60, 0)", "(100, 5, 60, 0)"
        )
    elif case == "duplicate":
        tests = tests.replace("(100, 5, 0, 0)", "(100, 3, 60, 0)")
    elif case == "three":
        source.write_text(source.read_text().replace("points >= 50", "points > 50"))
    else:
        source.write_text(
            source.read_text()
            .replace("total > 100", "total >= 100")
            .replace("weight < 5", "weight <= 5")
        )
    p.write_text(tests)
    with pytest.raises(ValueError):
        proposals.collect(repo, *inputs(repo))


def test_one_change(repo):
    source = repo / SOURCE
    source.write_text(source.read_text().replace("total > 100", "total >= 100"))
    target = proposals.collect(repo, *inputs(repo))[0]
    assert target.solution == (">=", "<=", ">=")
    assert target.failures(target.original) == 2
    assert target.failures(target.solution) == 0


def test_four_args_elif():
    t = tree_shape(
        """def fee(a,b,c,d):
    if a > b:
        return 2
    elif c <= d:
        return 3
    else:
        return 4
""",
        "fee",
    )
    assert t.result((2, 1, 1, 1), t.ops) == 2
    assert t.result((1, 1, 1, 1), t.ops) == 3
    assert t.result((1, 1, 2, 1), t.ops) == 4
