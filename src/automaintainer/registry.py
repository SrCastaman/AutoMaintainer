"""Read-only, per-delivery routing for one GitHub App and multiple repositories."""

from pathlib import Path
from typing import Annotated, Any, Literal, Self

import httpx
from pydantic import Field, SecretStr, model_validator

from .domain import Model
from .github import Denied, GitHub, Settings
from .research import safe

Identifier = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]


class AppSettings(Model):
    app_id: Identifier
    webhook_secret: SecretStr = Field(min_length=16)
    private_key: Path
    registry: Path
    state_dir: Path

    @model_validator(mode="after")
    def paths(self) -> Self:
        for path in (self.registry, self.state_dir, self.private_key):
            if not path.is_absolute() or path.resolve() != path:
                raise ValueError("Use absolute, resolved paths")
        if not self.state_dir.is_dir() or any(
            p.is_relative_to(self.state_dir) for p in (self.private_key, self.registry)
        ):
            raise ValueError("Supply a dedicated existing state directory")
        return self


class Grant(Model):
    repository_id: Identifier
    installation_id: Identifier
    repository: str = Field(max_length=150, pattern=r"^[a-zA-Z0-9_-]+/[a-zA-Z0-9_][a-zA-Z0-9_.-]*$")
    actors: list[Identifier] = Field(min_length=1, max_length=100)
    access: Literal["issues", "pull_requests", "both"]
    auto_analyze: bool = Field(default=False, strict=True)


class Grants(Model):
    repositories: list[Grant] = Field(max_length=100)

    @model_validator(mode="after")
    def unique(self) -> Self:
        rows = self.repositories
        if len({g.repository_id for g in rows}) != len(rows) or len(
            {g.repository.lower() for g in rows}
        ) != len(rows):
            raise ValueError("Duplicate repository identity")
        return self


class Registry:
    def __init__(self, config: AppSettings, transport: httpx.BaseTransport | None = None):
        self.config = config
        self.transport = transport
        self.read()

    def read(self) -> Grants:
        path = self.config.registry
        if not safe(path) or path.stat().st_size > 262144:
            raise OSError("Invalid registry")
        try:
            return Grants.model_validate_json(path.read_bytes())
        except ValueError:
            raise OSError("Invalid registry") from None

    def lookup(self, repo: int) -> Grant:
        for grant in self.read().repositories:
            if grant.repository_id == repo:
                return grant
        raise Denied

    def database(self, grant: Grant) -> Path:
        config = self.config
        directory = config.state_dir
        if not safe(directory) or directory.resolve() != directory or not directory.is_dir():
            raise OSError("Invalid state directory")
        db = directory / f"{config.app_id}-{grant.installation_id}-{grant.repository_id}.sqlite"
        for suffix in ("", "-journal", "-wal", "-shm"):
            path = db.with_name(db.name + suffix)
            if not safe(path) or (
                path.exists() and (not path.is_file() or path.stat().st_nlink != 1)
            ):
                raise OSError("Unsafe state file")
        return db

    def select(self, repo: int, installation: int, name: str, actor: int) -> "ScopedGitHub":
        grant = self.lookup(repo)
        if (
            grant.installation_id != installation
            or grant.repository.lower() != name.lower()
            or actor not in grant.actors
        ):
            raise Denied
        return ScopedGitHub(self, grant)


class ScopedGitHub(GitHub):
    def __init__(self, registry: Registry, grant: Grant):
        self.registry = registry
        self.grant = grant
        config = registry.config
        super().__init__(
            Settings(
                app_id=config.app_id,
                installation_id=grant.installation_id,
                repository_id=grant.repository_id,
                repository=grant.repository,
                private_key=config.private_key,
                webhook_secret=config.webhook_secret,
                database=registry.database(grant),
                auto_analyze=grant.auto_analyze,
            ),
            registry.transport,
        )
        self.scope = ""

    def authorize(self, pull: bool) -> None:
        self.scope = "pull_requests" if pull else "issues"
        if self.grant.access not in (self.scope, "both"):
            raise Denied
        self.check()

    def check(self) -> None:
        if (
            not self.scope
            or self.registry.lookup(self.grant.repository_id) != self.grant
            or self.registry.database(self.grant) != self.config.database
        ):
            raise Denied

    def permissions(self) -> dict[str, str]:
        self.check()
        return {self.scope: "read", "metadata": "read"}

    def _json(self, path: str, token: str, body: dict[str, Any] | None = None) -> Any:
        self.check()
        data = super()._json(path, token, body)
        self.check()
        if body is not None:
            if not isinstance(data, dict) or data.get("permissions") != self.permissions():
                raise Denied
            if "repositories" in data:
                repos = data["repositories"]
                if (
                    not isinstance(repos, list)
                    or len(repos) != 1
                    or not isinstance(repos[0], dict)
                    or type(repos[0].get("id")) is not int
                    or repos[0].get("id") != self.grant.repository_id
                ):
                    raise Denied
        elif path == f"/repos/{self.config.repository}":
            if (
                not isinstance(data, dict)
                or type(data.get("id")) is not int
                or str(data.get("full_name", "")).lower() != self.config.repository.lower()
            ):
                raise Denied
        return data
