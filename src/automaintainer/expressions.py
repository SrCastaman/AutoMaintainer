"""Validate generated integer expressions without importing or executing a target."""

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from .domain import Issue
from .operators import OPS, Example, checked_source, require
from .patches import Change, canonical, parse, rewrite
from .pytest_cases import PytestChecks, extract

SYMBOLS = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Eq: "==",
    ast.NotEq: "!=",
}


def evaluate(node: ast.expr, values: dict[str, int]) -> int:
    if isinstance(node, ast.Name) and node.id in values:
        return values[node.id]
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value <= 100:
        return int(node.value)
    op: type[ast.operator] | type[ast.cmpop]
    if isinstance(node, ast.BinOp):
        op, left, right = type(node.op), node.left, node.right
    elif isinstance(node, ast.Compare) and len(node.ops) == 1:
        op, left, right = type(node.ops[0]), node.left, node.comparators[0]
    else:
        raise ValueError("Unsupported expression")
    a, b = evaluate(left, values), evaluate(right, values)
    require(op in SYMBOLS and type(a) is type(b) is int)
    result = OPS[SYMBOLS[op]](a, b)
    require(abs(result) <= 10**12)
    return result


@dataclass(frozen=True)
class Expression:
    checks: PytestChecks
    source: str
    params: tuple[str, str]
    original: str
    solution: str = ""

    @property
    def examples(self) -> list[Example]:
        return self.checks.cases

    def failures(self, text: str) -> int:
        return self.outcomes(text).count("failed")

    def outcomes(self, text: str) -> list[str]:
        require(bool(re.fullmatch(r"[a-zA-Z0-9_ ()+*!=<>-]{1,160}", text)))
        try:
            node = ast.parse(text, mode="eval").body
        except SyntaxError as exc:
            raise ValueError("Invalid expression") from exc
        require(sum(1 for _ in ast.walk(node)) <= 32)
        require({n.id for n in ast.walk(node) if isinstance(n, ast.Name)} == set(self.params))
        rows = []
        for c in self.examples:
            value = evaluate(node, {self.params[0]: c.a, self.params[1]: c.b})
            require(type(value) is type(c.expected))
            rows.append("passed" if value == c.expected else "failed")
        return rows

    def change(self, *, diagnostic: bool = False) -> Change:
        require((self.failures(self.solution) > 0) == diagnostic)
        edit = Change(path=self.checks.path, before=self.original, after=self.solution)
        updated = rewrite(self.source, edit)
        require(shape(updated, self.checks.function) == (self.params, self.solution))
        return edit

    def diff(self) -> str:
        if not self.solution:
            return ""
        return canonical(self.checks.path, self.source, rewrite(self.source, self.change()))


def shape(source: str, name: str) -> tuple[tuple[str, str], str]:
    require(not re.search(r"coding[:=]", "\n".join(source.splitlines()[:2])))
    body = parse(source).body
    if (
        body
        and isinstance(body[0], ast.ImportFrom)
        and ast.unparse(body[0]) == "from __future__ import annotations"
    ):
        body = body[1:]
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        raise ValueError("Expected one function")
    f = body[0]
    args = f.args
    require(
        f.name == name
        and not (
            f.decorator_list
            or f.type_params
            or f.returns
            or args.defaults
            or args.kwonlyargs
            or args.posonlyargs
            or args.vararg
            or args.kwarg
        )
    )
    require(len(args.args) == 2 and all(a.annotation is None for a in args.args))
    params = (args.args[0].arg, args.args[1].arg)
    if len(f.body) == 1 and isinstance(f.body[0], ast.Return):
        expr = f.body[0].value
    elif (
        len(f.body) == 2 and isinstance(f.body[0], ast.Assign) and isinstance(f.body[1], ast.Return)
    ):
        assign, ret = f.body[0], f.body[1]
        require(
            len(assign.targets) == 1
            and isinstance(assign.targets[0], ast.Name)
            and isinstance(ret.value, ast.Name)
            and ret.value.id == assign.targets[0].id
            and ret.value.id not in params
        )
        expr = assign.value
    else:
        raise ValueError("Expected a direct return or one returned assignment")
    text = ast.get_source_segment(source, expr) if expr else None
    if not text or source.count(text) != 1:
        raise ValueError("Expected one expression")
    return params, text


def prepare(root: Path, issue: Issue, checks: PytestChecks) -> Expression:
    require(extract(root, checks.test_file, aliases=True) == checks)
    require(len({(c.a, c.b) for c in checks.cases}) == len(checks.cases))
    source = checked_source(root, issue, checks)
    params, text = shape(source, checks.function)
    target = Expression(checks, source, params, text)
    require(target.failures(text) > 0)
    return target
