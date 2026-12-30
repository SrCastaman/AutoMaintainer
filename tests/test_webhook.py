import asyncio
import hmac
import json
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from automaintainer.github import Settings
from automaintainer.webhook import create_app


@pytest.fixture
def event():
    return json.loads(Path("examples/github/event.json").read_bytes())


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def hook(tmp_path, key, request):
    pem = tmp_path / "app.pem"
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    secret = uuid4().hex
    config = Settings.model_validate(
        {
            "app_id": 1,
            "installation_id": 11,
            "repository_id": 22,
            "repository": "demo/sample",
            "private_key": pem,
            "database": tmp_path / "events.sqlite",
            "webhook_secret": secret,
            "auto_analyze": True,
            "webhook_ollama": getattr(request, "param", False),
        }
    )
    calls = []
    mode = {"permission": "write"}

    def handler(request):
        path = request.url.path
        calls.append(path)
        assert request.url.host == "api.github.com"
        if path == "/app/installations/11/access_tokens":
            assert request.method == "POST"
            claims = jwt.decode(
                request.headers["authorization"][7:], key.public_key(), algorithms=["RS256"]
            )
            assert claims["iss"] == "1"
            payload = json.loads(request.content)
            assert payload["repository_ids"] == [22]
            scopes = payload["permissions"]
            assert set(scopes.values()) == {"read"}
            if mode.get("scope"):
                scopes["issues"] = "write"
            return httpx.Response(201, json={"token": "ephemeral", "permissions": scopes})
        assert request.method == "GET" and request.headers["authorization"] == "Bearer ephemeral"
        if mode.get("rate"):
            return httpx.Response(429, headers={"retry-after": "42"})
        if mode.get("offline"):
            raise httpx.ConnectError("unavailable")
        if path == "/repos/demo/sample":
            return httpx.Response(200, json={"id": 22, "default_branch": "main"})
        if path.endswith("/pulls/7/files"):
            if mode.get("moving"):
                mode["sha"] = "c" * 40
            return httpx.Response(
                200,
                json=[
                    {
                        "filename": "a.py",
                        "patch": "@@ -0,0 +1 @@\n+except:",
                        "additions": 1,
                        "deletions": 0,
                    }
                ],
            )
        if path.endswith("/collaborators/dev/permission"):
            return httpx.Response(200, json={"permission": mode["permission"], "user": {"id": 33}})
        assert path in {"/repos/demo/sample/issues/7", "/repos/demo/sample/pulls/7"}
        return httpx.Response(
            200,
            json={
                "number": 7,
                "changed_files": 1,
                "state": "open",
                "head": {"sha": mode.get("sha", "a" * 40), "ref": "feature", "repo": {"id": 99}},
                "base": {"sha": mode.get("base", "b" * 40)},
                "title": "Bug",
                "body": mode.get("body", "subtract should return three instead of seven"),
            },
        )

    app = create_app(config, httpx.MockTransport(handler))

    def post(data, event="issues", valid=True, delivery=None):
        body = json.dumps(data).encode()
        headers = {
            "X-GitHub-Event": event,
            "X-GitHub-Delivery": delivery or str(uuid4()),
            "X-Hub-Signature-256": "sha256=" + hmac.digest(secret.encode(), body, "sha256").hex()
            if valid
            else "wrong",
        }

        async def send():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://local"
            ) as client:
                return await client.post("/webhooks/github", headers=headers, content=body)

        return asyncio.run(send())

    return post, calls, mode


def test_signed(hook, event):
    post, calls, _ = hook
    delivery = str(uuid4())
    assert post(event, valid=False).status_code == 401
    assert not calls
    result = post(event, delivery=delivery).json()
    assert result["status"] == "ANALYZED" and result["kind"] == "issue"
    assert result["dry_run"] and not result["publication_allowed"]
    assert post(event).json()["status"] == "DUPLICATE"
    event["action"] = "edited"
    assert post(event, delivery=delivery).json()["status"] == "DUPLICATE"
    assert len(calls) == 4


@pytest.mark.parametrize("action", ["opened", "synchronize", "reopened", "edited"])
def test_pr(hook, event, action):
    post, calls, mode = hook
    event.update(action=action, pull_request=event.pop("issue"))
    event["pull_request"]["head"] = {"sha": "a" * 40}
    response = post(event, "pull_request").json()
    assert response["kind"] == "pull_request" and response["review"]["comments"][0]["line"] == 1
    assert calls[-1].endswith("/pulls/7")
    event["nonce"] = 1
    assert post(event, "pull_request").json()["status"] == "DUPLICATE"
    mode["base"] = "d" * 40
    event["nonce"] = 3
    assert post(event, "pull_request").json()["review"]["base"] == mode["base"]
    mode["sha"] = "c" * 40
    event["nonce"] = 2
    assert post(event, "pull_request").json()["status"] == "CANCELLED"
    event["pull_request"]["head"]["sha"] = mode["sha"]
    assert post(event, "pull_request").json()["review"]["head"] == mode["sha"]


def test_review_command_and_concurrent_push(hook, event):
    post, _, mode = hook
    event.update(action="created", comment={"user": {"id": 33}, "body": "/agent review"})
    assert post(event, "issue_comment").status_code == 403
    event["issue"]["pull_request"] = {}
    mode["moving"] = True
    assert post(event, "issue_comment").json()["status"] == "CANCELLED"
    result = post(event, "issue_comment").json()
    assert result["review"]["head"] == "c" * 40
    assert result["review"]["review_only"]


def test_commands(hook, event):
    post, calls, mode = hook
    event.update(action="created", comment={"user": {"id": 33}, "body": "/agent fix"})
    assert post(event, "issue_comment").status_code == 403
    assert not calls
    event["comment"]["body"] = "/agent analyze"
    mode["permission"] = "read"
    assert post(event, "issue_comment").status_code == 403
    mode["permission"] = "admin"
    assert post(event, "issue_comment").json()["status"] == "ANALYZED"


def test_repository_and_input_guards(hook, event):
    post, calls, _ = hook
    assert post(event, delivery="bad").status_code == 400
    assert post({"action": "opened"}).status_code == 400
    assert post({"pad": "x" * 1048576}).status_code == 413
    event["repository"]["id"] = 99
    assert post(event).status_code == 403
    assert not calls


@pytest.mark.parametrize("body", ["   ", "a" * 16001])
def test_invalid_issue(hook, event, body):
    post, _, mode = hook
    mode["body"] = body
    assert post(event).status_code == 422


def test_filter(hook, event):
    post, calls, _ = hook
    event["sender"]["type"] = "Bot"
    assert post(event).json()["status"] == "IGNORED"
    event["installation"]["id"] = 77
    assert post(event).status_code == 403
    assert not calls


def test_retry(hook, event):
    post, calls, mode = hook
    event.update(action="labeled", label={"name": "other"})
    assert post(event).json()["status"] == "IGNORED" and not calls
    event["label"]["name"] = "ai-analyze"
    mode["scope"] = True
    assert post(event).status_code == 403
    mode["scope"] = False
    mode["rate"] = True
    response = post(event)
    assert response.status_code == 503 and response.headers["retry-after"] == "42"
    mode["rate"] = False
    mode["offline"] = True
    assert post(event).status_code == 503
    mode["offline"] = False
    assert post(event).json()["status"] == "ANALYZED"


@pytest.mark.parametrize("hook", [True], indirect=True)
@pytest.mark.parametrize("scenario", ["ok", "timeout", "sensitive", "denied"])
def test_local_inference(hook, event, scenario, tmp_path, monkeypatch):
    from automaintainer.analysis import FakeProvider
    from automaintainer.webhook_analysis import Ollama, recent

    post, _, mode = hook
    db = tmp_path / "events.sqlite"
    hits = []

    def analyze(self, issue):
        hits.append(self.settings.model)
        assert recent(db)[0][1] == "RUNNING"
        if scenario == "timeout":
            raise TimeoutError
        self.usage = {"tokens": 123}
        return FakeProvider().analyze(issue)

    monkeypatch.setattr(Ollama, "analyze", analyze)
    if scenario == "sensitive":
        mode["body"] = "Change production password for release"
    if scenario == "denied":
        mode["permission"] = "read"
        assert post(event).status_code == 403
        assert not hits and not recent(db)
        return
    assert post(event, valid=False).status_code == 401
    result = post(event).json()
    assert result["status"] == "QUEUED" and not result["publication_allowed"]
    assert post(event).json()["status"] == "DUPLICATE"
    assert hits == ([] if scenario == "sensitive" else ["qwen2.5:7b"])
    if scenario == "ok":
        assert recent(db) == [(7, "COMPLETED", "bug", "investigate", 123)]
    else:
        assert recent(db) == [
            (
                7,
                "SCREENED" if scenario == "sensitive" else "RETRY",
                "-",
                "requires_human_review",
                0,
            )
        ]


@pytest.mark.parametrize("hook", [True], indirect=True)
def test_ollama_pr_once_per_revision(hook, event, monkeypatch, tmp_path):
    from automaintainer.analysis import FakeProvider
    from automaintainer.webhook_analysis import Ollama, recent

    post, _, mode = hook

    def analyze(self, issue):
        self.usage = {"tokens": 30}
        return FakeProvider().analyze(issue)

    monkeypatch.setattr(Ollama, "analyze", analyze)
    event.update(action="created", comment={"user": {"id": 33}, "body": "/agent review"})
    event["issue"]["pull_request"] = {}
    first = post(event, "issue_comment").json()
    assert first["status"] == "QUEUED" and first["review"]["review_only"]
    event["comment"]["id"] = 77
    assert post(event, "issue_comment").json()["status"] == "DUPLICATE"
    assert len(recent(tmp_path / "events.sqlite")) == 1
    mode["sha"] = "c" * 40
    event["comment"]["id"] = 78
    assert post(event, "issue_comment").json()["status"] == "QUEUED"
    assert len(recent(tmp_path / "events.sqlite")) == 2


@pytest.mark.parametrize("hook", [True], indirect=True)
@pytest.mark.parametrize("scenario", ["resume", "changed", "revoked", "retry", "revision"])
def test_restart(hook, event, scenario, monkeypatch, tmp_path):
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing

    from automaintainer import webhook
    from automaintainer.analysis import FakeProvider
    from automaintainer.webhook_analysis import Ollama, dashboard_rows, drain

    post, _, mode = hook
    path = tmp_path / "events.sqlite"
    saved = []
    monkeypatch.setattr(webhook, "drain", lambda api, *args: saved.append(api))
    if scenario == "revision":
        event.update(action="created", comment={"user": {"id": 33}, "body": "/agent review"})
        event["issue"]["pull_request"] = {}
        result = post(event, "issue_comment")
    else:
        result = post(event)
    assert result.json()["status"] == "QUEUED"
    assert b"subtract should" not in path.read_bytes()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE webhook_analysis SET state='RUNNING'")
        db.execute("UPDATE webhook_jobs SET attempts=1")
    if scenario == "changed":
        mode["body"] = "updated content"
    if scenario == "revoked":
        mode["permission"] = "read"
    if scenario == "revision":
        mode["sha"] = "d" * 40
    calls = []

    def analyze(self, issue):
        calls.append(1)
        if scenario == "retry":
            raise TimeoutError
        self.usage = {"tokens": 15}
        return FakeProvider().analyze(issue)

    monkeypatch.setattr(Ollama, "analyze", analyze)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(drain, [saved[0]] * 2))
    drain(saved[0])
    row = dashboard_rows(path)[0]
    if scenario == "resume":
        assert row["attempts"] == 2 and len(calls) == 1
        assert row["state"] == "COMPLETED" and row["conclusion"] == "Concrete change described"
    elif scenario == "retry":
        assert len(calls) == 2 and row["state"] == "FAILED" and row["attempts"] == 3
    else:
        assert not calls and row["state"] == "STALE"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT actor,login,fingerprint FROM webhook_jobs").fetchone() == (
            None,
            None,
            None,
        )
