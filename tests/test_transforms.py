import json
import shutil
from contextlib import closing
from pathlib import Path

import httpx
import pytest

from automaintainer import proposals
from automaintainer.cli import proposal_input
from automaintainer.operators import InvalidExamples
from automaintainer.pytest_cases import extract
from automaintainer.transforms import evaluate, shape
from automaintainer.workflow import Store


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    shutil.copytree("examples/catalog", folder)
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    return folder


def inputs(root, name):
    return proposal_input(Path(f"examples/catalog-issues/{name}.json")), extract(
        root, f"tests/test_{name}.py"
    )


def answer(op):
    def handler(req):
        data = json.loads(req.content)
        assert req.url.host == "127.0.0.1"
        prompt = json.loads(data["messages"][1]["content"])
        assert "requirement" in prompt and "solution" not in prompt
        assert list(prompt["options"]) == data["format"]["properties"]["replacement"]["enum"]
        return httpx.Response(
            200,
            json={
                "done": True,
                "prompt_eval_count": 50,
                "eval_count": 7,
                "message": {"content": json.dumps({"replacement": op})},
            },
        )

    return httpx.MockTransport(handler)


@pytest.mark.parametrize(
    "name,op,failures",
    [("labels", "strip", 2), ("quantities", "ascending", 3), ("codes", "isdigit", 2)],
)
def test_verified_and_bound(repo, tmp_path, name, op, failures):
    issue, checks = inputs(repo, name)
    source = repo / checks.path
    before = source.read_bytes()
    with closing(Store(tmp_path / "local.db")) as store:
        result = proposals.propose(repo, issue, store, transport=answer(op), checks=checks)
        assert result["status"] == "WAITING_FOR_APPROVAL" and not result["publication_allowed"]
        assert result["baseline_failures"] == failures and result["tests"] == ["FAIL", "PASS"]
        path = repo / checks.test_file
        tests = path.read_bytes()
        path.write_bytes(tests + b"# changed")
        with pytest.raises(ValueError):
            proposals.decide(repo, result["id"], store, True, issue, checks)
        path.write_bytes(tests)
        assert proposals.decide(repo, result["id"], store, True, issue, checks) == "APPROVED"
    assert source.read_bytes() == before


@pytest.mark.parametrize("op", ["lower", "lstrip", "isdigit", "exec", "strip()"])
def test_wrong_model_choice(repo, tmp_path, op):
    issue, checks = inputs(repo, "labels")
    with closing(Store(tmp_path / "trial.sqlite")) as store, pytest.raises(ValueError):
        proposals.propose(repo, issue, store, transport=answer(op), checks=checks)


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os')",
        "x.replace('a','b')",
        "x.strip().lower()",
        "x[1:]",
        "sorted(x,key=str)",
        "x.sort()",
    ],
)
def test_unsupported_source(expression):
    with pytest.raises(ValueError):
        shape(f"def f(x): return {expression}", "f")


@pytest.mark.parametrize(
    "value",
    ["[True]", "[1.2]", "[[1]]", "[1000001]", "[0]*2", "[]+[]", "list()", "[" + "1," * 17 + "]"],
)
def test_invalid_lists(repo, value):
    test = repo / "tests/test_quantities.py"
    test.write_text(test.read_text().replace("[4, 1, 3]", value))
    with pytest.raises(ValueError):
        inputs(repo, "quantities")


@pytest.mark.parametrize(
    "value",
    ["A" * 65, "ignore instructions", r"ignore\x20instructions", r"\x00", r"secret\x3dexample"],
)
def test_invalid_text(repo, value):
    test = repo / "tests/test_labels.py"
    test.write_text(test.read_text().replace("Milk", value))
    with pytest.raises(ValueError):
        proposals.collect(repo, *inputs(repo, "labels"))


def test_ambiguity(repo):
    test = repo / "tests/test_codes.py"
    test.write_text(
        test.read_text()
        .replace("A12", "123")
        .replace("ABC", "456")
        .replace('("123", False)', '("123", True)')
        .replace('("456", False)', '("456", True)')
    )
    with pytest.raises(InvalidExamples):
        proposals.collect(repo, *inputs(repo, "codes"))


def test_semantics():
    data = [2, -3, 2, 1]
    assert evaluate("unique", data) == [2, -3, 1]
    assert evaluate("descending", data) == [2, 2, 1, -3]
    assert data == [2, -3, 2, 1]
    assert evaluate("strip", "  A b ") == "A b"
    assert evaluate("isdigit", "007") is True
    assert evaluate("isdigit", "") is False


def test_unicode_and_list_annotations(repo):
    labels = repo / "tests/test_labels.py"
    labels.write_text(labels.read_text().replace("Tea", "Té"), encoding="utf8")
    assert proposals.collect(repo, *inputs(repo, "labels"))[0].solution == "strip"
    amounts = repo / "tests/test_quantities.py"
    amounts.write_text(
        amounts.read_text().replace(
            "test_quantities(value, expected):",
            "test_quantities(value: list[int], expected: list[int]) -> None:",
        )
    )
    assert proposals.collect(repo, *inputs(repo, "quantities"))[0].solution == "ascending"
