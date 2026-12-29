"""Disposable Git publication rehearsal. No network client or external destination."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import Field

from .domain import ExecutionState, Model
from .patches import git
from .policy import load_policy
from .pull_review import FileChange, Snapshot, inspect_pr
from .qa import BASE, FIX, Report
from .research import read
from .review import review


class Trigger(Model):
    repository: str
    issue: int = Field(gt=0, strict=True)
    actor_id: int = Field(gt=0, strict=True)
    command: str

    def authorize(self) -> None:
        # Fixed test installation and collaborator roster, never a real credential.
        if (
            self.repository != "demo/sample"
            or self.issue != 7
            or self.actor_id != 33
            or self.command != "/agent fix"
        ):
            raise ValueError("Unauthorized simulation command")


class Draft(Model):
    updated_existing: bool = False
    issue: int
    base: str
    head: str
    commit: str
    title: str
    body: str
    comments: list[str]
    dry_run: Literal[True] = True
    publication_allowed: Literal[False] = False


def commit(folder: Path, message: str) -> str:
    git(folder, "add", "--", "calculator.py")
    git(
        folder,
        "-c",
        "user.name=AutoMaintainer Simulation",
        "-c",
        "user.email=simulation@example.invalid",
        "commit",
        "-m",
        message,
    )
    return git(folder, "rev-parse", "HEAD").strip()


def head(folder: Path, branch: str) -> str:
    return git(folder, "rev-parse", "refs/heads/" + branch).strip()


class LocalSession:
    """One temporary bare mirror per exercise. No caller-supplied push URL."""

    def __init__(self) -> None:
        self.directory = TemporaryDirectory(prefix="am-rehearsal-")
        self.work = Path(self.directory.name) / "work"
        self.mirror = Path(self.directory.name) / "mirror.git"
        self.drafts: dict[int, Draft] = {}

    def __enter__(self) -> "LocalSession":
        try:
            self.work.mkdir()
            git(self.work, "init", "--template=", "-b", "main", ".")
            (self.work / "calculator.py").write_bytes(BASE.encode())
            self.base = commit(self.work, "test: seed trusted calculator")
            git(self.work, "clone", "--bare", "--template=", "--no-local", ".", str(self.mirror))
            return self
        except BaseException:
            self.directory.cleanup()
            raise

    def __exit__(self, *args: object) -> None:
        self.directory.cleanup()

    def fresh(self) -> None:
        if head(self.mirror, "main") != self.base:
            raise ValueError("Stale default branch")

    def seed_review_branch(self) -> None:
        git(self.mirror, "branch", "automaintainer/issue-7", self.base)

    def simulate(
        self, trigger: Trigger, state: ExecutionState, qa: Report, *, update_existing: bool = False
    ) -> Draft:
        trigger.authorize()
        if not state.repository:
            raise ValueError("Missing repository")
        root = state.repository.root
        policy = load_policy(root)
        result = review(state, qa, policy)
        if result.decision.status != "APPROVED" or not policy.dry_run:
            raise ValueError("Review or policy rejected")
        if read(root, Path("calculator.py"), 64000).replace("\r\n", "\n") != BASE:
            raise ValueError("Stale sample")
        self.fresh()
        number = trigger.issue
        if number in self.drafts:
            return self.drafts[number]
        branch = f"automaintainer/issue-{number}"
        if update_existing:
            if head(self.mirror, branch) != self.base:
                raise ValueError("Stale review branch")
            patch = git(self.mirror, "show", "--format=", "--root", branch, "--", "calculator.py")
            snapshot = Snapshot(
                number=number,
                head=self.base,
                branch=branch,
                external=False,
                files=[
                    FileChange(
                        filename="calculator.py",
                        patch=patch[patch.index("@@") :],
                        additions=2,
                        deletions=0,
                    )
                ],
            )
            findings = inspect_pr(snapshot, suggest=True)
            if not any(c.suggestion == "    return left - right" for c in findings.comments):
                raise ValueError("No matching correction")
        git(self.work, "switch", "-c", branch, self.base)
        (self.work / "calculator.py").write_bytes(FIX.encode())
        sha = commit(self.work, f"fix: correct subtraction for #{number}")
        if git(self.work, "diff", self.base, sha) != qa.attempts[-1].patch.diff:
            raise ValueError("Commit differs from reviewed patch")
        self.fresh()
        ref = "refs/heads/" + branch
        if update_existing and head(self.mirror, branch) != self.base:
            raise ValueError("Stale review branch")
        git(
            self.work,
            "-c",
            "protocol.allow=never",
            "-c",
            "protocol.file.allow=always",
            "push",
            str(self.mirror),
            ref + ":" + ref,
        )
        self.fresh()
        if head(self.mirror, branch) != sha:
            raise ValueError("Branch verification failed")
        summary = (
            f"Closes #{number}\n\nExecution {state.id}\n"
            f"QA: 4/4 passed after {len(qa.attempts)} attempt(s), no final regressions.\n"
            f"Code: {result.code.status}. Security: {result.security.status}.\n"
            "Human merge approval required."
        )
        draft = Draft(
            updated_existing=update_existing,
            issue=number,
            base=self.base,
            head=branch,
            commit=sha,
            title=f"Correct subtraction (#{number})",
            body=summary,
            comments=[
                f"#{number}: validation passed.",
                f"#{number}: simulated draft ready for review.",
            ],
        )
        self.drafts[number] = draft
        return draft
