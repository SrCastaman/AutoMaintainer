from pathlib import Path
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Issue(Model):
    issue_number: int | None = Field(default=None, gt=0, strict=True)
    pull_request_number: int | None = Field(default=None, gt=0, strict=True)
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=256)
    body: str = Field(
        min_length=1,
        max_length=16000,
        validation_alias=AliasChoices("body", "description"),
    )
    comments: list[str] = Field(default_factory=list, max_length=20)
    reproduction: str = ""

    @property
    def text(self) -> str:
        return " ".join([self.title, self.body, *self.comments, self.reproduction])


class Repository(Model):
    root: Path
    revision: str | None = None


Level = Literal["low", "medium", "high"]


class AnalysisResult(Model):
    classification: Literal["bug", "feature", "unknown"]
    summary: str
    requirements: list[str]
    acceptance_criteria: list[str]
    missing_information: list[str]
    complexity: Level
    risk: Level
    decision: Literal["investigate", "needs_clarification", "reject", "requires_human_review"]
    confidence: float = Field(ge=0, le=1)
    reasoning_summary: str


class Provider(Protocol):
    def analyze(self, issue: Issue) -> AnalysisResult: ...


class Evidence(Model):
    line_range: tuple[int, int] | None = None
    relevance: float | None = None
    path: str
    symbols: list[str]
    matches: list[str]
    score: int


class Plan(Model):
    files: list[str]
    steps: list[str]
    tests: list[str]
    risk: str
    rollback: str
    approvals: list[str]


class Span(Model):
    agent: str
    start_ns: int
    elapsed_ms: float
    outcome: str


class Trace(Model):
    started_ns: int = 0
    elapsed_ms: float = 0
    repo_id: str | None = None
    issue_number: int | None = None
    pull_request_number: int | None = None
    spans: list[Span] = []
    outcome: str = "RECEIVED"
    failure: str | None = None
    files_changed: int = 0
    lines_changed: int = 0
    tests: list[str] = []
    review: str | None = None
    solution: str | None = None
    actual_cost: float | None = None


class ExecutionState(Model):
    proposal_digest: str | None = None
    sandbox_proposal: bool = False
    dashboard_diff: str | None = None
    trace: Trace = Trace()
    model_name: str | None = None
    usage: dict[str, int | float] = {}
    provider: str = "FakeProvider"
    id: str = Field(default_factory=lambda: uuid4().hex)
    status: str = "RECEIVED"
    history: list[str] = ["RECEIVED"]
    attempts: int = 0
    failure: str | None = None
    analysis: AnalysisResult | None = None
    repository: Repository | None = None
    evidence: list[Evidence] = []
    plan: Plan | None = None
