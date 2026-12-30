import hmac
import runpy
from pathlib import Path

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

Session = runpy.run_path("scripts/github_session.py")["Session"]


def test_registration(tmp_path: Path) -> None:
    pem = (
        rsa.generate_private_key(public_exponent=65537, key_size=2048)
        .private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        .decode()
    )
    secret = "test-secret-abcdefgh"
    permissions = {"issues": "read", "pull_requests": "read", "metadata": "read"}

    def mock(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "api.github.com"
        if req.url.path.endswith("/conversions"):
            return httpx.Response(
                201,
                json={
                    "owner": {"login": "SrCastaman"},
                    "id": 23,
                    "slug": "test",
                    "pem": pem,
                    "webhook_secret": secret,
                    "client_secret": "discard",
                },
            )
        if req.url.path.endswith("/installation"):
            return httpx.Response(
                200,
                json={
                    "app_id": 23,
                    "repository_selection": "selected",
                    "permissions": permissions,
                    "id": 24,
                },
            )
        if req.url.path.endswith("/access_tokens"):
            assert b"1518286573" in req.content
            return httpx.Response(201, json={"permissions": permissions, "token": "fake"})
        return httpx.Response(200, json={"id": 1518286573})

    s = Session(tmp_path, "https://test.invalid/webhooks/github", httpx.MockTransport(mock))
    local = TestClient(s.setup, base_url="http://127.0.0.1:8766")
    public = TestClient(s.public)
    assert public.get("/").status_code == 404
    assert public.post("/webhooks/github").status_code == 503
    assert local.get("/", headers={"host": "example.com"}).status_code == 400
    assert local.get("/callback?code=x&state=no").status_code == 403
    s.ready = True
    url = "/callback?code=x&state=" + s.state
    page = local.get(url)
    assert "installations/new" in page.text and secret not in page.text
    assert "discard" not in s.info.read_text()
    assert local.get(url).status_code == 403
    assert local.post("/verify?nonce=no").status_code == 403
    endpoint = "/verify?nonce=" + s.csrf
    permissions["issues"] = "write"
    local.post(endpoint)
    assert s.receiver is None
    permissions["issues"] = "read"
    assert "Instalación verificada" in local.post(endpoint).text
    assert public.post("/webhooks/github").status_code == 401
    headers = {
        "x-github-event": "ping",
        "x-hub-signature-256": "sha256=" + hmac.digest(secret.encode(), b"{}", "sha256").hex(),
    }
    assert public.post("/webhooks/github", content=b"{}", headers=headers).status_code == 200
    assert "Firma válida" in local.get("/").text


def test_tunnel_identity(tmp_path: Path) -> None:
    def mock(req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, headers={"X-AM-Session": marker})

    s = Session(tmp_path, "https://test.invalid/webhooks/github", httpx.MockTransport(mock))
    marker = "wrong"
    assert not s.probe()
    assert "settings/apps/new" not in s.page().body.decode()
    marker = TestClient(s.public).post("/webhooks/github").headers["x-am-session"]
    s.ready = s.probe()
    assert "settings/apps/new" in s.page().body.decode()

    def offline(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("DNS")

    s.transport = httpx.MockTransport(offline)
    assert not s.probe()


def test_ngrok_endpoint_selection() -> None:
    import json

    parse = runpy.run_path("scripts/github_session.py")["ngrok_url"]
    assert parse(b"invalid") is None
    assert parse(b'{"msg":"unrelated","url":"https://test.ngrok-free.app"}') is None
    for url in [
        "http://test.ngrok-free.app",
        "https://test.ngrok-free.app.example.org",
        "https://user@test.ngrok.app",
        "https://test.ngrok.dev/extra",
        "http://127.0.0.1:8766",
    ]:
        assert parse(json.dumps({"msg": "started tunnel", "url": url}).encode()) is None
    for domain in ["ngrok-free.app", "ngrok-free.dev", "ngrok.app", "ngrok.dev"]:
        url = "https://sandbox." + domain
        assert parse(json.dumps({"msg": "started tunnel", "url": url}).encode()) == url


def test_windowless_server(tmp_path: Path) -> None:
    from unittest.mock import patch

    server = runpy.run_path("scripts/github_session.py")["local_server"]
    session = Session(tmp_path, "https://test.invalid/webhooks/github")
    with patch("sys.stdout", None), patch("sys.stderr", None):
        for app in (session.setup, session.public):
            config = server(app, 0).config
            assert config.host == "127.0.0.1" and not config.access_log
