import hmac
import json
import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from automaintainer import ci_webhook
from automaintainer.cli import app
from automaintainer.github import GitHub, Settings
from automaintainer.sandbox import REPO, REPO_ID
from automaintainer.webhook import create_app
from automaintainer.webhook_analysis import drain


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("normal", "QUEUED"),
        ("failed", "QUEUED"),
        ("restart", "QUEUED"),
        ("interrupted", "QUEUED"),
        ("off", "IGNORED"),
        ("passed", "IGNORED"),
        ("branch", "IGNORED"),
        ("bot", "IGNORED"),
        ("wrong", "CANCELLED"),
        ("sender", 403),
        ("signature", 401),
        ("installation", 403),
        ("job", 400),
    ],
)
def test_delivery(tmp_path, mode, expected, monkeypatch):
    root = tmp_path / "checkout"
    (root / ".git").mkdir(parents=True)
    head = "a" * 40
    (root / ".git/HEAD").write_text(head)
    secret = uuid4().hex
    db = tmp_path / "events.sqlite"
    cfg = Settings.model_validate(
        {
            "app_id": 1,
            "installation_id": 2,
            "repository_id": REPO_ID,
            "repository": REPO,
            "webhook_secret": secret,
            "private_key": tmp_path / "unused",
            "database": db,
            "webhook_ollama": True,
            "ci_checkout": None if mode == "off" else root,
        }
    )
    event = {
        "action": "completed",
        "repository": {"id": REPO_ID, "full_name": REPO},
        "installation": {"id": 3 if mode == "installation" else 2},
        "sender": {
            "login": "SrCastaman",
            "type": "Bot" if mode == "bot" else "User",
            "id": 9 if mode == "sender" else 58089737,
        },
        "workflow_job": {
            "id": True if mode == "job" else 5,
            "status": "completed",
            "conclusion": "success" if mode == "passed" else "failure",
            "head_branch": "main" if mode == "branch" else "automaintainer/phase28-ci",
            "head_sha": "b" * 40 if mode == "wrong" else head,
            "name": "Signed subtraction",
        },
    }
    calls = []

    def repair(path, store, transport, *, expected_job):
        assert path == root and expected_job == (head, 5)
        calls.append(expected_job)
        if mode == "failed":
            raise ValueError("private failure")
        return {"id": "local", "status": "WAITING_FOR_APPROVAL"}

    monkeypatch.setattr(ci_webhook, "repair", repair)
    if mode in ("restart", "interrupted"):
        monkeypatch.setattr("automaintainer.webhook.drain", lambda api: None)
    client = TestClient(create_app(cfg))

    def send():
        raw = json.dumps(event).encode()
        sig = hmac.digest(secret.encode(), raw, "sha256").hex()
        return client.post(
            "/webhooks/github",
            content=raw,
            headers={
                "X-GitHub-Event": "workflow_job",
                "X-GitHub-Delivery": str(uuid4()),
                "X-Hub-Signature-256": "sha256=" + ("bad" if mode == "signature" else sig),
            },
        )

    response = send()
    if isinstance(expected, int):
        assert response.status_code == expected and not calls
        return
    assert response.json()["status"] == expected
    if expected != "QUEUED":
        assert not calls
        return
    assert send().json()["status"] == "DUPLICATE"
    event["extra"] = "different body"
    assert send().json()["status"] == "DUPLICATE"
    if mode == "interrupted":
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("UPDATE ci_jobs SET state='RUNNING'")
    drain(GitHub(cfg))
    assert len(calls) == int(mode != "interrupted")
    output = CliRunner().invoke(app, ["sandbox-inbox", "--db", str(db)])
    assert output.exit_code == 0
    rows = json.loads(output.stdout)
    assert len(rows) == 1
    assert rows[0]["processing_result"] == {"failed": "FAILED", "interrupted": "INTERRUPTED"}.get(
        mode, "WAITING_FOR_APPROVAL"
    )
    assert "private failure" not in output.stdout
