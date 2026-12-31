import json
import shutil
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer import proposals
from automaintainer.cli import app, proposal_input
from automaintainer.loops import LoopCase, accumulate, loop_shape
from automaintainer.patches import without_hunk_titles
from automaintainer.pytest_cases import extract
from automaintainer.workflow import Store


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    shutil.copytree("examples/orders_loop", folder)
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    return folder


def inputs(root):
    return proposal_input(Path("examples/orders-loop-issues/sum.json")), extract(
        root, "tests/test_sum_orders.py"
    )


def answer(request, choice):
    assert request.url.host == "127.0.0.1"
    payload = json.loads(request.content)
    assert payload["format"]["required"] == ["comparison", "action"]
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


@pytest.mark.parametrize("name,lines", [("sum", 4), ("count", 2)])
def test_cli(repo, monkeypatch, tmp_path, name, lines):
    monkeypatch.setattr(
        httpx.Client,
        "send",
        lambda self, request, **kwargs: answer(request, {"comparison": ">=", "action": name}),
    )
    runner = CliRunner()
    file = f"tests/test_{name}_orders.py"
    args = [
        "--repo",
        str(repo),
        "--issue",
        f"examples/orders-loop-issues/{name}.json",
        "--pytest-file",
        file,
    ]
    source = repo / f"src/orders/{name}_orders.py"
    original = source.read_bytes()
    proposed = runner.invoke(app, ["propose", *args])
    assert proposed.exit_code == 0, proposed.output
    result = json.loads(proposed.stdout)
    assert result["status"] == "WAITING_FOR_APPROVAL" and not result["publication_allowed"]
    assert result["cases"] == 7 and result["baseline_failures"] == 5
    with closing(Store(tmp_path / "local.db")) as store:
        assert store.get(result["id"]).trace.lines_changed == lines
    decision = ["decide", result["id"], "--approve", *args]
    assert runner.invoke(app, [*decision, "--publish"]).exit_code != 0
    tests = (repo / file).read_bytes()
    (repo / file).write_bytes(tests + b"# new")
    assert runner.invoke(app, decision).exit_code != 0
    (repo / file).write_bytes(tests)
    source.write_bytes(original + b"# changed")
    assert runner.invoke(app, decision).exit_code != 0
    source.write_bytes(original)
    assert runner.invoke(app, decision).exit_code == 0
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    "choice",
    [
        {"comparison": ">=", "action": "count"},
        {"comparison": ">", "action": "count"},
        {"comparison": "<", "action": "sum"},
        {"comparison": "exec()", "action": "sum"},
        {"comparison": ">=", "action": "sum", "other": 1},
        {"action": "sum"},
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
        ("amount > minimum", "amount >= 3"),
        ("amount > minimum", "amount > minimum or amount < 0"),
        ("amount > minimum", "amount > call()"),
        ("result += 1", "result += amount * 2"),
        ("result += 1", "result -= 1"),
        ("result += 1", "amounts.append(1)"),
        ("result = 0", "result = False"),
        ("result = 0", "result = 1"),
        ("return result", "return amount"),
        ("in amounts:", "in sorted(amounts):"),
        ("in amounts:", "in amounts:\n        continue"),
        ("for amount in", "for result in"),
        ("def sum_orders", "@hook\ndef sum_orders"),
        ("result += 1", "result += 1\n        else:\n            result += 2"),
    ],
)
def test_reject_unsupported(repo, old, new):
    source = (repo / "src/orders/sum_orders.py").read_text()
    assert old in source
    with pytest.raises(ValueError):
        loop_shape(source.replace(old, new), "sum_orders")


@pytest.mark.parametrize(
    "bad",
    ["[True]", "[0]*2", "[1.2]", "[[1]]", "[1000001]", "list()", "[" + "1," * 17 + "]", "[10]"],
)
def test_invalid_examples(repo, bad):
    path = repo / "tests/test_sum_orders.py"
    path.write_text(path.read_text().replace("([], 10, 0)", f"({bad}, 10, 0)"))
    with pytest.raises(ValueError):
        proposals.collect(repo, *inputs(repo))


def test_ambiguous(repo):
    test = repo / "tests/test_sum_orders.py"
    text = test.read_text()
    start = text.index("    [")
    end = text.index("    ],", start)
    test.write_text(text[:start] + "    [([],1,0),([1],1,1),([1,1],1,2),([0],1,0),\n" + text[end:])
    with pytest.raises(ValueError, match="exactly one"):
        proposals.collect(repo, *inputs(repo))


def test_keep_body_and_ranges():
    diff = (
        "@@ -2,5 +2,5 @@ def count():\n-@@ -1 +1 @@ old\n+@@ -2 +2 @@ new\n@@ -12 +12 @@ another\n"
    )
    assert (
        without_hunk_titles(diff)
        == "@@ -2,5 +2,5 @@\n-@@ -1 +1 @@ old\n+@@ -2 +2 @@ new\n@@ -12 +12 @@\n"
    )


def test_negative_and_duplicate_values():
    case = LoopCase(values=[-2, -2, 0, 1], threshold=-2, expected=-3)
    assert accumulate(case, (">=", "sum")) == -3
    assert accumulate(case, (">=", "count")) == 4
    assert accumulate(case, ("==", "count")) == 2
