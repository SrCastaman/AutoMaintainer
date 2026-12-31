"""Read-only GitHub App adapter. API hosts and requested permissions are fixed."""

import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import jwt
from pydantic import Field, SecretStr

from .domain import Issue, Model
from .pull_review import FileChange, Findings, Snapshot, inspect_pr


class Settings(Model):
    app_id: int = Field(gt=0)
    installation_id: int = Field(gt=0)
    repository_id: int = Field(gt=0)
    repository: str = Field(pattern=r"^[a-zA-Z0-9_-]+/[a-zA-Z0-9_][a-zA-Z0-9_.-]*$")
    webhook_secret: SecretStr = Field(min_length=16)
    private_key: Path
    database: Path
    label: str = Field(default="ai-analyze", min_length=1, max_length=50)
    auto_analyze: bool = False
    webhook_ollama: bool = False
    ci_checkout: Path | None = None


class Unavailable(Exception):
    def __init__(self, retry: int = 30):
        self.retry = retry


class Denied(Exception):
    pass


class InvalidIssue(Exception):
    pass


class GitHub:
    def __init__(self, config: Settings, transport: httpx.BaseTransport | None = None):
        self.config = config
        self.transport = transport

    def request(self, path: str, token: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        data = self._json(path, token, body)
        if not isinstance(data, dict):
            raise Unavailable
        return data

    def _json(self, path: str, token: str, body: dict[str, Any] | None = None) -> Any:
        with httpx.Client(
            base_url="https://api.github.com",
            transport=self.transport,
            trust_env=False,
            timeout=8,
            follow_redirects=False,
        ) as client:
            response = client.request(
                "POST" if body else "GET",
                path,
                json=body,
                headers={
                    "Authorization": "Bearer " + token,
                    "Accept": "application/vnd.github+json",
                },
            )
        if response.status_code == 429 or (
            response.status_code == 403
            and (
                response.headers.get("x-ratelimit-remaining") == "0"
                or "retry-after" in response.headers
            )
        ):
            wait = response.headers.get("retry-after")
            reset = response.headers.get("x-ratelimit-reset")
            seconds = int(wait) if wait else int(reset) - int(time.time()) if reset else 60
            raise Unavailable(max(1, min(86400, seconds)))
        if response.status_code in {401, 403, 404}:
            raise Denied
        if not response.is_success:
            raise Unavailable
        return response.json()

    def permissions(self) -> dict[str, str]:
        return {"issues": "read", "pull_requests": "read", "metadata": "read"}

    def authenticate(self) -> str:
        config = self.config
        now = int(time.time())
        signed = jwt.encode(
            {"iat": now - 60, "exp": now + 540, "iss": str(config.app_id)},
            config.private_key.read_bytes(),
            algorithm="RS256",
        )
        permissions = self.permissions()
        grant = self.request(
            f"/app/installations/{config.installation_id}/access_tokens",
            signed,
            {"repository_ids": [config.repository_id], "permissions": permissions},
        )
        scopes = grant.get("permissions")
        token = grant.get("token")
        if (
            not isinstance(scopes, dict)
            or not isinstance(token, str)
            or not token
            or any(scopes.get(k) != v for k, v in permissions.items())
            or any(v != "read" for v in scopes.values())
        ):
            raise Denied
        return token

    def retrieve(
        self, actor: str, actor_id: int, number: int, pull: bool
    ) -> tuple[Issue, Findings | None]:
        token = self.authenticate()
        base = f"/repos/{self.config.repository}"
        repo = self.request(base, token)
        if repo.get("id") != self.config.repository_id:
            raise Denied
        auth = self.request(f"{base}/collaborators/{quote(actor, safe='')}/permission", token)
        user = auth.get("user")
        if (
            auth.get("permission") not in {"write", "admin"}
            or not isinstance(user, dict)
            or user.get("id") != actor_id
        ):
            raise Denied
        kind = "pulls" if pull else "issues"
        data = self.request(f"{base}/{kind}/{number}", token)
        if data.get("number") != number or (not pull and "pull_request" in data):
            raise Denied
        try:
            issue = Issue(title=data["title"], body=data.get("body") or "No description provided.")
        except ValueError as exc:
            raise InvalidIssue from exc
        if not pull:
            return issue, None
        head = data["head"]
        rows = self._json(f"{base}/pulls/{number}/files?per_page=100", token)
        if not isinstance(rows, list) or len(rows) != data["changed_files"] or len(rows) > 100:
            raise InvalidIssue
        snapshot = Snapshot(
            number=number,
            head=head["sha"],
            branch=head["ref"],
            external=(head.get("repo") or {}).get("id") != self.config.repository_id
            or head["ref"] == repo["default_branch"],
            files=[
                FileChange(
                    filename=f["filename"],
                    patch=f.get("patch"),
                    additions=f["additions"],
                    deletions=f["deletions"],
                )
                for f in rows
            ],
        )
        review = inspect_pr(snapshot)
        review.base = data["base"]["sha"]
        if not isinstance(review.base, str) or not review.base:
            raise InvalidIssue
        latest = self.request(f"{base}/pulls/{number}", token)
        if (
            latest["head"]["sha"] != snapshot.head
            or latest["base"]["sha"] != data["base"]["sha"]
            or latest["state"] != "open"
        ):
            raise Superseded
        return issue, review


class Superseded(Exception):
    pass
