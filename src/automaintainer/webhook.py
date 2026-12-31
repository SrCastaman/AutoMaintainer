"""Signed GitHub events to deterministic, local analysis only."""

import hashlib
import hmac
import json
import os
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import jwt
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .analysis import FakeProvider, analyst
from .github import Denied, GitHub, InvalidIssue, Settings, Superseded, Unavailable
from .registry import AppSettings, Registry, ScopedGitHub
from .webhook_analysis import drain, reserve, start_worker


class Identity(BaseModel):
    id: int = Field(strict=True, gt=0)


class Sender(Identity):
    login: str = Field(pattern=r"^[a-zA-Z0-9_-]+(\[bot\])?$")
    type: str


class Repo(Identity):
    full_name: str


class Event(BaseModel):
    action: str
    installation: Identity
    repository: Repo
    sender: Sender


def target(event: str, data: dict[str, Any], config: Settings) -> tuple[int, bool] | None:
    action = data["action"]
    if event == "issue_comment" and action == "created":
        comment = data["comment"]
        if comment["user"]["id"] != data["sender"]["id"]:
            raise Denied
        command = comment["body"].strip()
        if not command.startswith("/agent"):
            return None
        if command != "/agent analyze" and not (
            command == "/agent review" and "pull_request" in data["issue"]
        ):
            raise Denied
        item = data["issue"]
        pull = "pull_request" in item
    elif event == "issues" and action in {"opened", "edited", "labeled"}:
        if action == "labeled":
            if data["label"]["name"] != config.label:
                return None
        elif not config.auto_analyze:
            return None
        item = data["issue"]
        pull = False
    elif event == "pull_request" and action in {"opened", "synchronize", "reopened", "edited"}:
        item = data["pull_request"]
        pull = True
    else:
        return None
    number = item["number"]
    if type(number) is not int or number < 1:
        raise ValueError
    return number, pull


def process(
    api: GitHub | Registry, event: str, delivery: str, raw: bytes, tasks: BackgroundTasks
) -> dict[str, Any]:
    try:
        data = json.loads(raw)
        envelope = Event.model_validate(data)
        if isinstance(api, Registry):
            api = api.select(
                envelope.repository.id,
                envelope.installation.id,
                envelope.repository.full_name,
                envelope.sender.id,
            )
        config = api.config
        if (
            envelope.repository.id != config.repository_id
            or envelope.repository.full_name.lower() != config.repository.lower()
            or envelope.installation.id != config.installation_id
        ):
            raise Denied
        sender = envelope.sender
        if sender.type != "User" or sender.login.lower().endswith("[bot]"):
            return {"status": "IGNORED"}
        if event == "workflow_job":
            from .ci_webhook import enqueue

            response = enqueue(config, data, sender.id, sender.login, delivery, raw)
            if response["status"] == "QUEUED":
                tasks.add_task(drain, api)
            return response
        selected = target(event, data, config)
        if (
            selected
            and event == "pull_request"
            and not isinstance(data["pull_request"]["head"]["sha"], str)
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, IndexError):
        raise HTTPException(400, "Invalid event") from None
    if not selected:
        return {"status": "IGNORED"}
    number, pull = selected
    if isinstance(api, ScopedGitHub):
        api.authorize(pull)
    digest = hashlib.sha256(raw).hexdigest()
    with closing(sqlite3.connect(config.database)) as db:
        if isinstance(api, ScopedGitHub):
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS owner (singleton INTEGER PRIMARY KEY, app INTEGER, installation INTEGER, repo INTEGER)"
                )
                identity = (config.app_id, config.installation_id, config.repository_id)
                row = db.execute(
                    "SELECT app,installation,repo FROM owner WHERE singleton=1"
                ).fetchone()
                if row is None:
                    if db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name!='owner'"
                    ).fetchone():
                        raise Denied
                    db.execute("INSERT INTO owner VALUES(1,?,?,?)", identity)
                elif row != identity:
                    raise Denied
        db.execute(
            "CREATE TABLE IF NOT EXISTS deliveries (id TEXT PRIMARY KEY, digest TEXT UNIQUE, decision TEXT)"
        )
        if db.execute(
            "SELECT 1 FROM deliveries WHERE id=? OR digest=?", (delivery, digest)
        ).fetchone():
            return {"status": "DUPLICATE"}
        issue, review = api.retrieve(sender.login, sender.id, number, pull)
        if (
            review
            and event == "pull_request"
            and data["pull_request"]["head"]["sha"] != review.head
        ):
            raise Superseded
        with db:
            if isinstance(api, ScopedGitHub):
                api.check()
            if not db.execute(
                "INSERT OR IGNORE INTO deliveries(id,digest) VALUES(?,?)", (delivery, digest)
            ).rowcount:
                return {"status": "DUPLICATE"}
            if review:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS pr_comparisons(number INTEGER, base TEXT NOT NULL, head TEXT, report TEXT, PRIMARY KEY(number,base,head))"
                )
                if not db.execute(
                    "INSERT OR IGNORE INTO pr_comparisons VALUES(?,?,?,?)",
                    (number, review.base, review.head, review.model_dump_json()),
                ).rowcount:
                    db.execute("UPDATE deliveries SET decision='DUPLICATE' WHERE id=?", (delivery,))
                    if isinstance(api, ScopedGitHub):
                        api.check()
                    return {"status": "DUPLICATE"}
            if config.webhook_ollama:
                reserve(
                    db,
                    delivery,
                    number,
                    api,
                    sender.login,
                    sender.id,
                    issue,
                    review.base if review else None,
                    review.head if review else None,
                )
                tasks.add_task(drain, api, delivery, issue)
                return {
                    "status": "QUEUED",
                    "number": number,
                    "kind": "pull_request" if pull else "issue",
                    "dry_run": True,
                    "publication_allowed": False,
                    "review": review.model_dump() if review else None,
                }
            result = analyst(issue, FakeProvider())
            db.execute("UPDATE deliveries SET decision=? WHERE id=?", (result.decision, delivery))
            if isinstance(api, ScopedGitHub):
                api.check()
        return {
            "status": "ANALYZED",
            "number": number,
            "kind": "pull_request" if pull else "issue",
            "classification": result.classification,
            "decision": result.decision,
            "dry_run": True,
            "publication_allowed": False,
            "review": review.model_dump() if review else None,
        }


def create_app(
    config: Settings | AppSettings, transport: httpx.BaseTransport | None = None
) -> FastAPI:
    api = GitHub(config, transport) if isinstance(config, Settings) else Registry(config, transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        stop = start_worker(api) if isinstance(api, GitHub) and api.config.webhook_ollama else None
        try:
            yield
        finally:
            if stop:
                stop.set()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.post("/webhooks/github")
    async def github(request: Request, tasks: BackgroundTasks) -> dict[str, Any]:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 1048576:
                raise HTTPException(413, "Payload too large")
            body.extend(chunk)
        signature = (
            "sha256="
            + hmac.digest(config.webhook_secret.get_secret_value().encode(), body, "sha256").hex()
        )
        if not hmac.compare_digest(
            signature.encode(), request.headers.get("x-hub-signature-256", "").encode()
        ):
            raise HTTPException(401, "Invalid signature")
        event = request.headers.get("x-github-event", "")
        if event == "workflow_job" and not (
            isinstance(config, Settings) and config.webhook_ollama and config.ci_checkout
        ):
            return {"status": "IGNORED"}
        if event not in {"issues", "issue_comment", "pull_request", "workflow_job"}:
            return {"status": "IGNORED"}
        try:
            delivery = str(UUID(request.headers.get("x-github-delivery", "")))
        except ValueError:
            raise HTTPException(400, "Invalid delivery ID") from None
        try:
            return await run_in_threadpool(process, api, event, delivery, bytes(body), tasks)
        except Denied:
            raise HTTPException(403, "Unauthorized") from None
        except Superseded:
            return {"status": "CANCELLED"}
        except InvalidIssue:
            raise HTTPException(422, "Unsupported issue title or body") from None
        except Unavailable as exc:
            raise HTTPException(
                503, "GitHub unavailable", headers={"Retry-After": str(exc.retry)}
            ) from None
        except (
            httpx.HTTPError,
            OSError,
            sqlite3.Error,
            jwt.PyJWTError,
            ValueError,
            KeyError,
            TypeError,
        ):
            raise HTTPException(503, "Integration unavailable") from None

    return app


def factory() -> FastAPI:
    try:
        from pydantic import TypeAdapter

        adapter: TypeAdapter[Settings | AppSettings] = TypeAdapter(Settings | AppSettings)
        settings = adapter.validate_json(Path(os.environ["AM_GITHUB_CONFIG"]).read_bytes())
        return create_app(settings)
    except (OSError, ValueError, KeyError):
        raise RuntimeError("Missing or invalid AM_GITHUB_CONFIG") from None
