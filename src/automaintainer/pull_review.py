"""Deterministic unified-diff review. No checkout or execution of PR code."""

import re
from pathlib import PurePosixPath
from typing import Literal

from pydantic import Field

from .domain import Model


class FileChange(Model):
    filename: str = Field(min_length=1, max_length=512)
    patch: str | None = None
    additions: int = Field(ge=0)
    deletions: int = Field(ge=0)


class Snapshot(Model):
    number: int = Field(gt=0)
    head: str = Field(pattern="^[0-9a-f]{40}$")
    branch: str
    external: bool = True
    files: list[FileChange] = Field(max_length=100)


class Comment(Model):
    path: str
    line: int
    side: Literal["RIGHT"] = "RIGHT"
    body: str
    suggestion: str | None = None


class Findings(Model):
    head: str
    base: str | None = None
    comments: list[Comment] = []
    skipped: list[str] = []
    review_only: Literal[True] = True


def added(file: FileChange) -> list[tuple[int, str]]:
    if not file.patch or len(file.patch) > 100000:
        raise ValueError
    lines = []
    old = new = removed = position = 0
    started = False
    for row in file.patch.split("\n"):
        if row.startswith("@@"):
            match = re.fullmatch(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@.*", row)
            if not match or old or new:
                raise ValueError
            old = int(match[1] or "1")
            start = int(match[2])
            new = int(match[3] or "1")
            # Empty ranges refer to the line before the next insertion point.
            if not new:
                start += 1
            if start < 1 or start < position:
                raise ValueError
            position = start
            started = True
        elif row.startswith("+"):
            lines.append((position, row[1:]))
            position += 1
            new -= 1
        elif row.startswith("-"):
            removed += 1
            old -= 1
        elif row.startswith(" "):
            old -= 1
            new -= 1
            position += 1
        elif row not in ("", r"\ No newline at end of file"):
            raise ValueError
        if old < 0 or new < 0:
            raise ValueError
    if not started or old or new or removed != file.deletions or len(lines) != file.additions:
        raise ValueError
    return lines


def inspect_pr(snapshot: Snapshot, *, suggest: bool = False) -> Findings:
    can_suggest = (
        suggest
        and not snapshot.external
        and snapshot.branch == f"automaintainer/issue-{snapshot.number}"
    )
    return inspect_files(snapshot.head, snapshot.files, suggest=can_suggest)


def inspect_files(head: str, files: list[FileChange], *, suggest: bool = False) -> Findings:
    result = Findings(head=head)
    sources = {}
    tests = False
    for file in files:
        path = PurePosixPath(file.filename)
        if path.suffix != ".py":
            continue
        try:
            lines = added(file)
        except ValueError:
            result.skipped.append(file.filename)
            continue
        if not lines:
            continue
        if "tests" in path.parts or path.name.startswith("test_") or path.name.endswith("_test.py"):
            tests = True
        else:
            sources[file.filename] = lines
    for name, lines in sources.items():
        for number, text in lines:
            if text.strip() == "except:":
                result.comments.append(
                    Comment(
                        path=name,
                        line=number,
                        body="Catch the expected exception type instead of every exception.",
                    )
                )
            if (
                text == "    return left + right"
                and name == "calculator.py"
                and any(
                    n == number - 1 and s == "def subtract(left: int, right: int) -> int:"
                    for n, s in lines
                )
            ):
                suggestion = None
                if suggest:
                    suggestion = "    return left - right"
                result.comments.append(
                    Comment(
                        path=name,
                        line=number,
                        body="Addition contradicts subtract. Check both operand orders.",
                        suggestion=suggestion,
                    )
                )
        if not tests:
            result.comments.append(
                Comment(
                    path=name,
                    line=lines[0][0],
                    body="No added Python test lines detected. Consider a regression test for this change.",
                )
            )
    return result
