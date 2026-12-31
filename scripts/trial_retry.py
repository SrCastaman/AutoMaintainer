"""Seed one wrong answer, then use real local Ollama and Docker on a synthetic pair."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
from audit_scope import CASES

from automaintainer.domain import Issue
from automaintainer.proposals import propose
from automaintainer.pytest_cases import extract
from automaintainer.workflow import Store


def trial() -> dict[str, Any]:
    source, table, body = CASES["threshold"]
    calls = 0

    def answer(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.url == httpx.URL("http://127.0.0.1:11434/api/chat")
        if calls == 1:
            return httpx.Response(
                200,
                json={
                    "done": True,
                    "prompt_eval_count": 1,
                    "eval_count": 1,
                    "message": {"content": json.dumps({"expression": "days == minimum"})},
                },
            )
        assert calls == 2 and b"failed_rows" in request.content
        with httpx.Client(trust_env=False, timeout=90) as client:
            return client.post(request.url, json=json.loads(request.content))

    with TemporaryDirectory() as directory:
        root = Path(directory) / "repo"
        root.mkdir()
        files = {"eligibility.py": source, "test_eligibility.py": table}
        for path, text in files.items():
            (root / path).write_bytes(text.encode())
        with closing(Store(root.parent / "trial.sqlite")) as store:
            result = propose(
                root,
                Issue(title="Eligibility", body=body),
                store,
                checks=extract(root, "test_eligibility.py"),
                expression=True,
                run_isolated=True,
                retry=True,
                transport=httpx.MockTransport(answer),
            )
        assert calls == 2 and result["attempts"] == 2
        assert all((root / path).read_bytes() == text.encode() for path, text in files.items())
        return {
            "first_response": "seeded incorrect expression",
            "second_response": "live local Ollama",
            **{k: v for k, v in result.items() if k not in ("id", "usage")},
        }


if __name__ == "__main__":
    print(json.dumps(trial(), indent=2))
