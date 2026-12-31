"""Exercise the actual ASGI receiver and SQLite stores against a simulated GitHub API."""

import asyncio
import hmac
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID, uuid4

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from automaintainer.registry import AppSettings
from automaintainer.webhook import create_app

A: dict[str, Any] = {
    "repository_id": 22,
    "installation_id": 11,
    "repository": "demo/alpha",
    "actors": [33],
    "access": "issues",
    "auto_analyze": True,
}
B = {**A, "repository_id": 23, "repository": "demo/beta", "access": "both"}


class Lab:
    def __init__(self, root: Path):
        state = root / "state"
        state.mkdir()
        pem = root / "test.pem"
        pem.write_bytes(
            rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        self.secret = uuid4().hex
        self.config = AppSettings.model_validate(
            {
                "app_id": 1,
                "private_key": pem,
                "webhook_secret": self.secret,
                "state_dir": state,
                "registry": root / "grants.json",
            }
        )
        self.calls: list[str] = []
        self.mode = ""
        self.write([A, B])
        self.app = create_app(self.config, httpx.MockTransport(self.handle))

    def write(self, rows: list[dict[str, Any]]) -> None:
        temp = self.config.registry.with_suffix(".tmp")
        temp.write_text(json.dumps({"repositories": rows}), encoding="utf8")
        temp.replace(self.config.registry)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(path)
        assert request.url.host == "api.github.com"
        if request.method == "POST":
            assert path in (
                "/app/installations/11/access_tokens",
                "/app/installations/12/access_tokens",
            )
            body = json.loads(request.content)
            (rid,) = body["repository_ids"]
            p = body["permissions"]
            assert p in (
                {"metadata": "read", "issues": "read"},
                {"metadata": "read", "pull_requests": "read"},
            )
            if self.mode == "extra":
                p["actions"] = "read"
            return httpx.Response(
                201,
                json={
                    "permissions": p,
                    "token": str(rid),
                    "repositories": [{"id": 99 if self.mode == "wrong" else rid}],
                },
            )
        assert request.method == "GET"
        repo = {"Bearer 22": A, "Bearer 23": B}[request.headers["authorization"]]
        base = "/repos/" + repo["repository"]
        assert path == base or path.startswith(base + "/")
        if path == base:
            if self.mode == "revoke":
                self.write([B])
            return httpx.Response(
                200,
                json={
                    "id": repo["repository_id"],
                    "full_name": "demo/other" if self.mode == "rename" else repo["repository"],
                    "default_branch": "main",
                },
            )
        if path.endswith("/collaborators/dev/permission"):
            return httpx.Response(
                200,
                json={
                    "permission": "read" if self.mode == "readonly" else "write",
                    "user": {"id": 33},
                },
            )
        if path.endswith("/files"):
            return httpx.Response(200, json=[])
        assert path in (base + "/issues/7", base + "/pulls/7")
        return httpx.Response(
            200,
            json={
                "number": 7,
                "title": "Bug",
                "body": "Incorrect result in calculate",
                "state": "open",
                "head": {"sha": "a" * 40, "ref": "fix", "repo": {"id": 99}},
                "base": {"sha": "b" * 40},
                "changed_files": 0,
            },
        )

    async def post(
        self,
        repo: dict[str, Any],
        delivery: int = 1,
        kind: str = "issues",
        valid: bool = True,
        actor: int = 33,
    ) -> tuple[int, str]:
        data = {
            "action": "opened",
            "installation": {"id": repo["installation_id"]},
            "repository": {"id": repo["repository_id"], "full_name": repo["repository"]},
            "sender": {"login": "dev", "type": "User", "id": actor},
            "issue": {"number": 7},
            "nonce": delivery,
        }
        if kind == "pull_request":
            data.update(pull_request={"number": 7, "head": {"sha": "a" * 40}})
        raw = json.dumps(data).encode()
        headers = {
            "X-GitHub-Event": kind,
            "X-GitHub-Delivery": str(UUID(int=delivery)),
            "X-Hub-Signature-256": "sha256="
            + hmac.digest(self.secret.encode(), raw, "sha256").hex()
            if valid
            else "invalid",
        }
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://test"
        ) as client:
            response = await client.post("/webhooks/github", content=raw, headers=headers)
        result = response.json()
        if result.get("status") == "ANALYZED":
            assert result["dry_run"] and result["publication_allowed"] is False
        return response.status_code, result.get("status", result.get("detail", ""))

    def count(self, rid: int) -> int:
        db = self.config.state_dir / f"1-11-{rid}.sqlite"
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0])


async def trial(root: Path) -> dict[str, Any]:
    lab = Lab(root)
    rows = []
    for label, repo, delivery, event, expected in [
        ("alpha", A, 1, "issues", "ANALYZED"),
        ("beta", B, 1, "issues", "ANALYZED"),
        ("repeat", A, 1, "issues", "DUPLICATE"),
        ("pr_denied", A, 2, "pull_request", "Unauthorized"),
        ("pr_allowed", B, 2, "pull_request", "ANALYZED"),
        ("revoke_in_flight", A, 3, "issues", "Unauthorized"),
        ("revoked", A, 4, "issues", "Unauthorized"),
        ("beta_active", B, 4, "issues", "ANALYZED"),
    ]:
        lab.mode = "revoke" if label == "revoke_in_flight" else ""
        start = len(lab.calls)
        status, result = await lab.post(repo, delivery, event)
        assert result == expected, (label, status, result)
        rows.append(
            {
                "case": label,
                "repository": repo["repository"],
                "event": event,
                "http": status,
                "result": result,
                "api_calls": len(lab.calls) - start,
            }
        )
    assert (lab.count(22), lab.count(23)) == (1, 3)
    return {
        "github": "simulated",
        "receiver": "ASGI",
        "signed": True,
        "rows": rows,
        "deliveries": {"alpha": 1, "beta": 3},
        "published": False,
    }


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        print(json.dumps(asyncio.run(trial(Path(folder).resolve())), indent=2))
