"""Single-input transformations with fixed semantics and literal pytest examples."""

import ast
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import Field, StrictBool, StrictStr

from .domain import Issue, Model
from .operators import FunctionSpec, Integer, InvalidExamples, checked_source, require
from .patches import Change, canonical, parse, rewrite
from .policy import load_policy, security_review
from .screening import unsafe_context

Text = Annotated[StrictStr, Field(max_length=64)]
Numbers = Annotated[list[Integer], Field(max_length=16)]
TEXT = ("strip", "lstrip", "rstrip", "lower", "upper")
VALIDATE = ("isalpha", "isdigit", "isalnum")
LISTS = ("ascending", "descending", "reverse", "unique")


class Pair(Model):
    value: Text | Numbers
    expected: Text | Numbers | StrictBool


class TransformChecks(FunctionSpec):
    test_file: str
    test_digest: str
    cases: list[Pair] = Field(min_length=4, max_length=24)


def evaluate(op: str, value: str | list[int]) -> str | list[int] | bool:
    if isinstance(value, str):
        require(op in TEXT + VALIDATE)
        methods: dict[str, Callable[[str], str | bool]] = {
            "strip": str.strip,
            "lstrip": str.lstrip,
            "rstrip": str.rstrip,
            "lower": str.lower,
            "upper": str.upper,
            "isalpha": str.isalpha,
            "isdigit": str.isdigit,
            "isalnum": str.isalnum,
        }
        return methods[op](value)
    require(op in LISTS)
    if op == "unique":
        return list(dict.fromkeys(value))
    if op == "reverse":
        return value[::-1]
    return sorted(value, reverse=op == "descending")


def render(op: str, arg: str) -> str:
    if op in TEXT + VALIDATE:
        return f"{arg}.{op}()"
    return {
        "ascending": f"sorted({arg})",
        "descending": f"sorted({arg}, reverse=True)",
        "reverse": f"{arg}[::-1]",
        "unique": f"list(dict.fromkeys({arg}))",
    }[op]


def shape(source: str, name: str) -> tuple[str, str]:
    tree = parse(source)
    body = tree.body[1:] if ast.get_docstring(tree) is not None else tree.body
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        raise InvalidExamples("Expected a single transformation function.")
    f = body[0]
    args = f.args
    require(
        f.name == name
        and len(args.args) == 1
        and not (
            f.decorator_list
            or f.type_params
            or args.posonlyargs
            or args.kwonlyargs
            or args.vararg
            or args.kwarg
            or args.defaults
        )
    )
    statements = f.body[1:] if ast.get_docstring(f) is not None else f.body
    if len(statements) != 1 or not isinstance(statements[0], ast.Return) or not statements[0].value:
        raise InvalidExamples("Expected one direct return expression.")
    arg = args.args[0]
    require(not {arg.arg, name}.intersection({"sorted", "list", "dict", "str", "int", "bool"}))
    expression = ast.get_source_segment(source, statements[0].value)
    matches = [op for op in TEXT + VALIDATE + LISTS if render(op, arg.arg) == expression]
    require(len(matches) == 1 and source.count(render(matches[0], arg.arg)) == 1)
    op = matches[0]
    kind = "list[int]" if op in LISTS else "str"
    for annotation, expected in [
        (arg.annotation, kind),
        (f.returns, "bool" if op in VALIDATE else kind),
    ]:
        if annotation:
            require(ast.get_source_segment(source, annotation) == expected)
    return arg.arg, op


@dataclass(frozen=True)
class Transform:
    checks: TransformChecks
    source: str
    arg: str
    original: str
    solution: str
    options: tuple[str, ...]

    @property
    def examples(self) -> list[Pair]:
        return self.checks.cases

    def change(self, op: str) -> Change:
        require(op in self.options)
        return Change(
            path=self.checks.path,
            before=render(self.original, self.arg),
            after=render(op, self.arg),
        )

    def failures(self, op: str) -> int:
        return sum(evaluate(op, c.value) != c.expected for c in self.examples)

    def diff(self) -> str:
        return canonical(
            self.checks.path, self.source, rewrite(self.source, self.change(self.solution))
        )


def inspect_transform(root: Path, issue: Issue, checks: TransformChecks) -> Transform:
    source = checked_source(root, issue, checks)
    arg, original = shape(source, checks.function)
    options = next(group for group in (TEXT, VALIDATE, LISTS) if original in group)
    cases = checks.cases
    require(len({json.dumps(c.value) for c in cases}) == len(cases))
    require(len(json.dumps([c.model_dump() for c in cases])) <= 3000)
    for c in cases:
        for value in (c.value, c.expected):
            if isinstance(value, str):
                require(value.isprintable() and not unsafe_context(value))
        require(isinstance(c.value, list) == (original in LISTS))
        require(type(c.expected) is type(evaluate(original, c.value)))
    valid = [op for op in options if all(evaluate(op, c.value) == c.expected for c in cases)]
    if len(valid) != 1 or valid[0] == original:
        raise InvalidExamples("Expected one different transformation matching every example.")
    target = Transform(checks, source, arg, original, valid[0], options)
    require(security_review(load_policy(root), checks.path, target.diff()).status == "APPROVED")
    return target
