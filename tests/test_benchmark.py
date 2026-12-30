import json
from pathlib import Path

import httpx
import pytest

from automaintainer.benchmark import MODES, Proposal, trial
from automaintainer.grading import grade
from automaintainer.reporting import reports

DATA = json.loads(Path("benchmarks/tasks.json").read_bytes())
FILES = DATA["files"]


@pytest.mark.parametrize(
    "task,expr",
    list(enumerate(["x - y", "max(x, y)", "x >= 0", "x * y", "x + y", "abs(x - y)", "unchanged"])),
)
def test_oracle(task, expr):
    case = DATA["tasks"][task]
    result = Proposal(
        decision="edit",
        path=case["path"],
        expression=expr,
        confidence=True,
        docstring="Return x squared.",
    )
    assert grade(case, result, FILES, list(FILES))["success"]
    if task == 6:
        result.docstring = "def square(x, y):..."
        assert not grade(case, result, FILES, list(FILES))["success"]
    assert not grade(case, result, FILES, [])["success"]


class Stub:
    def search(self, *args):
        return []


def test_reports_and_boundaries(tmp_path):
    def handle(request):
        body = json.loads(request.content)
        assert "tests" not in body["messages"][1]["content"]
        assert "criteria" not in body["messages"][1]["content"]
        return httpx.Response(
            200,
            json={
                "prompt_eval_count": 5,
                "eval_count": 3,
                "message": {
                    "content": json.dumps(
                        {
                            "decision": "edit",
                            "path": "subtract.py",
                            "expression": "x - y",
                            "confidence": True,
                            "docstring": "<script>",
                        }
                    )
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        rows = [trial(Stub(), FILES, DATA["tasks"][0], mode, 42, client, "test") for mode in MODES]
        for mode in MODES:
            blocked = trial(Stub(), FILES, DATA["tasks"][-1], mode, 42, client, "test")
            assert blocked["success"] and blocked["attempts"] == 0
    assert [r["success"] for r in rows] == [True, False, False, False]
    (tmp_path / "trials.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    summary = reports(tmp_path, 1)
    assert summary["single"]["cost_per_success"] == 8 / 1_000_000
    assert summary["semantic"]["cost_per_success"] is None
    assert len(json.loads((tmp_path / "results.json").read_bytes())["trials"]) == 4
    assert "subtract.py" in (tmp_path / "report.html").read_text()
    assert len((tmp_path / "trials.csv").read_text().splitlines()) == 5


def test_transport_failure_visible():
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        row = trial(Stub(), FILES, DATA["tasks"][0], "single", 42, client, "test")
    assert row["error"] == "HTTPStatusError" and not row["success"] and row["attempts"] == 1
