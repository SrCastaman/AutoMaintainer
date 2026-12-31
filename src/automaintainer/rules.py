"""Verify a single operator edit in two comparisons joined by and/or."""

import ast
from dataclasses import dataclass
from pathlib import Path

from pydantic import Field, StrictBool

from .domain import Issue, Model
from .operators import OPS, FunctionSpec, Integer, InvalidExamples, checked_source, require
from .patches import Change, canonical, parse, rewrite
from .policy import load_policy, security_review

COMPARISONS = ("<", "<=", ">", ">=", "==", "!=")


class RuleCase(Model):
    inputs: tuple[Integer, ...] = Field(min_length=3, max_length=4)
    expected: StrictBool | Integer


class RuleChecks(FunctionSpec):
    test_file: str
    test_digest: str
    cases: list[RuleCase] = Field(min_length=4, max_length=24)


@dataclass(frozen=True)
class Expression:
    params: tuple[str, ...]
    words: tuple[str, ...]

    def render(self) -> str:
        return " ".join(self.words)

    def candidates(self) -> dict[str, "Expression"]:
        choices = {}
        for index, options in ((1, COMPARISONS), (3, ("and", "or")), (5, COMPARISONS)):
            for symbol in options:
                if symbol != self.words[index]:
                    words = (*self.words[:index], symbol, *self.words[index + 1 :])
                    candidate = Expression(self.params, words)
                    choices[candidate.render()] = candidate
        return choices

    def result(self, values: tuple[int, ...]) -> bool:
        bindings = dict(zip(self.params, values, strict=True))

        def operand(word: str) -> int:
            return bindings[word] if word in bindings else int(word)

        a, first, b, join, c, second, d = self.words
        left = bool(OPS[first](operand(a), operand(b)))
        right = bool(OPS[second](operand(c), operand(d)))
        return left and right if join == "and" else left or right


def rule_shape(source: str, name: str) -> Expression:
    tree = parse(source)
    body = tree.body[1:] if ast.get_docstring(tree) is not None else tree.body
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        raise InvalidExamples("Expected a single rule function.")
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
            or args.kwonlyargs
            or args.posonlyargs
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
    require(f.returns is None or isinstance(f.returns, ast.Name) and f.returns.id == "bool")
    statements = f.body[1:] if ast.get_docstring(f) is not None else f.body
    if (
        len(statements) != 1
        or not isinstance(statements[0], ast.Return)
        or not isinstance(statements[0].value, ast.BoolOp)
    ):
        raise InvalidExamples("Expected two comparisons joined by and/or.")
    expr = statements[0].value
    require(len(expr.values) == 2)
    for part in expr.values:
        if not isinstance(part, ast.Compare) or len(part.ops) != 1:
            raise InvalidExamples("Expected two simple comparisons.")
        for node in (part.left, part.comparators[0]):
            require(
                isinstance(node, ast.Name)
                and node.id in params
                or isinstance(node, ast.Constant)
                and type(node.value) is int
                and 0 <= node.value <= 1000000
            )
    text = ast.get_source_segment(source, expr)
    if not text or len(text) > 160 or source.count(text) != 1:
        raise InvalidExamples("Expected one unique rule.")
    words = tuple(text.split(" "))
    require(
        len(words) == 7
        and words[1] in COMPARISONS
        and words[3] in ("and", "or")
        and words[5] in COMPARISONS
    )
    require(
        set(params) <= set(words[::2])
        and all(word in params or word.isdecimal() for word in words[::2])
    )
    return Expression(params, words)


@dataclass(frozen=True)
class Rule:
    checks: RuleChecks
    source: str
    expression: Expression
    solution: str

    @property
    def original(self) -> str:
        return self.expression.render()

    @property
    def examples(self) -> list[RuleCase]:
        return self.checks.cases

    def failures(self, choice: str) -> int:
        expr = self.expression if choice == self.original else self.expression.candidates()[choice]
        return sum(expr.result(c.inputs) != c.expected for c in self.examples)

    def change(self, choice: str) -> Change:
        require(choice in self.expression.candidates())
        return Change(path=self.checks.path, before=self.original, after=choice)

    def diff(self) -> str:
        return canonical(
            self.checks.path, self.source, rewrite(self.source, self.change(self.solution))
        )


def inspect_rule(root: Path, issue: Issue, checks: RuleChecks) -> Rule:
    source = checked_source(root, issue, checks)
    expr = rule_shape(source, checks.function)
    cases = checks.cases
    require(all(type(c.expected) is bool for c in cases))
    require(all(len(c.inputs) == len(expr.params) for c in cases))
    require(len({c.inputs for c in cases}) == len(cases) and len({c.expected for c in cases}) == 2)
    if all(expr.result(c.inputs) == c.expected for c in cases):
        raise InvalidExamples("The original rule already passes every example.")
    solutions = [
        s
        for s, e in expr.candidates().items()
        if all(e.result(c.inputs) == c.expected for c in cases)
    ]
    if len(solutions) != 1:
        raise InvalidExamples(
            "Expected one unique operator change. Check boundary and mixed cases."
        )
    target = Rule(checks, source, expr, solutions[0])
    require(security_review(load_policy(root), checks.path, target.diff()).status == "APPROVED")
    return target
