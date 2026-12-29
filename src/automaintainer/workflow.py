import sqlite3
from pathlib import Path
from time import monotonic
from typing import TypedDict

from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .analysis import FakeProvider, analyst, sensitive
from .domain import ExecutionState, Issue, Provider
from .research import architect, research, targets


class Store:
    def close(self) -> None:
        self.db.close()

    def __init__(self, path: Path):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, payload TEXT, cancelled INTEGER DEFAULT 0)"
        )

    def save(self, state: ExecutionState) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO runs(id,payload) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                (state.id, state.model_dump_json()),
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
    initial.provider = type(provider or FakeProvider()).__name__
    store.save(initial)
    deadline = monotonic() + seconds
    graph = StateGraph(Shared)

    def transition(run: ExecutionState, status: str) -> Shared:
        run.status = status
        run.history.append(status)
        store.save(run)
        return {"run": run}

    def step(data: Shared, /) -> Shared:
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
                    run.usage = {} if sensitive(issue) else getattr(provider, "usage", {})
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
        if store.cancelled(run.id):
            result = "CANCELLED"
        elif monotonic() >= deadline:
            result = "TIMEOUT"
        return transition(run, result)

    stages = [
        "RECEIVED",
        "ANALYZING_ISSUE",
        "RETRYING",
        "RESEARCHING_CODEBASE",
        "EVALUATING_FEASIBILITY",
        "PLANNING",
        "POLICY_CHECK",
    ]

    def route(data: Shared) -> str:
        status = data["run"].status
        return status if status in stages else END

    for stage in stages:
        graph.add_node(stage, RunnableLambda(step))
        graph.add_conditional_edges(stage, route)
    graph.add_edge(START, "RECEIVED")
    with tracing_context(enabled=False):
        final = graph.compile().invoke({"run": initial})
    return ExecutionState.model_validate(final["run"])
