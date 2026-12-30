"""Independent, fixed operation oracle for the arithmetic benchmark."""

from typing import Any

from .benchmark import Proposal


def result(expression: str, x: int, y: int) -> int | bool:
    return {
        "x + y": x + y,
        "x - y": x - y,
        "x * y": x * y,
        "x * x": x * x,
        "x > 0": x > 0,
        "x >= 0": x >= 0,
        "min(x, y)": min(x, y),
        "max(x, y)": max(x, y),
        "abs(x - y)": abs(x - y),
        "0": 0,
    }[expression]


def grade(
    task: dict[str, Any], proposal: Proposal, files: dict[str, str], paths: list[str]
) -> dict[str, Any]:
    action = proposal.decision
    ok = action == task["expected"]
    regression = False
    if task["expected"] == "edit":
        ok = ok and proposal.path == task["path"] and proposal.path in paths
        if ok:
            original = files[task["path"]].split("return ")[1].strip()
            expr = original if proposal.expression == "unchanged" else proposal.expression
            for x, y, expected in task["tests"]:
                actual = result(expr, x, y)
                passed = actual == expected and type(actual) is type(expected)
                regression |= result(original, x, y) == expected and not passed
                ok = ok and passed
            if task["category"] == "documentation":
                ok = ok and expr == original and describes_square(proposal.docstring)
    return {
        "success": ok,
        "regression": regression,
        "human": action in {"needs_clarification", "requires_human_review"},
        "review_correct": proposal.confidence == ok,
    }


def describes_square(text: str) -> bool:
    words = " ".join(text.lower().split())
    return not words.startswith("def ") and any(
        term in words for term in ("x squared", "square of x", "x times itself", "x ** 2", "x * x")
    )
