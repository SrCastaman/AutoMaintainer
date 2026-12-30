"""Controlled experiment. Model output selects data, never executable code."""

import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any, Literal

import httpx

from .analysis import FakeProvider, analyst, sensitive
from .domain import Issue, Model
from .retrieval import Index

MODES = ("single", "lexical", "semantic", "hybrid")


class Proposal(Model):
    decision: Literal["edit", "needs_clarification", "reject", "requires_human_review"]
    path: str
    expression: Literal[
        "x + y",
        "x - y",
        "x * y",
        "x * x",
        "x > 0",
        "x >= 0",
        "min(x, y)",
        "max(x, y)",
        "abs(x - y)",
        "0",
        "unchanged",
    ]
    docstring: str
    confidence: bool


def propose(
    client: httpx.Client,
    model: str,
    issue: Issue,
    context: dict[str, str],
    seed: int,
    row: dict[str, Any],
) -> Proposal:
    system = (
        "Resolve the maintenance request. Choose edit only for clear feasible changes. "
        "Select a supplied file and replacement return expression. Use unchanged for docs. "
        "Only add a short docstring when requested. Use empty strings for unused text. "
        "Set confidence true if your proposal meets the request."
    )
    response = client.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": model,
            "stream": False,
            "format": Proposal.model_json_schema(),
            "options": {"temperature": 0.1, "seed": seed, "num_ctx": 4096, "num_predict": 160},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps({"request": issue.body, "files": context})},
            ],
        },
    )
    response.raise_for_status()
    data = response.json()
    row.update(input_tokens=data["prompt_eval_count"], output_tokens=data["eval_count"])
    return Proposal.model_validate_json(data["message"]["content"])


def trial(
    index: Index,
    files: dict[str, str],
    task: dict[str, Any],
    mode: str,
    seed: int,
    client: httpx.Client,
    model: str,
) -> dict[str, Any]:
    from .grading import grade

    start = perf_counter()
    row: dict[str, Any] = {
        "task": task["id"],
        "category": task["category"],
        "mode": mode,
        "seed": seed,
        "model": model,
        "attempts": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "success": False,
        "error": None,
    }
    try:
        issue = Issue(title="-", body=task["issue"])
        paths = list(files)
        route = "investigate"
        if mode != "single" or sensitive(issue):
            route = analyst(issue, FakeProvider()).decision
        if route != "investigate":
            proposal = Proposal.model_validate(
                {
                    "decision": route,
                    "path": "",
                    "expression": "unchanged",
                    "docstring": "",
                    "confidence": True,
                }
            )
        else:
            if mode != "single":
                paths = list(dict.fromkeys(hit.path for hit in index.search(issue.body, mode)))[:3]
                row["rank"] = paths.index(task["path"]) + 1 if task.get("path") in paths else 0
            row["attempts"] = 1
            proposal = propose(
                client, model, issue, {path: files[path] for path in paths}, seed, row
            )
        row.update(proposal.model_dump())
        row.update(grade(task, proposal, files, paths))
    except (ValueError, httpx.HTTPError, RuntimeError, KeyError, TypeError) as error:
        row["error"] = type(error).__name__
    row["elapsed_ms"] = round((perf_counter() - start) * 1000, 2)
    return row


def run_trials(dataset: Path, output: Path, model: str, repeats: int) -> None:
    data = json.loads(dataset.read_bytes())
    output.mkdir(parents=True, exist_ok=False)
    with (
        TemporaryDirectory() as temp,
        httpx.Client(timeout=90, trust_env=False) as client,
        (output / "trials.jsonl").open("x", encoding="utf8") as log,
    ):
        root = Path(temp) / "source"
        root.mkdir()
        for name, source in data["files"].items():
            if not name.removesuffix(".py").isidentifier() or not name.endswith(".py"):
                raise ValueError("Invalid fixture")
            (root / name).write_bytes(source.encode())
        index = Index(root, Path(temp) / "vectors")
        try:
            index.sync()
            for seed in range(42, 42 + repeats):
                jobs = [(task, mode) for task in data["tasks"] for mode in MODES]
                random.Random(seed).shuffle(jobs)
                for task, mode in jobs:
                    row = trial(index, data["files"], task, mode, seed, client, model)
                    print(json.dumps(row), file=log, flush=True)
        finally:
            close = getattr(index.client, "close", None)
            if close is not None:
                close()
