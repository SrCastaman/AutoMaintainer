"""Verify isolated binary operator edits using explicit examples, without importing target code."""

import ast
import operator
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StrictBool, TypeAdapter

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
    expected: Integer | StrictBool | Literal["ValueError"]


class FunctionSpec(Model):
    path: str = Field(max_length=180, pattern=r"^(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.py$")
    function: str = Field(max_length=80, pattern=r"^[a-zA-Z_][a-zA-Z_0-9]*$")


class Checks(FunctionSpec):
    cases: list[Example] = Field(min_length=4, max_length=24)


class Batch(Model):
    targets: list[Checks] = Field(min_length=2, max_length=4)


class Choice(Model):
    replacement: Literal["+", "-", "*", "<", "<=", ">", ">=", "==", "!="]


def load_checks(path: Path) -> Checks | Batch:
    with path.open("rb") as stream:
        raw = stream.read(32769)
    require(len(raw) <= 32768)
    return TypeAdapter(Checks | Batch).validate_json(raw)


@dataclass(frozen=True)
class Target:
    checks: Checks
    source: str
    left: str
    right: str
    original: str
    solution: str
    examples: list[Example]
    conditional: bool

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
            for c in self.examples
        )


@dataclass(frozen=True)
class Branch:
    yes: int | str
    no: int | str

    def transform(self, checks: Checks, left: str, right: str) -> list[Example]:
        results = []
        for c in checks.cases:

            def value(part: int | str, c: Example = c) -> int | str:
                if part == left:
                    return c.a
                if part == right:
                    return c.b
                return part

            first, second = value(self.yes), value(self.no)
            if type(c.expected) is bool or first == second or c.expected not in (first, second):
                raise InvalidExamples("Each case must distinguish the two supported branches.")
            results.append(Example(a=c.a, b=c.b, expected=c.expected == first))
        return results


def branch_value(node: ast.stmt, params: tuple[str, str]) -> int | str:
    if isinstance(node, ast.Raise) and node.cause is None and isinstance(node.exc, ast.Call):
        call = node.exc
        require(
            isinstance(call.func, ast.Name) and call.func.id == "ValueError" and not call.keywords
        )
        require(
            not call.args
            or (
                len(call.args) == 1
                and isinstance(call.args[0], ast.Constant)
                and type(call.args[0].value) is str
            )
        )
        return "ValueError"
    if isinstance(node, ast.Return):
        result = node.value
        if isinstance(result, ast.Name) and result.id in params:
            return result.id
        if (
            isinstance(result, ast.Constant)
            and type(result.value) is int
            and 0 <= result.value <= 1000000
        ):
            return int(result.value)
    raise ValueError("Unsupported conditional branch")


def structure(source: str, name: str) -> tuple[str, str, str, Branch | None]:
    tree = parse(source)
    if ast.get_docstring(tree) is not None:
        tree.body.pop(0)
    if not all(isinstance(n, ast.FunctionDef) for n in tree.body):
        raise ValueError("Only function modules are supported")
    functions = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
    require(len(functions) == 1)
    f = functions[0]
    if ast.get_docstring(f) is not None:
        f.body.pop(0)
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
    branch = None
    require("ValueError" not in (left, right))
    if len(f.body) == 1 and isinstance(f.body[0], ast.Return) and f.body[0].value is not None:
        expr = f.body[0].value
    elif f.body and isinstance(f.body[0], ast.If):
        cond = f.body[0]
        require(len(cond.body) == 1 and isinstance(cond.test, ast.Compare))
        if len(f.body) == 2 and not cond.orelse:
            alternative = f.body[1]
        elif len(f.body) == 1 and len(cond.orelse) == 1:
            alternative = cond.orelse[0]
        else:
            raise ValueError("Expected exactly two branches")
        require(all(isinstance(n, ast.FunctionDef) and n.name != "ValueError" for n in tree.body))
        params = (left, right)
        branch = Branch(branch_value(cond.body[0], params), branch_value(alternative, params))
        expr = cond.test
    else:
        raise ValueError("Expected a return or one conditional")
    text = ast.get_source_segment(source, expr)
    if not text or not isinstance(expr, (ast.BinOp, ast.Compare)):
        raise ValueError("Expected binary expression")
    symbols = [s for s in OPS if text == f"{left} {s} {right}"]
    require(len(symbols) == 1 and source.count(text) == 1)
    symbol = symbols[0]
    kind = "int" if branch else type(OPS[symbol](0, 0)).__name__
    require(f.returns is None or isinstance(f.returns, ast.Name) and f.returns.id == kind)
    return left, right, symbol, branch


def expression(source: str, name: str) -> tuple[str, str, str]:
    left, right, symbol, _ = structure(source, name)
    return left, right, symbol


def checked_source(root: Path, issue: Issue, checks: FunctionSpec) -> str:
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
    source = next(
        (s for p, s in sources(root, 250000, python_only=True) if p.as_posix() == path), ""
    ).replace("\r\n", "\n")
    require(
        bool(source) and source.isascii() and all(ch.isprintable() or ch in "\n\t" for ch in source)
    )
    return source


def inspect(root: Path, issue: Issue, checks: Checks) -> Target:
    require(len({(c.a, c.b) for c in checks.cases}) == len(checks.cases))
    source = checked_source(root, issue, checks)
    path = checks.path
    policy = load_policy(root)
    left, right, original, branch = structure(source, checks.function)
    examples = branch.transform(checks, left, right) if branch else checks.cases
    options = [
        symbol
        for symbol, fn in OPS.items()
        if type(fn(0, 0)) is type(OPS[original](0, 0))
        and all(
            type(fn(c.a, c.b)) is type(c.expected) and fn(c.a, c.b) == c.expected for c in examples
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
    target = Target(checks, source, left, right, original, options[0], examples, branch is not None)
    require(security_review(policy, path, target.diff()).status == "APPROVED")
    return target
