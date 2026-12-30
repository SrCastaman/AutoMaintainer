"""Verify isolated binary operator edits using explicit examples, without importing target code."""

import ast
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StrictBool

from .domain import Issue, Model
from .patches import Change, canonical, parse, rewrite
from .policy import load_policy, security_review
from .research import safe, sources


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("Invalid operator task, source or policy")


Integer = Annotated[int, Field(strict=True, ge=-1000000, le=1000000)]
OPS: dict[str, Callable[[int, int], int]] = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
}


class InvalidExamples(ValueError):
    pass


class Example(Model):
    a: Integer
    b: Integer
    expected: Integer | StrictBool


class Checks(Model):
    path: str = Field(max_length=180, pattern=r"^(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.py$")
    function: str = Field(max_length=80, pattern=r"^[a-zA-Z_][a-zA-Z_0-9]*$")
    cases: list[Example] = Field(min_length=4, max_length=24)


class Choice(Model):
    replacement: Literal["+", "-", "*", "<", "<=", ">", ">=", "==", "!="]


def load_checks(path: Path) -> Checks:
    with path.open("rb") as stream:
        raw = stream.read(32769)
    require(len(raw) <= 32768)
    return Checks.model_validate_json(raw)


@dataclass(frozen=True)
class Target:
    checks: Checks
    source: str
    left: str
    right: str
    original: str
    solution: str

    def change(self, symbol: str) -> Change:
        return Change(
            path=self.checks.path,
            before=f"{self.left} {self.original} {self.right}",
            after=f"{self.left} {symbol} {self.right}",
        )

    def diff(self) -> str:
        fixed = rewrite(self.source, self.change(self.solution))
        return canonical(self.checks.path, self.source, fixed)

    def failures(self, symbol: str) -> int:
        return sum(
            OPS[symbol](c.a, c.b) != c.expected
            or type(OPS[symbol](c.a, c.b)) is not type(c.expected)
            for c in self.checks.cases
        )


def expression(source: str, name: str) -> tuple[str, str, str]:
    tree = parse(source)
    if not all(isinstance(n, ast.FunctionDef) for n in tree.body):
        raise ValueError("Only function modules are supported")
    functions = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
    require(len(functions) == 1)
    f = functions[0]
    args = f.args
    require(
        not f.decorator_list
        and not f.type_params
        and len(args.args) == 2
        and not (args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs or args.defaults)
    )
    for arg in args.args:
        require(
            arg.annotation is None
            or isinstance(arg.annotation, ast.Name)
            and arg.annotation.id == "int"
        )
    left, right = (arg.arg for arg in args.args)
    if len(f.body) != 1 or not isinstance(f.body[0], ast.Return) or f.body[0].value is None:
        raise ValueError("Expected one return expression")
    expr = f.body[0].value
    text = ast.get_source_segment(source, expr)
    if not text or not isinstance(expr, (ast.BinOp, ast.Compare)):
        raise ValueError("Expected binary expression")
    symbols = [s for s in OPS if text == f"{left} {s} {right}"]
    require(len(symbols) == 1 and source.count(text) == 1)
    symbol = symbols[0]
    kind = type(OPS[symbol](0, 0)).__name__
    require(f.returns is None or isinstance(f.returns, ast.Name) and f.returns.id == kind)
    return left, right, symbol


def inspect(root: Path, issue: Issue, checks: Checks) -> Target:
    require(len(issue.body) <= 1200)
    path = checks.path
    policy = load_policy(root)
    require(
        safe(root)
        and policy.autonomy_level == 2
        and security_review(policy, path).status == "APPROVED"
    )
    require(
        Path(path).name != "calculator.py"
        and not Path(path).name.startswith("test_")
        and "tests" not in Path(path).parts
    )
    require(
        bool(re.search(r"(?<![\w./-])" + re.escape(path) + r"(?![\w/-])", issue.body))
        and bool(re.search(r"\b" + re.escape(checks.function) + r"\b", issue.body))
    )
    require(len({(c.a, c.b) for c in checks.cases}) == len(checks.cases))
    source = next(
        (s for p, s in sources(root, 250000, python_only=True) if p.as_posix() == path), ""
    ).replace("\r\n", "\n")
    require(
        bool(source) and source.isascii() and all(ch.isprintable() or ch in "\n\t" for ch in source)
    )
    left, right, original = expression(source, checks.function)
    options = [
        symbol
        for symbol, fn in OPS.items()
        if type(fn(0, 0)) is type(OPS[original](0, 0))
        and all(
            type(fn(c.a, c.b)) is type(c.expected) and fn(c.a, c.b) == c.expected
            for c in checks.cases
        )
    ]
    if not options:
        raise InvalidExamples(
            "No supported operator matches all examples. Check expected values and types."
        )
    if len(options) > 1:
        raise InvalidExamples(
            "Ambiguous examples. Add cases that distinguish the matching operators."
        )
    if original == options[0]:
        raise InvalidExamples("The original operator already passes every example.")
    target = Target(checks, source, left, right, original, options[0])
    require(security_review(policy, path, target.diff()).status == "APPROVED")
    return target
