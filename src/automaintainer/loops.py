"""Static verification of a single filtered integer accumulation."""

import ast
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from pydantic import Field

from .domain import Issue, Model
from .operators import OPS, FunctionSpec, Integer, InvalidExamples, checked_source, require
from .patches import Change, canonical, parse, rewrite
from .policy import load_policy, security_review
from .rules import COMPARISONS
from .transforms import Numbers

ACTIONS = ("sum", "count")


class LoopCase(Model):
    values: Numbers
    threshold: Integer
    expected: int = Field(strict=True, ge=-16000000, le=16000000)


class LoopChecks(FunctionSpec):
    test_file: str
    test_digest: str
    cases: list[LoopCase] = Field(min_length=4, max_length=24)


def accumulate(case: LoopCase, ops: tuple[str, ...]) -> int:
    comparison, action = ops
    require(comparison in COMPARISONS and action in ACTIONS)
    return sum(
        value if action == "sum" else 1
        for value in case.values
        if OPS[comparison](value, case.threshold)
    )


@dataclass(frozen=True)
class Loop:
    ops: tuple[str, ...]
    item: str
    limit: str
    total: str
    condition_line: int
    update_line: int


def loop_shape(source: str, name: str) -> Loop:
    require(len(source) <= 2048 and len(source.splitlines()) <= 20 and source.isascii())
    tree = parse(source)
    body = tree.body[1:] if ast.get_docstring(tree) is not None else tree.body
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        raise InvalidExamples("Expected a single loop function.")
    f = body[0]
    args = f.args
    require(
        f.name == name
        and len(args.args) == 2
        and not (
            f.decorator_list
            or f.type_params
            or args.vararg
            or args.kwarg
            or args.posonlyargs
            or args.kwonlyargs
            or args.defaults
        )
    )
    values, limit = args.args
    for node, expected in [
        (values.annotation, "list[int]"),
        (limit.annotation, "int"),
        (f.returns, "int"),
    ]:
        require(node is None or ast.get_source_segment(source, node) == expected)
    steps = f.body[1:] if ast.get_docstring(f) is not None else f.body
    if (
        len(steps) != 3
        or not isinstance(steps[0], ast.Assign)
        or not isinstance(steps[1], ast.For)
        or not isinstance(steps[2], ast.Return)
    ):
        raise InvalidExamples("Expected zero initialization, one for loop and a return.")
    init, loop, end = steps[0], steps[1], steps[2]
    if (
        len(init.targets) != 1
        or not isinstance(init.targets[0], ast.Name)
        or not isinstance(loop.target, ast.Name)
    ):
        raise InvalidExamples("Expected plain local names.")
    total, item = init.targets[0].id, loop.target.id
    require(len({values.arg, limit.arg, total, item}) == 4)
    require(
        isinstance(init.value, ast.Constant)
        and type(init.value.value) is int
        and init.value.value == 0
    )
    require(isinstance(end.value, ast.Name) and end.value.id == total)
    require(isinstance(loop.iter, ast.Name) and loop.iter.id == values.arg and not loop.orelse)
    if len(loop.body) != 1 or not isinstance(loop.body[0], ast.If):
        raise InvalidExamples("Expected one filter.")
    condition = loop.body[0]
    require(not condition.orelse and len(condition.body) == 1)
    update = condition.body[0]
    require(isinstance(update, ast.AugAssign) and condition.lineno < update.lineno)
    test = ast.get_source_segment(source, condition.test)
    add = ast.get_source_segment(source, update)
    comparisons = [op for op in COMPARISONS if test == f"{item} {op} {limit.arg}"]
    require(len(comparisons) == 1 and add in (f"{total} += {item}", f"{total} += 1"))
    action = "sum" if add == f"{total} += {item}" else "count"
    return Loop(
        (comparisons[0], action),
        item,
        limit.arg,
        total,
        condition.test.lineno - 1,
        update.lineno - 1,
    )


@dataclass(frozen=True)
class LoopTarget:
    checks: LoopChecks
    source: str
    loop: Loop
    solution: tuple[str, ...]

    @property
    def original(self) -> tuple[str, ...]:
        return self.loop.ops

    @property
    def examples(self) -> list[LoopCase]:
        return self.checks.cases

    def failures(self, ops: tuple[str, ...]) -> int:
        return sum(accumulate(c, ops) != c.expected for c in self.examples)

    def change(self, ops: tuple[str, ...]) -> Change:
        comp, action = ops
        require(comp in COMPARISONS and action in ACTIONS and ops != self.original)
        loop = self.loop
        lines = self.source.splitlines(keepends=True)
        old = f"{loop.item} {self.original[0]} {loop.limit}"
        new = f"{loop.item} {comp} {loop.limit}"
        lines[loop.condition_line] = lines[loop.condition_line].replace(old, new, 1)
        old = f"{loop.total} += " + (loop.item if self.original[1] == "sum" else "1")
        new = f"{loop.total} += " + (loop.item if action == "sum" else "1")
        lines[loop.update_line] = lines[loop.update_line].replace(old, new, 1)
        return Change(path=self.checks.path, before=self.source, after="".join(lines))

    def diff(self) -> str:
        return canonical(
            self.checks.path, self.source, rewrite(self.source, self.change(self.solution))
        )


def inspect_loop(root: Path, issue: Issue, checks: LoopChecks) -> LoopTarget:
    source = checked_source(root, issue, checks)
    loop = loop_shape(source, checks.function)
    cases = checks.cases
    require(len({(tuple(c.values), c.threshold) for c in cases}) == len(cases))
    if not any(not c.values for c in cases) or not any(c.threshold in c.values for c in cases):
        raise InvalidExamples("Include an empty list and an item equal to the threshold.")
    matches = [
        ops
        for ops in product(COMPARISONS, ACTIONS)
        if all(accumulate(c, ops) == c.expected for c in cases)
    ]
    if len(matches) != 1 or matches[0] == loop.ops:
        raise InvalidExamples("Expected exactly one different filter and accumulation pair.")
    target = LoopTarget(checks, source, loop, matches[0])
    require(security_review(load_policy(root), checks.path, target.diff()).status == "APPROVED")
    return target
