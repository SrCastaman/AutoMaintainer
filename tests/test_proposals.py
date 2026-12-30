import json
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer import proposals
from automaintainer.cli import app
from automaintainer.domain import Issue
from automaintainer.qa import BASE
from automaintainer.workflow import Store

ISSUE = Issue.model_validate_json(Path("examples/issues/bug.json").read_bytes())


@pytest.fixture
def root(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / "calculator.py").write_text(BASE, encoding="utf8")
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    return folder


def reply(after="left - right", path="calculator.py", done=True):
    def handler(req):
        assert str(req.url) == "http://127.0.0.1:11434/api/chat"
        payload = json.loads(req.content)
        assert payload["model"] == "qwen2.5:7b"
        assert json.loads(payload["messages"][1]["content"])["calculator.py"] == BASE
        assert "left - right" not in req.content.decode()
        return httpx.Response(
            200,
            json={
                "done": done,
                "prompt_eval_count": 10,
                "eval_count": 20,
                "message": {
                    "content": json.dumps({"before": "left + right", "after": after, "path": path})
                },
            },
        )

    return httpx.MockTransport(handler)


@pytest.mark.parametrize("approval", [True, False])
def test_local_decision(root, tmp_path, approval):
    with closing(Store(tmp_path / "local.db")) as store:
        result = proposals.propose(root, ISSUE, store, transport=reply())
        key = result["id"]
        assert result["tests"] == ["FAIL", "PASS"]
        assert result["status"] == "WAITING_FOR_APPROVAL" and not result["publication_allowed"]
        assert store.get(key).trace.outcome == "WAITING_FOR_APPROVAL"
        args = ["decide", key, "--repo", str(root), "--issue", "examples/issues/bug.json"]
        assert CliRunner().invoke(app, args).exit_code != 0
        assert CliRunner().invoke(app, args + ["--approve", "--reject"]).exit_code != 0
        verdict = CliRunner().invoke(app, args + ["--approve" if approval else "--reject"])
        assert verdict.exit_code == 0, verdict.output
        assert json.loads(verdict.stdout) == {
            "status": "APPROVED" if approval else "REJECTED",
            "publication_allowed": False,
        }
        assert CliRunner().invoke(app, args + ["--approve"]).exit_code != 0
        assert (root / "calculator.py").read_text() == BASE


@pytest.mark.parametrize(
    "transport",
    [
        reply("abs(left - right)"),
        reply("3"),
        reply("invalid()"),
        reply(path="../calculator.py"),
        reply(done=False),
    ],
)
def test_bad_proposal_never_replaced(root, tmp_path, transport):
    with closing(Store(tmp_path / "local.db")) as store:
        with pytest.raises(ValueError):
            proposals.propose(root, ISSUE, store, transport=transport)
        state = store.recent(None, 1)[0]
        assert state.status == "FAILED" and not state.proposal_digest
        assert (root / "calculator.py").read_text() == BASE


def test_stale_approval(root, tmp_path, monkeypatch):
    with closing(Store(tmp_path / "local.db")) as store:
        key = proposals.propose(root, ISSUE, store, transport=reply())["id"]
        with pytest.raises(ValueError):
            proposals.decide(root, key, store, True, ISSUE.model_copy(update={"title": "Changed"}))
        with pytest.raises(ValueError):
            proposals.decide(tmp_path, key, store, False)
        monkeypatch.setenv("AM_MAX_LEVEL", "1")
        with pytest.raises(ValueError):
            proposals.decide(root, key, store, True, ISSUE)
        monkeypatch.setenv("AM_MAX_LEVEL", "2")
        (root / "calculator.py").write_text(BASE + "# drift")
        with pytest.raises(ValueError):
            proposals.decide(root, key, store, True, ISSUE)
        assert store.get(key).status == "WAITING_FOR_APPROVAL"


def test_no_unsafe_inference(root, tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail("unexpected inference")

    monkeypatch.setattr(proposals, "generate", forbidden)
    with closing(Store(tmp_path / "local.db")) as store:
        for delta in [
            {"body": ISSUE.body.replace("return 3", "return 30")},
            {"title": "update production password"},
        ]:
            with pytest.raises(ValueError):
                proposals.propose(root, ISSUE.model_copy(update=delta), store)
        monkeypatch.setenv("AM_MAX_LEVEL", "1")
        with pytest.raises(ValueError):
            proposals.propose(root, ISSUE, store)
