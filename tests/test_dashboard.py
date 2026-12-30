from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from automaintainer.cli import finish
from automaintainer.dashboard import create_app
from automaintainer.domain import ExecutionState, Issue
from automaintainer.workflow import Store, execute


def test_local_dashboard(tmp_path: Path) -> None:
    db = tmp_path / "local.sqlite"
    assets = tmp_path / "static"
    assets.mkdir()
    (assets / "index.html").write_text("monitor")
    report = Path("reports/phase13-repeat/results.json")
    client = TestClient(
        create_app(db, assets, report, 8765, "a" * 48), base_url="http://127.0.0.1:8765"
    )
    assert client.get("/").status_code == 401
    assert client.get("/api/runs").status_code == 401
    assert client.post("/api/cancel/key", headers={"X-AM-Action": "cancel"}).status_code == 401
    assert client.get("/api/runs", auth=("am", "b" * 48)).status_code == 401
    client.auth = ("am", "a" * 48)
    assert client.get("/").text == "monitor"
    assert (
        client.get("/", headers={"sec-fetch-site": "cross-site", "sec-fetch-dest": "document"}).text
        == "monitor"
    )
    assert client.get("/api/runs", headers={"host": "rebinding.example"}).status_code == 403
    assert client.get("/api/runs", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    with closing(Store(db)) as store:
        run = ExecutionState(status="PLANNING")
        run.trace.tests = ["FAILED", "PASSED"]
        run.trace.solution = "private"
        store.save(run)
        result = client.get("/api/runs")
        assert result.headers["cache-control"] == "no-store"
        assert "private" not in result.text
        assert result.json()["scores"]["single"]["runs"] == 20
        assert result.json()["runs"][0]["tests"] == run.trace.tests
        url = "/api/cancel/" + run.id
        headers = {"X-AM-Action": "cancel"}
        assert client.post(url).status_code == 403
        assert (
            client.post(url, headers={**headers, "origin": "https://other.example"}).status_code
            == 403
        )
        assert not store.cancelled(run.id)
        assert client.post(url, headers=headers).status_code == 202
        assert store.cancelled(run.id)
        assert client.post(url, headers=headers).status_code == 409
        assert client.post(url + "missing", headers=headers).status_code == 404
        for status in ("COMPLETED", "WAITING_FOR_APPROVAL", "FAILED"):
            done = ExecutionState(status=status)
            store.save(done)
            assert client.post("/api/cancel/" + done.id, headers=headers).status_code == 409
            assert not store.cancelled(done.id)


@pytest.mark.parametrize(
    ("enabled", "mode", "retained"),
    [("0", "standard", False), ("1", "standard", True), ("1", "strict", False)],
)
def test_diff_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, enabled: str, mode: str, retained: bool
) -> None:
    db = tmp_path / "runs.sqlite"
    monkeypatch.setenv("AM_DB", str(db))
    monkeypatch.setenv("AM_STORE_DIFFS", enabled)
    monkeypatch.setenv("AM_REDACTION", mode)
    run = ExecutionState(status="COMPLETED")
    finish(run, tmp_path / "target", "DEVELOPER", 1, "PREVIEW", "@@\n+access_token=example")
    with closing(Store(db)) as store:
        diff = store.get(run.id).dashboard_diff
        assert bool(diff) == retained
        assert "example" not in (diff or "")


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_invalid_scores(tmp_path: Path, value: str) -> None:
    report = tmp_path / "results.json"
    report.write_text(
        '{"summary":{"single":{"runs":1,"successes":1,"tokens":1,"median_ms":1,"estimated_cost":'
        + value
        + "}}}"
    )
    with pytest.raises(ValueError, match="Nonfinite"):
        create_app(tmp_path / "db", tmp_path, report, 8765, "a" * 48)


def test_cancel_before_terminal_commit(tmp_path: Path) -> None:
    db = tmp_path / "db"
    client = TestClient(
        create_app(db, tmp_path, None, 8765, "a" * 48), base_url="http://127.0.0.1:8765"
    )
    client.auth = ("am", "a" * 48)
    state = ExecutionState()
    url = "/api/cancel/" + state.id
    headers = {"X-AM-Action": "cancel"}
    results: list[int] = []
    with closing(Store(db)) as store:

        def interleave(sql: str) -> None:
            # SQLite invokes this just before acquiring the checkpoint write lock.
            if sql == "BEGIN IMMEDIATE" and not results:
                with closing(Store(db)) as reader:
                    if reader.get(state.id).status == "ANALYZING_ISSUE":
                        results.append(client.post(url, headers=headers).status_code)

        store.db.set_trace_callback(interleave)
        final = execute(
            Issue(title="Bug", body="subtract(5, 2) returns 7 but should return 3"),
            store,
            state=state,
        )
        assert results == [202]
        assert final.status == store.get(state.id).trace.outcome == "CANCELLED"
        assert client.post(url, headers=headers).status_code == 409


def test_legacy_webhooks_and_screened_conclusions(tmp_path: Path) -> None:
    import sqlite3

    hooks = tmp_path / "sandbox.db"
    with closing(sqlite3.connect(hooks)) as db, db:
        db.executescript("""
        CREATE TABLE webhook_analysis(delivery,number,state,model,classification,decision,tokens,created);
        INSERT INTO webhook_analysis VALUES('private-id',1,'QUEUED',NULL,NULL,NULL,0,1);
        """)
    app = create_app(tmp_path / "local.db", tmp_path, None, 8765, "b" * 48, hooks)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert client.get("/api/runs").status_code == 401
        client.auth = ("am", "b" * 48)
        assert client.get("/api/runs").json()["webhooks"][0]["state"] == "LEGACY"
        with closing(sqlite3.connect(hooks)) as db, db:
            db.executescript("""
            CREATE TABLE webhook_jobs(delivery,head,attempts,conclusion);
            INSERT INTO webhook_analysis VALUES('second',2,'COMPLETED','qwen','bug','investigate',50,2);
            INSERT INTO webhook_jobs VALUES('second','abc',1,'access_token=example');
            """)
        result = client.get("/api/runs")
        assert "private-id" not in result.text and "access_token" not in result.text
        assert result.json()["webhooks"][0]["conclusion"] is None
        assert result.json()["webhooks"][1]["state"] == "LEGACY"
