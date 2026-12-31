"""Bounded edits to comparison operators in integer decision trees."""

import ast
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from .domain import Issue
from .operators import OPS, InvalidExamples, checked_source, require
from .patches import Change, canonical, parse, rewrite
from .policy import load_policy, security_review
from .rules import COMPARISONS, RuleCase, RuleChecks


@dataclass(frozen=True)
class Condition:
    left: str
    op: str
    right: str
    row: int
    column: int


@dataclass(frozen=True)
class Tree:
    params: tuple[str, ...]
    tests: tuple[Condition, ...]
    leaves: dict[int, tuple[tuple[int, bool], ...]]

    @property
    def ops(self) -> tuple[str, ...]:
        return tuple(t.op for t in self.tests)

    def result(self, values: tuple[int, ...], ops: tuple[str, ...]) -> int:
        env = dict(zip(self.params, values, strict=True))
        outcomes = [
            bool(OPS[op](env[t.left], env[t.right] if t.right in env else int(t.right)))
            for op, t in zip(ops, self.tests, strict=True)
        ]
        return next(
            v for v, path in self.leaves.items() if all(outcomes[i] == flag for i, flag in path)
        )


def tree_shape(source: str, name: str) -> Tree:
    require(len(source) <= 2048 and len(source.splitlines()) <= 20 and source.isascii())
    module = parse(source)
    body = module.body[1:] if ast.get_docstring(module) is not None else module.body
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        raise InvalidExamples("Expected a single decision function.")
    f = body[0]
    args = f.args
    params = tuple(arg.arg for arg in args.args)
    require(
        f.name == name
        and len(params) in (3, 4)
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
    require(
        all(
            arg.annotation is None
            or isinstance(arg.annotation, ast.Name)
            and arg.annotation.id == "int"
            for arg in args.args
        )
    )
    require(f.returns is None or isinstance(f.returns, ast.Name) and f.returns.id == "int")
    tests: list[Condition] = []
    leaves: dict[int, tuple[tuple[int, bool], ...]] = {}
    used: set[str] = set()

    def visit(block: list[ast.stmt], path: tuple[tuple[int, bool], ...]) -> None:
        require(len(block) == 1)
        node = block[0]
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Constant):
            result = node.value.value
            if type(result) is not int or not 0 <= result <= 1000000 or result in leaves:
                raise InvalidExamples("Expected distinct nonnegative integer results.")
            leaves[result] = path
            return
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
            raise InvalidExamples("Expected if/elif/else with simple comparisons.")
        cond = node.test
        require(len(tests) < 4 and len(cond.ops) == 1 and cond.lineno == cond.end_lineno)
        words = (ast.get_source_segment(source, cond) or "").split(" ")
        require(len(words) == 3 and words[1] in COMPARISONS and words[0] in params)
        left, op, right = words
        require(right in params or (right.isdecimal() and int(right) <= 1000000))
        used.update(word for word in (left, right) if word in params)
        index = len(tests)
        tests.append(Condition(left, op, right, cond.lineno - 1, cond.col_offset + len(left) + 1))
        visit(node.body, (*path, (index, True)))
        visit(node.orelse, (*path, (index, False)))

    visit(f.body[1:] if ast.get_docstring(f) is not None else f.body, ())
    require(len(tests) >= 2 and used == set(params))
    return Tree(params, tuple(tests), leaves)


@dataclass(frozen=True)
class BranchTarget:
    checks: RuleChecks
    source: str
    tree: Tree
    solution: tuple[str, ...]

    @property
    def original(self) -> tuple[str, ...]:
        return self.tree.ops

    @property
    def examples(self) -> list[RuleCase]:
        return self.checks.cases

    def failures(self, ops: tuple[str, ...]) -> int:
        return sum(self.tree.result(c.inputs, ops) != c.expected for c in self.examples)

    def needs_edit(self, index: int) -> bool:
        test = self.tree.tests[index]
        for case in self.examples:
            expected = dict(self.tree.leaves[case.expected]).get(index)
            if expected is None:
                continue
            env = dict(zip(self.tree.params, case.inputs, strict=True))
            right = env[test.right] if test.right in env else int(test.right)
            if OPS[test.op](env[test.left], right) != expected:
                return True
        return False

    def change(self, ops: tuple[str, ...]) -> Change:
        require(len(ops) == len(self.original) and all(op in COMPARISONS for op in ops))
        require(1 <= sum(a != b for a, b in zip(self.original, ops, strict=True)) <= 2)
        lines = self.source.splitlines(keepends=True)
        for t, new in zip(self.tree.tests, ops, strict=True):
            line = lines[t.row]
            col = t.column
            require(line[col : col + len(t.op)] == t.op)
            lines[t.row] = line[:col] + new + line[col + len(t.op) :]
        return Change(path=self.checks.path, before=self.source, after="".join(lines))

    def diff(self) -> str:
        return canonical(
            self.checks.path, self.source, rewrite(self.source, self.change(self.solution))
        )


def inspect_branches(root: Path, issue: Issue, checks: RuleChecks) -> BranchTarget:
    source = checked_source(root, issue, checks)
    tree = tree_shape(source, checks.function)
    cases = checks.cases
    require(all(type(c.expected) is int and len(c.inputs) == len(tree.params) for c in cases))
    require(len({c.inputs for c in cases}) == len(cases))
    if {c.expected for c in cases} != set(tree.leaves):
        raise InvalidExamples("Cover every distinct return value in the tree.")

    def matches(ops: tuple[str, ...]) -> bool:
        return all(tree.result(c.inputs, ops) == c.expected for c in cases)

    if matches(tree.ops):
        raise InvalidExamples("The original tree already passes every example.")
    solutions = [
        ops
        for ops in product(COMPARISONS, repeat=len(tree.tests))
        if sum(a != b for a, b in zip(tree.ops, ops, strict=True)) <= 2 and matches(ops)
    ]
    if len(solutions) != 1:
        raise InvalidExamples(
            "Expected a unique repair of one or two comparisons. Add boundary cases."
        )
    target = BranchTarget(checks, source, tree, solutions[0])
    require(security_review(load_policy(root), checks.path, target.diff()).status == "APPROVED")
    return target
