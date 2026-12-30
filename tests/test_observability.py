import json
from contextlib import closing
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from automaintainer.cli import app
from automaintainer.domain import Issue
from automaintainer.observability import export
from automaintainer.workflow import Store, execute


@pytest.fixture
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "metrics.sqlite"
    monkeypatch.setenv("AM_DB", str(path))
    monkeypatch.delenv("AM_OLLAMA_MODEL", raising=False)
    return path


def test_memory(local: Path, tmp_path: Path) -> None:
    runner = CliRunner()
    target = ["--repo", "examples/sample_repository"]
    args = [
        "review-patch",
        "--issue",
        "examples/issues/bug.json",
        *target,
        "--proposal",
        "examples/partial.json",
    ]
    rejected = runner.invoke(app, [*args, "--attempts", "1"])
    key = json.loads(rejected.stdout)["execution_id"]
    assert runner.invoke(app, ["accept", key, *target]).exit_code == 2
    result = runner.invoke(app, args)
    key = json.loads(result.stdout)["execution_id"]
    assert json.loads(runner.invoke(app, ["memory", *target]).stdout) == []
    other = ["--repo", str(tmp_path / "other")]
    assert runner.invoke(app, ["accept", key, *other]).exit_code == 2
    for _ in range(2):
        assert runner.invoke(app, ["accept", key, *target]).exit_code == 0
    memories = json.loads(runner.invoke(app, ["memory", *target]).stdout)
    assert len(memories) == 1 and memories[0]["solution"]
    assert memories[0]["tests"] == ["FAIL", "FAIL", "PASS"]
    assert memories[0]["lines_changed"] == 2
    with closing(Store(local)) as db:
        assert db.get(json.loads(rejected.stdout)["execution_id"]).trace.failure == "CODE_FAILED"
    assert json.loads(runner.invoke(app, ["memory", *other]).stdout) == []
    recent = json.loads(runner.invoke(app, ["history", *target]).stdout)
    assert [r["outcome"] for r in recent] == ["APPROVED", "REJECTED"]
    with closing(Store(local)) as store:
        state = store.get(key)
        state.trace.started_ns = 1
        store.save(state)
        assert store.prune(30) == 1 and store.get(key).id == key
        assert store.prune(30, True) == 1
        assert store.db.execute("SELECT COUNT(*) FROM accepted").fetchone() == (0,)
        assert len(store.recent(None, 5)) == 1


def test_redaction(local: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with closing(Store(local)) as store:
        issue = Issue(title="Sensitive", body="password=not-a-real-secret", issue_number=5)
        run = execute(issue, store)
        assert "not-a-real-secret" not in store.get(run.id).model_dump_json()
        for field in ("client_secret", "access_token", "service_api_key"):
            item = execute(Issue(title="Bug", body=f"{field}=example-value"), store)
            raw = store.db.execute("SELECT payload FROM runs WHERE id=?", (item.id,)).fetchone()[0]
            assert "example-value" not in raw and "[REDACTED]" in raw
        assert run.trace.issue_number == 5
        monkeypatch.setenv("AM_REDACTION", "strict")
        run = execute(
            Issue(title="Bug", body="subtract should return three"),
            store,
            Path("examples/sample_repository"),
        )
        assert run.plan
        saved = store.get(run.id)
        assert not saved.plan and not saved.repository and not saved.evidence
        assert "subtract" not in saved.model_dump_json()


def test_export(local: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with closing(Store(local)) as store:
        run = execute(
            Issue(title="Bug", body="subtract should return three"),
            store,
            Path("examples/sample_repository"),
        )
        monkeypatch.setenv("LANGFUSE_BASE_URL", "https://example.invalid")
        monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "public")
        monkeypatch.setenv("LANGFUSE_SECRET_KEY", "test-only")

        def handle(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/api/public/otel/v1/traces"
            assert request.headers["authorization"].startswith("Basic ")
            assert b"subtract" not in request.content and b"calculator" not in request.content
            assert run.trace.repo_id.encode() not in request.content
            spans = json.loads(request.content)["resourceSpans"][0]["scopeSpans"][0]["spans"]
            assert len(spans) == 1 + len(run.trace.spans)
            assert all(s["parentSpanId"] == spans[0]["spanId"] for s in spans[1:])
            return httpx.Response(200, json={})

        export(run, httpx.MockTransport(handle))
        with pytest.raises(httpx.HTTPStatusError):
            export(run, httpx.MockTransport(lambda req: httpx.Response(503)))
        assert store.get(run.id).trace.elapsed_ms > 0
        monkeypatch.setenv("LANGFUSE_BASE_URL", "http://example.invalid")
        with pytest.raises(ValueError):
            export(run, httpx.MockTransport(handle))
