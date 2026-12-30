"""Local-only monitor. Never open target files or execute target code."""

import base64
import json
import math
import secrets
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles

from .observability import summary
from .webhook_analysis import dashboard_rows
from .workflow import STAGES, Store


def create_app(
    db: Path,
    assets: Path,
    report: Path | None,
    port: int,
    password: str,
    webhook_db: Path | None = None,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    host = f"127.0.0.1:{port}"
    if not password.isascii() or not password.isalnum() or len(password) < 32:
        raise ValueError("Invalid dashboard password")
    expected = b"Basic " + base64.b64encode(("am:" + password).encode("ascii"))
    scores = {}
    if report:
        with report.open("rb") as stream:
            raw = stream.read(1048577)
        if len(raw) > 1048576:
            raise ValueError
        data = json.loads(raw)
        for name, row in data["summary"].items():
            scores[name] = {
                k: float(row[k])
                for k in ("runs", "successes", "tokens", "median_ms", "estimated_cost")
            }

            if not all(math.isfinite(value) for value in scores[name].values()):
                raise ValueError("Nonfinite benchmark score")

    @app.middleware("http")
    async def local(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if (
            request.headers.get("host") != host
            or request.headers.get("origin", f"http://{host}") != f"http://{host}"
            or (
                request.headers.get("sec-fetch-site", "none") not in {"none", "same-origin"}
                and not (
                    request.method == "GET"
                    and request.url.path == "/"
                    and request.headers.get("sec-fetch-dest") == "document"
                )
            )
        ):
            return Response(status_code=403)
        supplied = request.headers.get("authorization", "").encode("latin1")
        if not secrets.compare_digest(supplied, expected):
            return Response(
                status_code=401,
                headers={
                    "WWW-Authenticate": 'Basic realm="AutoMaintainer"',
                    "Cache-Control": "no-store",
                },
            )
        if request.method == "POST" and request.headers.get("x-am-action") != "cancel":
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/api/runs")
    def runs() -> dict[str, Any]:
        with closing(Store(db)) as store:
            items = []
            for state in store.recent(None, 100):
                row = summary(state)
                row.pop("solution", None)
                items.append(
                    dict(
                        row,
                        active=state.status in STAGES,
                        requested=store.cancelled(state.id),
                        diff=state.dashboard_diff,
                        files_changed=state.trace.files_changed,
                        proposal=("sandbox" if state.sandbox_proposal else "local")
                        if state.proposal_digest
                        else None,
                    )
                )
            try:
                hooks = dashboard_rows(webhook_db)
            except sqlite3.Error:
                hooks = None
            return {"runs": items, "scores": scores, "webhooks": hooks}

    @app.post("/api/cancel/{key}", status_code=202)
    def cancel(key: str) -> dict[str, bool]:
        with closing(Store(db)) as store, store.db:
            store.db.execute("BEGIN IMMEDIATE")
            try:
                state = store.get(key)
            except KeyError:
                raise HTTPException(404) from None
            if state.status not in STAGES or store.cancelled(key):
                raise HTTPException(409)
            store.cancel(key)
        return {"requested": True}

    app.mount("/", StaticFiles(directory=assets, html=True))
    return app
