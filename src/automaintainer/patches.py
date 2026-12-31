"""Preview bounded edits in a disposable, disconnected Git repository."""

import ast
import os
import re
import subprocess
from difflib import unified_diff
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir

from pydantic import Field

from .domain import ExecutionState, Model
from .policy import load_policy, security_review
from .research import safe, targets


class Change(Model):
    path: str
    before: str = Field(min_length=1, max_length=2048)
    after: str = Field(min_length=1, max_length=2048)


class Preview(Model):
    execution_id: str
    branch: str | None
    change: Change
    diff: str


def canonical(path: str, source: str, updated: str) -> str:
    lines = unified_diff(
        source.splitlines(True), updated.splitlines(True), fromfile="a/" + path, tofile="b/" + path
    )
    return "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines
    )


BENCHMARK = "Reproduce: subtract(5, 2) returns 7 but should return 3 in calculator.py."


def developer(run: ExecutionState, source: str) -> Change:
    if (
        not run.analysis
        or run.analysis.classification != "bug"
        or not run.plan
        or run.plan.files[0] != "calculator.py"
        or run.plan.steps[:1] != [BENCHMARK]
    ):
        raise ValueError("No automatic fix available. Provide a structured proposal.")
    functions = [
        node
        for node in parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name == "subtract"
    ]
    if len(functions) != 1 or len(functions[0].body) != 1:
        raise ValueError("Unexpected subtract implementation")
    statement = functions[0].body[0]
    if (
        not isinstance(statement, ast.Return)
        or statement.col_offset != 4
        or source.split("\n")[statement.lineno - 1] != "    return left + right"
        or ast.get_source_segment(source, statement) != "return left + right"
    ):
        raise ValueError("Expected the sample addition bug")
    return Change(
        path="calculator.py", before="    return left + right", after="    return left - right"
    )


def parse(source: str) -> ast.Module:
    try:
        tree = ast.parse(source)
        compile(source.encode("utf8"), "<preview>", "exec")
        return tree
    except (SyntaxError, RecursionError) as error:
        raise ValueError("Invalid Python proposal") from error


def rewrite(source: str, change: Change) -> str:
    if any(
        len(part.splitlines()) > 20 or "\r" in part or "\0" in part
        for part in (change.before, change.after)
    ):
        raise ValueError("Use up to 20 LF-delimited lines per side")
    if change.before == change.after or source.count(change.before) != 1:
        raise ValueError("Expected one unique edit")
    result = source.replace(change.before, change.after, 1)
    parse(result)
    return result


def git(cwd: Path, *args: str) -> str:
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "PATHEXT",
            "TEMP",
            "TMP",
            "TMPDIR",
            "LANG",
            "LC_ALL",
        }
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="file",
    )
    return subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-c", "core.hooksPath=" + os.devnull, *args],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        timeout=15,
    ).stdout.decode("utf8")


def without_hunk_titles(diff: str) -> str:
    """Drop Git's optional function context while preserving ranges and all body lines."""
    return re.sub(
        r"^(@@ -[0-9]+(?:,[0-9]+)? \+[0-9]+(?:,[0-9]+)? @@) [^\n]*", r"\1", diff, flags=re.MULTILINE
    )


def preview(
    run: ExecutionState,
    allowed: str,
    proposal: Change | None = None,
    *,
    expected_source: str | None = None,
) -> Preview:
    if (
        run.status != "COMPLETED"
        or not run.repository
        or not run.plan
        or not run.analysis
        or run.analysis.decision != "investigate"
    ):
        raise ValueError("A completed plan is required")
    if (
        not re.fullmatch(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.py", allowed)
        or (proposal is not None and proposal.path != allowed)
        or allowed != run.plan.files[0]
        or allowed not in {e.path for e in targets(run.evidence)}
    ):
        raise ValueError("Only the authorized planned Python source is allowed")
    root = run.repository.root.resolve(strict=True)
    policy = load_policy(root)
    if policy.autonomy_level < 1 or security_review(policy, allowed).status != "APPROVED":
        raise ValueError("Policy denied change")
    if Path(gettempdir()).resolve().is_relative_to(root):
        raise ValueError("Temporary directory must be outside target")
    path = root
    for part in Path(allowed).parts:
        path = path / part
        if not safe(path):
            raise ValueError("Linked source")
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Expected regular unlinked file")
    with path.open("rb") as stream:
        raw = stream.read(64001)
    if len(raw) > 64000 or b"\0" in raw:
        raise ValueError("Unsupported source")
    source = raw.decode("utf8").replace("\r\n", "\n")
    if expected_source is not None and source != expected_source:
        raise ValueError("Source changed since baseline")
    change = proposal or developer(run, source)
    updated = rewrite(source, change)
    expected = canonical(allowed, source, updated)
    if (
        not expected
        or len(expected.encode()) > 16000
        or security_review(policy, allowed, expected).status != "APPROVED"
    ):
        raise ValueError("Rejected diff")
    if policy.autonomy_level == 1:
        return Preview(execution_id=run.id, branch=None, change=change, diff=expected)
    branch = "automaintainer/" + run.id
    with TemporaryDirectory(prefix="automaintainer-") as directory:
        workspace = Path(directory)
        git(workspace, "init", "--template=", "-b", branch, ".")
        copy = workspace / allowed
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(source.encode())
        git(workspace, "add", "--", allowed)
        try:
            copy.write_bytes(updated.encode())
            git(workspace, "diff", "--check")
            diff = git(workspace, "diff", "--no-ext-diff", "--no-color", "--", allowed)
            diff = without_hunk_titles(diff)
            if (
                not diff
                or len(diff.encode()) > 16000
                or "\n".join(diff.split("\n")[2:]) != expected
            ):
                raise ValueError("Empty or oversized diff")
            return Preview(
                execution_id=run.id,
                branch=git(workspace, "branch", "--show-current").strip(),
                change=change,
                diff=diff,
            )
        finally:
            git(workspace, "restore", "--worktree", "--", allowed)
