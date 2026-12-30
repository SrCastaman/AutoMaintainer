"""Local execution summaries and explicit, metadata-only Langfuse export."""

import hashlib
import json
import os
import re
from pathlib import Path
from time import time_ns
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from .domain import ExecutionState, Span


def repo_id(root: Path) -> str:
    return hashlib.sha256(os.path.normcase(str(root.resolve())).encode()).hexdigest()


def record(state: ExecutionState, agent: str, start: int, outcome: str) -> None:
    now = time_ns()
    trace = state.trace
    trace.elapsed_ms = max(0, now - trace.started_ns) / 1e6
    trace.spans.append(
        Span(agent=agent, start_ns=start, elapsed_ms=max(0, now - start) / 1e6, outcome=outcome)
    )
    trace.outcome = outcome


def masked(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: masked(v) for k, v in value.items()}
    if isinstance(value, list):
        return [masked(v) for v in value]
    if not isinstance(value, str):
        return value
    value = re.sub(
        r"(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)",
        "[REDACTED]",
        value,
    )
    value = re.sub(
        r"(?i)(?:\bbearer\s+|(?:\b|_)(?:password|api[_-]?key|secret|token)['\x22]?\s*[:=]\s*).+",
        "[REDACTED]",
        value,
    )
    return re.sub(r"(?:gh[pousr]_|github_pat_|sk-|AKIA)[\w-]{12,}", "[REDACTED]", value)


def snapshot(state: ExecutionState) -> str:
    data = state.model_dump(mode="json")
    if os.getenv("AM_REDACTION", "standard") != "standard":
        data.update(dashboard_diff=None, repository=None, plan=None, evidence=[], model_name=None)
        if data["analysis"]:
            data["analysis"].update(
                summary="[REDACTED]",
                requirements=[],
                acceptance_criteria=[],
                missing_information=[],
                reasoning_summary="[REDACTED]",
            )
    return json.dumps(masked(data))


def summary(state: ExecutionState) -> dict[str, Any]:
    return {
        "id": state.id,
        "provider": state.provider,
        "model": state.model_name,
        "decision": state.analysis.decision if state.analysis else None,
        "retries": max(0, state.attempts - 1),
        "usage": state.usage,
        **state.trace.model_dump(),
        "outcome": state.trace.outcome if state.trace.started_ns else state.status,
        "correction_retries": max(0, len(state.trace.tests) - 2),
    }


def export(state: ExecutionState, transport: httpx.BaseTransport | None = None) -> None:
    base = os.environ["LANGFUSE_BASE_URL"].rstrip("/")
    url = urlsplit(base)
    if (
        not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
        or not (
            url.scheme == "https"
            or (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"})
        )
    ):
        raise ValueError("Invalid Langfuse endpoint")
    if not state.trace.started_ns or not re.fullmatch("[0-9a-f]{32}", state.id):
        raise ValueError("Invalid trace")
    root_id = uuid4().hex[:16]

    def span(name: str, start: int, elapsed: float, outcome: str) -> dict[str, Any]:
        return {
            "traceId": state.id,
            "spanId": uuid4().hex[:16],
            "name": name,
            "kind": 1,
            "startTimeUnixNano": str(start),
            "endTimeUnixNano": str(start + int(elapsed * 1e6)),
            "attributes": [{"key": "automaintainer.outcome", "value": {"stringValue": outcome}}],
        }

    root = span(
        "automaintainer", state.trace.started_ns, state.trace.elapsed_ms, state.trace.outcome
    )
    root["spanId"] = root_id
    for key in ("input_tokens", "output_tokens", "estimated_cost"):
        if key in state.usage:
            root["attributes"].append(
                {"key": "automaintainer." + key, "value": {"doubleValue": state.usage[key]}}
            )
    spans = [root]
    for item in state.trace.spans:
        child = span(item.agent, item.start_ns, item.elapsed_ms, item.outcome)
        child["parentSpanId"] = root_id
        spans.append(child)
    payload = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        {"key": "service.name", "value": {"stringValue": "automaintainer"}}
                    ]
                },
                "scopeSpans": [{"scope": {"name": "automaintainer"}, "spans": spans}],
            }
        ]
    }
    with httpx.Client(timeout=10, trust_env=False, transport=transport) as client:
        response = client.post(
            base + "/api/public/otel/v1/traces",
            json=payload,
            auth=(os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"]),
        )
        response.raise_for_status()
        if int(response.json().get("partialSuccess", {}).get("rejectedSpans", 0)):
            raise ValueError("Rejected spans")
