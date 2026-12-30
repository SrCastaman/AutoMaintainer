import sqlite3
from pathlib import Path
from time import monotonic, time_ns
from typing import TypedDict

from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .analysis import FakeProvider, analyst, sensitive
from .domain import ExecutionState, Issue, Provider
from .observability import record, repo_id, snapshot
from .research import architect, research, targets

STAGES = [
    "RECEIVED",
    "ANALYZING_ISSUE",
    "RETRYING",
    "RESEARCHING_CODEBASE",
    "EVALUATING_FEASIBILITY",
    "PLANNING",
    "POLICY_CHECK",
]


class Store:
    def close(self) -> None:
        self.db.close()

    def __init__(self, path: Path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, payload TEXT, cancelled INTEGER DEFAULT 0)"
        )

        self.db.execute(
            "CREATE TABLE IF NOT EXISTS accepted(run TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE, repo TEXT NOT NULL, accepted_ns INTEGER NOT NULL)"
        )

    def accept(self, key: str, root: Path) -> None:
        state = self.get(key)
        if (
            state.trace.repo_id != repo_id(root)
            or state.trace.review != "APPROVED"
            or state.trace.outcome != "APPROVED"
            or not state.trace.solution
            or self.cancelled(key)
        ):
            raise ValueError("An approved review for this repository is required")
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO accepted VALUES(?,?,?)", (key, repo_id(root), time_ns())
            )

    def recent(self, root: Path | None, limit: int, accepted: bool = False) -> list[ExecutionState]:
        target = repo_id(root) if root else None
        rows = self.db.execute(
            """
            SELECT payload FROM runs LEFT JOIN accepted ON run=id
            WHERE (? IS NULL OR json_extract(payload,'$.trace.repo_id')=?)
            AND (?=0 OR repo=?)
            ORDER BY json_extract(payload,'$.trace.started_ns') DESC LIMIT ?
        """,
            (target, target, int(accepted), target, limit),
        )
        return [ExecutionState.model_validate_json(row[0]) for row in rows]

    def prune(self, days: int, apply: bool = False) -> int:
        if days < 1:
            raise ValueError("Retention must be positive")
        cutoff = time_ns() - days * 86400 * 10**9
        with self.db:
            if apply:
                return self.db.execute(
                    "DELETE FROM runs WHERE json_extract(payload,'$.trace.started_ns') BETWEEN 1 AND ?",
                    (cutoff,),
                ).rowcount
            return int(
                self.db.execute(
                    "SELECT COUNT(*) FROM runs WHERE json_extract(payload,'$.trace.started_ns') BETWEEN 1 AND ?",
                    (cutoff,),
                ).fetchone()[0]
            )

    def save(self, state: ExecutionState) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO runs(id,payload) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                (state.id, snapshot(state)),
            )

    def get(self, key: str) -> ExecutionState:
        row = self.db.execute("SELECT payload FROM runs WHERE id=?", (key,)).fetchone()
        if not row:
            raise KeyError(key)
        return ExecutionState.model_validate_json(row[0])

    def cancel(self, key: str) -> None:
        with self.db:
            if not self.db.execute("UPDATE runs SET cancelled=1 WHERE id=?", (key,)).rowcount:
                raise KeyError(key)

    def cancelled(self, key: str) -> bool:
        return bool(self.db.execute("SELECT cancelled FROM runs WHERE id=?", (key,)).fetchone()[0])


class Shared(TypedDict):
    run: ExecutionState


def execute(
    issue: Issue,
    store: Store,
    root: Path | None = None,
    provider: Provider | None = None,
    seconds: float = 1200,
    state: ExecutionState | None = None,
    hybrid: bool = False,
) -> ExecutionState:
    initial = state or ExecutionState()
    initial.trace.started_ns = time_ns()
    initial.trace.repo_id = repo_id(root) if root else None
    initial.trace.issue_number = issue.issue_number
    initial.trace.pull_request_number = issue.pull_request_number
    if not initial.model_name:
        initial.model_name = getattr(getattr(provider, "settings", None), "model", None)
    initial.provider = type(provider or FakeProvider()).__name__
    store.save(initial)
    deadline = monotonic() + seconds
    graph = StateGraph(Shared)
    started = time_ns()

    def transition(run: ExecutionState, status: str) -> Shared:
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            if store.cancelled(run.id):
                status = "CANCELLED"
            record(run, run.status, started, status)
            run.trace.failure = run.failure or (
                status if status in {"TIMEOUT", "BLOCKED", "CANCELLED"} else None
            )
            run.status = status
            run.history.append(status)
            store.save(run)
        return {"run": run}

    def step(data: Shared, /) -> Shared:
        nonlocal started
        started = time_ns()
        run = data["run"]
        if store.cancelled(run.id):
            return transition(run, "CANCELLED")
        if monotonic() >= deadline:
            return transition(run, "TIMEOUT")
        stage = run.status
        try:
            if stage in ("ANALYZING_ISSUE", "RETRYING"):
                run.attempts += 1
                try:
                    run.analysis = analyst(issue, provider or FakeProvider())
                finally:
                    if not sensitive(issue):
                        for key, value in getattr(provider, "usage", {}).items():
                            run.usage[key] = run.usage.get(key, 0) + value
                run.failure = None
                result = {
                    "reject": "REJECTED",
                    "needs_clarification": "NEEDS_CLARIFICATION",
                    "requires_human_review": "WAITING_FOR_APPROVAL",
                    "investigate": "RESEARCHING_CODEBASE" if root else "COMPLETED",
                }[run.analysis.decision]
            elif stage == "RESEARCHING_CODEBASE":
                assert root is not None
                if hybrid:
                    from .retrieval import hybrid_research

                    run.repository, run.evidence = hybrid_research(issue, root)
                else:
                    run.repository, run.evidence = research(issue, root)
                result = "EVALUATING_FEASIBILITY"
            elif stage == "EVALUATING_FEASIBILITY":
                result = "PLANNING" if targets(run.evidence) else "BLOCKED"
            elif stage == "PLANNING":
                run.plan = architect(issue, run.evidence)
                result = "POLICY_CHECK"
            elif stage == "POLICY_CHECK":
                result = "WAITING_FOR_APPROVAL" if sensitive(issue) else "COMPLETED"
            else:
                result = "ANALYZING_ISSUE"
        except (TimeoutError, ConnectionError) as error:
            run.failure = type(error).__name__
            result = (
                "RETRYING"
                if stage in ("RETRYING", "ANALYZING_ISSUE") and run.attempts < 3
                else "FAILED"
            )
        except (OSError, ValueError, RuntimeError) as error:
            run.failure = type(error).__name__
            result = "FAILED"
        if monotonic() >= deadline:
            result = "TIMEOUT"
        return transition(run, result)

    def route(data: Shared) -> str:
        status = data["run"].status
        return status if status in STAGES else END

    for stage in STAGES:
        graph.add_node(stage, RunnableLambda(step))
        graph.add_conditional_edges(stage, route)
    graph.add_edge(START, "RECEIVED")
    with tracing_context(enabled=False):
        final = graph.compile().invoke({"run": initial})
    return ExecutionState.model_validate(final["run"])
