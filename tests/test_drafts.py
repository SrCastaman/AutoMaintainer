import json
from contextlib import closing

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer import proposals
from automaintainer.cli import app
from automaintainer.domain import Issue
from automaintainer.drafts import BRANCH, TITLE, draft
from automaintainer.qa import BASE, FIX
from automaintainer.sandbox import REPO, REPO_ID
from automaintainer.workflow import Store

MAIN = "a" * 40
HEAD = "b" * 40
BR = BRANCH.format(number=1, base=MAIN[:12])
ISSUE = Issue(
    issue_number=1,
    title="Incorrect subtract result",
    body="subtract(5, 2) returns 7 but should return 3 in calculator.py.",
)


@pytest.fixture
def ready(tmp_path, monkeypatch):
    root = tmp_path / "sandbox"
    (root / ".git").mkdir(parents=True)
    (root / ".git/HEAD").write_text(MAIN)
    (root / "calculator.py").write_text(BASE)
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    monkeypatch.setenv("AM_SANDBOX_TOKEN", "test-only")
    monkeypatch.setenv("AM_DB", str(tmp_path / "local.db"))
    monkeypatch.setattr(proposals, "sandbox_issue", lambda *_: ISSUE)
    change = {"path": "calculator.py", "before": "left + right", "after": "left - right"}
    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200,
            json={
                "done": True,
                "prompt_eval_count": 12,
                "eval_count": 5,
                "message": {"content": json.dumps(change)},
            },
        )
    )
    with closing(Store(tmp_path / "local.db")) as store:
        key = proposals.propose(root, ISSUE, store, True, transport)["id"]
        proposals.decide(root, key, store, True)
        yield root, store, key


class Remote:
    def __init__(self, mode=""):
        self.mode = mode
        self.writes = []
        self.ref = mode == "collision"
        self.open = mode == "equivalent"
        self.reads = 0
        self.authenticated_reads = 0
        self.all_reads = 0

    def request(self, req):
        assert req.url.host == "api.github.com"
        prefix = "/repos/" + REPO
        assert req.url.path.startswith(prefix)
        path = req.url.path[len(prefix) :]
        ref = "other" if self.mode == "equivalent" else BR
        pr = {
            "head": {"sha": HEAD, "ref": ref, "repo": {"id": REPO_ID}},
            "base": {"sha": MAIN, "ref": "main"},
            "number": 2,
            "state": "open",
            "draft": True,
        }
        if req.method == "POST":
            assert req.headers["authorization"] == "Bearer test-only"
            self.writes.append(path)
            body = json.loads(req.content)
            if path == "/git/trees":
                assert body == {
                    "base_tree": "c" * 40,
                    "tree": [
                        {"path": "calculator.py", "type": "blob", "mode": "100644", "content": FIX}
                    ],
                }
                return httpx.Response(201, json={"sha": "d" * 40})
            if path == "/git/commits":
                assert body["parents"] == [MAIN] and body["tree"] == "d" * 40
                return httpx.Response(201, json={"sha": HEAD})
            if path == "/git/refs":
                assert not self.ref and body == {"ref": "refs/heads/" + BR, "sha": HEAD}
                self.ref = True
                return httpx.Response(201, json={})
            assert path == "/pulls" and self.ref
            assert body["draft"] and body["base"] == "main" and body["head"] == BR
            if self.mode == "outage":
                return httpx.Response(503)
            self.open = True
            return httpx.Response(201, json=pr)
        assert req.method == "GET"
        self.all_reads += 1
        if req.headers.get("authorization") == "Bearer test-only":
            self.authenticated_reads += 1
        if path == "":
            self.reads += 1
            if self.mode == "redirect":
                return httpx.Response(302, headers={"Location": "https://example.invalid"})
            return httpx.Response(
                200,
                json={
                    "id": 0 if self.mode == "wrong" else REPO_ID,
                    "full_name": REPO,
                    "default_branch": "main",
                    "private": False,
                    "archived": False,
                },
            )
        if path == "/issues/1":
            return httpx.Response(
                200,
                json={
                    "state": "open",
                    "number": 1,
                    "title": ISSUE.title,
                    "body": "changed" if self.mode == "edited" else ISSUE.body,
                },
            )
        if path == "/git/ref/heads/main":
            return httpx.Response(
                200,
                json={
                    "object": {"sha": HEAD if self.mode == "moving" and self.reads > 1 else MAIN}
                },
            )
        if path == "/contents/calculator.py":
            return httpx.Response(200, text=BASE if req.url.params["ref"] == MAIN else FIX)
        if path == "/pulls":
            return httpx.Response(200, json=[pr] if self.open else [])
        if path == "/pulls/2":
            return httpx.Response(200, json=pr)
        if path == "/git/ref/heads/" + BR:
            if not self.ref:
                return httpx.Response(404)
            return httpx.Response(
                200, json={"ref": "refs/heads/" + BR, "object": {"type": "commit", "sha": HEAD}}
            )
        if path == "/git/commits/" + MAIN:
            return httpx.Response(200, json={"sha": MAIN, "tree": {"sha": "c" * 40}})
        if path == "/git/commits/" + HEAD:
            return httpx.Response(
                200,
                json={
                    "message": "unrelated" if self.mode == "collision" else TITLE + " (#1)",
                    "parents": [{"sha": MAIN}],
                },
            )
        assert path in ("/git/trees/" + MAIN, "/git/trees/" + HEAD)
        entries = [{"path": "calculator.py", "mode": "100644", "type": "blob", "sha": path[-40:]}]
        if self.mode == "extra" and path.endswith(HEAD):
            entries.append({"path": "unexpected.py", "mode": "100644", "type": "blob", "sha": HEAD})
        return httpx.Response(200, json={"truncated": False, "tree": entries})

    def run(self, ready, publish=True):
        return draft(*ready, publish=publish, transport=httpx.MockTransport(self.request))


def test_preview_create_and_repeat(ready):
    remote = Remote()
    assert remote.run(ready, False)["status"] == "PREVIEW"
    assert not remote.writes and remote.authenticated_reads == 0
    preview_reads = remote.all_reads
    assert remote.run(ready)["status"] == "CREATED"
    assert remote.authenticated_reads == remote.all_reads - preview_reads
    assert remote.run(ready)["status"] == "EXISTING"
    assert remote.writes == ["/git/trees", "/git/commits", "/git/refs", "/pulls"]
    assert (ready[0] / "calculator.py").read_text() == BASE


def test_retry_existing_branch(ready):
    remote = Remote("outage")
    with pytest.raises(httpx.HTTPStatusError):
        remote.run(ready)
    remote.mode = ""
    assert remote.run(ready)["status"] == "CREATED"
    assert remote.writes.count("/git/refs") == 1


def test_already_open(ready, monkeypatch):
    monkeypatch.delenv("AM_SANDBOX_TOKEN")
    result = Remote("equivalent").run(ready)
    assert result["status"] == "EXISTING" and result["writes"] == 0 and result["branch"] == "other"
    with pytest.raises(ValueError):
        Remote().run(ready)


@pytest.mark.parametrize(
    "mode",
    [
        "collision",
        "wrong",
        "redirect",
        "moving",
        "edited",
        "extra",
        "cancel",
        "local",
        "pending",
        "policy",
        "changed",
    ],
)
def test_fail_closed(ready, mode, monkeypatch):
    root, store, key = ready
    remote = Remote(mode)
    state = store.get(key)
    if mode == "cancel":
        store.cancel(key)
    if mode == "policy":
        monkeypatch.setenv("AM_MAX_LEVEL", "1")
    if mode == "changed":
        (root / "calculator.py").write_text(FIX)
    if mode == "local":
        state.sandbox_proposal = False
    if mode == "pending":
        state.status = "WAITING_FOR_APPROVAL"
    store.save(state)
    with pytest.raises((ValueError, httpx.HTTPStatusError)):
        remote.run(ready)
    assert "/git/refs" not in remote.writes and "/pulls" not in remote.writes
    if mode not in {"moving", "extra"}:
        assert not remote.writes


def test_rejection_cannot_publish(ready):
    root, _, key = ready
    assert (
        CliRunner()
        .invoke(app, ["decide", key, "--repo", str(root), "--reject", "--publish"])
        .exit_code
        != 0
    )


def test_combined_decision_and_draft(ready, monkeypatch):
    from automaintainer import drafts

    root, store, key = ready
    state = store.get(key)
    state.status = "WAITING_FOR_APPROVAL"
    state.trace.spans.pop()
    state.trace.outcome = state.status
    state.history.pop()
    store.save(state)
    remote = Remote()
    monkeypatch.setattr(
        drafts,
        "draft",
        lambda root, store, key, publish: draft(
            root, store, key, publish, httpx.MockTransport(remote.request)
        ),
    )
    result = CliRunner().invoke(app, ["decide", key, "--repo", str(root), "--approve", "--publish"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["status"] == "CREATED"
    assert remote.writes.count("/pulls") == 1 and store.get(key).status == "APPROVED"


def test_branch_move_blocks_pr(ready):
    remote = Remote()
    original = remote.request

    def moved(req):
        if remote.ref and req.url.path.endswith("/git/ref/heads/" + BR):
            return httpx.Response(
                200, json={"ref": "refs/heads/" + BR, "object": {"type": "commit", "sha": "f" * 40}}
            )
        return original(req)

    with pytest.raises(ValueError):
        draft(*ready, publish=True, transport=httpx.MockTransport(moved))
    assert remote.writes == ["/git/trees", "/git/commits", "/git/refs"]
