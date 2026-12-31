from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from automaintainer.ci_repair import job_issue
from automaintainer.dashboard import create_app
from automaintainer.domain import ExecutionState
from automaintainer.observability import repo_id
from automaintainer.proposals import stamp
from automaintainer.qa import BASE, FIX
from automaintainer.workflow import Store


@pytest.mark.parametrize(
    "mode",
    [
        "approve",
        "reject",
        "cancelled",
        "stale",
        "source",
        "disabled",
        "mismatch",
        "sandbox",
        "tests",
        "digest",
        "blocked",
    ],
)
def test_local_ci_decision(tmp_path, mode, monkeypatch):
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    root = tmp_path / "checkout"
    (root / ".git").mkdir(parents=True)
    head = "a" * 40
    (root / ".git/HEAD").write_text(head)
    (root / "calculator.py").write_text(BASE)
    hooks = tmp_path / "events.sqlite"
    with closing(Store(hooks)) as store, store.db:
        store.db.execute("CREATE TABLE ci_jobs(job,head,state,proposal)")
        state = ExecutionState(status="WAITING_FOR_APPROVAL")
        state.trace.repo_id = repo_id(root)
        state.trace.review = "APPROVED"
        state.trace.tests = ["FAIL", "PASS"]
        state.dashboard_diff = "private raw content"
        state.proposal_digest = stamp(root, job_issue(42), False)
        store.save(state)
        store.db.execute("INSERT INTO ci_jobs VALUES(?,?,?,?)", (42, head, state.status, state.id))
    client = TestClient(
        create_app(
            tmp_path / "local.db",
            tmp_path,
            None,
            8765,
            "a" * 48,
            hooks,
            None if mode == "disabled" else root,
        ),
        base_url="http://127.0.0.1:8765",
    )
    url = f"/api/ci/42/{state.id}/" + ("reject" if mode == "reject" else "approve")
    headers = {"X-AM-Action": "ci-decision"}
    assert client.post(url, headers=headers).status_code == 401
    client.auth = ("am", "a" * 48)
    res = client.get("/api/runs")
    assert "private raw content" not in res.text
    assert res.json()["ci"][0]["verified"] == (mode != "disabled")
    assert client.post(url, headers={"X-AM-Action": "cancel"}).status_code == 403
    assert (
        client.post(url, headers={**headers, "origin": "https://other.invalid"}).status_code == 403
    )
    if mode == "stale":
        (root / ".git/HEAD").write_text("b" * 40)
    if mode == "source":
        (root / "calculator.py").write_text(FIX)
    if mode == "blocked":
        monkeypatch.setenv("AM_MAX_LEVEL", "1")
    if mode == "mismatch":
        url = url.replace("/42/", "/43/")
    with closing(Store(hooks)) as store, store.db:
        if mode == "cancelled":
            store.cancel(state.id)
        if mode in ("sandbox", "tests", "digest"):
            if mode == "sandbox":
                state.sandbox_proposal = True
            if mode == "tests":
                state.trace.tests = ["FAIL"]
            if mode == "digest":
                state.proposal_digest = "b" * 64
            store.save(state)
    response = client.post(url, headers=headers)
    if mode in ("approve", "reject"):
        assert response.status_code == 200 and response.json()["publication_allowed"] is False
        assert client.post(url, headers=headers).status_code == 409
        assert client.get("/api/runs").json()["ci"][0]["status"] == (
            "APPROVED" if mode == "approve" else "REJECTED"
        )
    else:
        assert response.status_code == (403 if mode == "disabled" else 409)
        with closing(Store(hooks)) as store:
            assert store.get(state.id).status == "WAITING_FOR_APPROVAL"
    assert (root / "calculator.py").read_text() == (FIX if mode == "source" else BASE)
