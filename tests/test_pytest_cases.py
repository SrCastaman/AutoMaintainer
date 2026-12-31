import json
import shutil
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer import proposals
from automaintainer.cli import app, proposal_input
from automaintainer.pytest_cases import extract
from automaintainer.workflow import Store

TEST = "tests/test_stock.py"
ISSUE = "examples/inventory-issue.json"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    shutil.copytree("examples/inventory", folder)
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    return folder


def test_cli(repo, monkeypatch):
    calls = []

    def answer(self, req, **kwargs):
        assert str(req.url) == "http://127.0.0.1:11434/api/chat"
        assert b"pytest.mark" not in req.content and b"test_reservation" not in req.content
        calls.append(req.url)
        return httpx.Response(
            200,
            request=req,
            json={
                "done": True,
                "prompt_eval_count": 10,
                "eval_count": 3,
                "message": {"content": json.dumps({"replacement": ">="})},
            },
        )

    monkeypatch.setattr(httpx.Client, "send", answer)
    args = ["--repo", str(repo), "--issue", ISSUE, "--pytest-file", TEST]
    runner = CliRunner()
    before = (repo / "src/warehouse/stock.py").read_bytes()
    proposed = runner.invoke(app, ["propose", *args])
    assert proposed.exit_code == 0, proposed.output
    result = json.loads(proposed.stdout)
    assert result["baseline_failures"] == 2 and result["cases"] == 5
    assert result["status"] == "WAITING_FOR_APPROVAL" and not result["publication_allowed"]
    key = result["id"]
    decision = ["decide", key, "--approve", *args]
    assert runner.invoke(app, [*decision, "--publish"]).exit_code != 0
    test = repo / TEST
    old = test.read_bytes()
    test.write_bytes(old + b"# edited after review")
    assert runner.invoke(app, decision).exit_code != 0
    test.write_bytes(old)
    assert runner.invoke(app, decision).exit_code == 0
    assert (repo / "src/warehouse/stock.py").read_bytes() == before and len(calls) == 1


@pytest.mark.parametrize(
    "old,new",
    [
        ("import pytest", "import pytest; raise RuntimeError()"),
        ("import can_reserve", "import can_reserve as reserve"),
        ("warehouse.stock", "other.stock"),
        ("pytest.mark.parametrize", "other.mark.parametrize"),
        ("1, 1, True", "1, 1, get_value()"),
        ("1, 1, True", "True, 1, True"),
        ("1, 1, True", "1, 1, 1.0"),
        ("1, 1, True", "1, 1"),
        ('available, requested, expected"', 'requested, available, expected"'),
        ("== expected", "!= expected"),
        ("== expected", "== expected or True"),
        ("assert can_reserve(available, requested)", "assert can_reserve(requested, available)"),
        ("def test_reservation", "@pytest.mark.skip\ndef test_reservation"),
        ("def test_reservation(available,", "def test_reservation(available: run(),"),
    ],
)
def test_reject_dynamic_or_mismatched_cases(repo, old, new):
    test = repo / TEST
    source = test.read_text()
    assert old in source
    test.write_text(source.replace(old, new))
    with pytest.raises(ValueError):
        extract(repo, TEST)


def test_drift(repo, tmp_path):
    checks = extract(repo, TEST)
    test = repo / TEST
    test.write_text(test.read_text() + "# changed")
    with closing(Store(tmp_path / "review.sqlite")) as store, pytest.raises(ValueError):
        proposals.propose(repo, proposal_input(Path(ISSUE)), store, checks=checks)


def test_root_layout_and_shadowing(repo):
    shutil.copytree(repo / "src/warehouse", repo / "warehouse")
    with pytest.raises(ValueError):
        extract(repo, TEST)
    (repo / "src/warehouse/stock.py").unlink()
    assert extract(repo, TEST).path == "warehouse/stock.py"


@pytest.mark.parametrize(
    "path", ["../test_stock.py", "/tmp/test.py", "tests/../test_stock.py", "vendor/test_stock.py"]
)
def test_bad_path(repo, path):
    with pytest.raises(ValueError):
        extract(repo, path)
