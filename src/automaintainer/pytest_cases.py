"""Read a narrow pytest data table as examples without collection or execution."""

import ast
import hashlib
import re
from pathlib import Path

from .loops import LoopCase, LoopChecks
from .operators import Checks, Example, InvalidExamples, require
from .patches import parse
from .policy import load_policy, security_review
from .research import safe, sources
from .rules import RuleCase, RuleChecks
from .transforms import Pair, TransformChecks


class PytestChecks(Checks):
    test_file: str
    test_digest: str


def literal(node: ast.expr) -> int:
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and type(node.operand.value) is int
    ):
        return -int(node.operand.value)
    raise InvalidExamples("Expected literal integers and boolean or integer results.")


def data_literal(node: ast.expr) -> str | int | list[int]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.List):
        require(len(node.elts) <= 16)
        return [literal(item) for item in node.elts]
    return literal(node)


def annotation_supported(node: ast.expr | None, unary: bool) -> bool:
    if node is None:
        return True
    if isinstance(node, ast.Name):
        return node.id in (("str", "bool") if unary else ("int", "bool"))
    return (
        unary
        and isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Name)
        and node.value.id == "list"
        and isinstance(node.slice, ast.Name)
        and node.slice.id == "int"
    )


def table(
    tree: ast.Module,
    *,
    aliases: bool = False,
) -> tuple[str, str, list[Example] | list[Pair] | list[RuleCase] | list[LoopCase]]:
    body = tree.body[1:] if ast.get_docstring(tree) is not None else tree.body
    if (
        len(body) != 3
        or not isinstance(body[0], ast.Import)
        or ast.unparse(body[0]) != "import pytest"
    ):
        raise InvalidExamples(
            "Expected import pytest, one direct function import and one parametrized test."
        )
    target, test = body[1:]
    if (
        not isinstance(target, ast.ImportFrom)
        or not target.module
        or target.level
        or len(target.names) != 1
        or (target.names[0].asname and not aliases)
    ):
        raise InvalidExamples("Use from package.module import function.")
    name = target.names[0].name
    binding = target.names[0].asname or name
    if (
        not isinstance(test, ast.FunctionDef)
        or not test.name.startswith("test_")
        or len(test.decorator_list) != 1
    ):
        raise InvalidExamples("Expected one parametrized test function.")
    args = test.args
    params = [p.arg for p in args.args]
    require(
        2 <= len(params) <= 5
        and not test.type_params
        and all(
            annotation_supported(arg.annotation, len(params) == 2)
            or (
                len(params) == 3
                and i == 0
                and isinstance(arg.annotation, ast.Subscript)
                and annotation_supported(arg.annotation, True)
            )
            for i, arg in enumerate(args.args)
        )
        and (
            test.returns is None
            or isinstance(test.returns, ast.Constant)
            and test.returns.value is None
        )
        and binding not in params
        and binding not in ("pytest", test.name)
        and not (args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs or args.defaults)
    )
    decorator = test.decorator_list[0]
    if (
        not isinstance(decorator, ast.Call)
        or not isinstance(decorator.func, ast.Attribute)
        or decorator.func.attr != "parametrize"
        or not isinstance(decorator.func.value, ast.Attribute)
        or decorator.func.value.attr != "mark"
        or not isinstance(decorator.func.value.value, ast.Name)
        or decorator.func.value.value.id != "pytest"
        or decorator.keywords
        or len(decorator.args) != 2
    ):
        raise InvalidExamples("Use @pytest.mark.parametrize with literal names and rows.")
    names, rows = decorator.args
    if (
        not isinstance(names, ast.Constant)
        or not isinstance(names.value, str)
        or not isinstance(rows, (ast.List, ast.Tuple))
    ):
        raise InvalidExamples(
            "Use a comma-separated parameter string and a list of literal tuples."
        )
    require([part.strip() for part in names.value.split(",")] == params)
    if len(test.body) != 1 or not isinstance(test.body[0], ast.Assert) or test.body[0].msg:
        raise InvalidExamples("Expected one direct assertion.")
    assertion = test.body[0].test
    if (
        not isinstance(assertion, ast.Compare)
        or len(assertion.ops) != 1
        or not isinstance(assertion.ops[0], ast.Eq)
        or not isinstance(assertion.left, ast.Call)
    ):
        raise InvalidExamples("Use assert function(a, b) == expected.")
    call = assertion.left
    require(
        isinstance(call.func, ast.Name)
        and call.func.id == binding
        and not call.keywords
        and len(call.args) == len(params) - 1
    )
    require(
        all(
            isinstance(node, ast.Name) and node.id == param
            for node, param in zip([*call.args, assertion.comparators[0]], params, strict=True)
        )
    )
    if len(params) == 3 and any(
        isinstance(row, ast.Tuple) and row.elts and isinstance(row.elts[0], ast.List)
        for row in rows.elts
    ):
        loops = []
        for row in rows.elts:
            if (
                not isinstance(row, ast.Tuple)
                or len(row.elts) != 3
                or not isinstance(row.elts[0], ast.List)
            ):
                raise InvalidExamples(
                    "Expected a list, a threshold and an integer result in each row."
                )
            loops.append(
                LoopCase.model_validate(
                    {
                        "values": data_literal(row.elts[0]),
                        "threshold": literal(row.elts[1]),
                        "expected": literal(row.elts[2]),
                    }
                )
            )
        return target.module.replace(".", "/") + ".py", name, loops
    if len(params) == 3:
        require(not isinstance(args.args[0].annotation, ast.Subscript))
    if len(params) in (4, 5):
        rules = []
        for row in rows.elts:
            if not isinstance(row, ast.Tuple) or len(row.elts) != len(params):
                raise InvalidExamples(
                    "Expected three or four integers and a boolean or integer result."
                )
            rules.append(
                RuleCase.model_validate(
                    {
                        "inputs": [literal(item) for item in row.elts[:-1]],
                        "expected": literal(row.elts[-1]),
                    }
                )
            )
        return target.module.replace(".", "/") + ".py", name, rules
    if len(params) == 2:
        pairs = []
        for row in rows.elts:
            if not isinstance(row, ast.Tuple) or len(row.elts) != 2:
                raise InvalidExamples("Expected literal input and result pairs.")
            pairs.append(
                Pair.model_validate(
                    {"value": data_literal(row.elts[0]), "expected": data_literal(row.elts[1])}
                )
            )
        return target.module.replace(".", "/") + ".py", name, pairs
    cases = []
    for row in rows.elts:
        if not isinstance(row, ast.Tuple) or len(row.elts) != 3:
            raise InvalidExamples("Each test row must be an input, input, expected tuple.")
        cases.append(
            Example.model_validate(
                dict(zip(("a", "b", "expected"), map(literal, row.elts), strict=True))
            )
        )
    return target.module.replace(".", "/") + ".py", name, cases


def extract(
    root: Path, test_file: str, *, aliases: bool = False
) -> PytestChecks | TransformChecks | RuleChecks | LoopChecks:
    require(
        safe(root)
        and len(test_file) <= 180
        and bool(re.fullmatch(r"(?:[a-zA-Z0-9_-]+/)*test_[a-zA-Z0-9_]+\.py", test_file))
    )
    policy = load_policy(root)
    require(policy.autonomy_level == 2 and security_review(policy, test_file).status == "APPROVED")
    files = {p.as_posix(): s for p, s in sources(root, 250000, python_only=True)}
    source = files.get(test_file, "")
    require(
        bool(source)
        and "\ufffd" not in source
        and (source.isascii() or not re.search(r"coding[:=]", "\n".join(source.splitlines()[:2])))
        and all(ch.isprintable() or ch in "\n\r\t" for ch in source)
        and len(source) <= 32768
        and security_review(policy, test_file, source).status == "APPROVED"
    )
    module, function, cases = table(parse(source), aliases=aliases)
    require(source.isascii() or bool(cases and isinstance(cases[0], Pair)))
    matches = [p for p in (module, "src/" + module) if p in files]
    if len(matches) != 1:
        raise InvalidExamples("Expected one source module at the project root or under src/.")
    model: type[LoopChecks] | type[TransformChecks] | type[RuleChecks] | type[PytestChecks] = (
        PytestChecks
    )
    if cases and isinstance(cases[0], Pair):
        model = TransformChecks
    elif cases and isinstance(cases[0], RuleCase):
        model = RuleChecks
    elif cases and isinstance(cases[0], LoopCase):
        model = LoopChecks
    return model.model_validate(
        {
            "path": matches[0],
            "function": function,
            "cases": cases,
            "test_file": test_file,
            "test_digest": hashlib.sha256(source.encode()).hexdigest(),
        }
    )
