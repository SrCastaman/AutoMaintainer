"""Fixed, trusted calculator fixture only. Never run arbitrary repository files."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from typing import Literal

from .domain import ExecutionState, Model
from .patches import Change, Preview, preview, rewrite
from .policy import load_policy, security_review
from .research import read

BASE = "def subtract(left: int, right: int) -> int:\n    return left + right\n"
FIX = BASE.replace("left + right", "left - right")
PARTIAL = BASE.replace("left + right", "abs(left - right)")
CONSTANT = BASE.replace("left + right", "3")
CASES = ((5, 2, 3), (5, 0, 5), (2, 5, -3), (0, 0, 0))
RUNNER = """
import json
import calculator
print(json.dumps([calculator.subtract(a,b) for a,b,_ in CASES]))
"""


class Result(Model):
    status: Literal["PASS", "FAIL", "TIMEOUT", "INFRA_ERROR"]
    actual: list[int] = []
    failures: list[str] = []


class Attempt(Model):
    patch: Preview
    result: Result
    regressions: list[str]


class Report(Model):
    status: Literal[
        "VERIFIED", "CODE_FAILED", "INFRA_ERROR", "TIMEOUT", "BASELINE_MISMATCH", "REJECTED"
    ]
    baseline: Result
    attempts: list[Attempt] = []
    publication_allowed: Literal[False] = False


def check(source: str) -> Result:
    if source not in (BASE, FIX, PARTIAL, CONSTANT):
        raise ValueError("Untrusted program")
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    try:
        with TemporaryDirectory(prefix="am-qa-") as directory:
            cwd = Path(directory)
            (cwd / "calculator.py").write_bytes(source.encode())
            program = "import sys; sys.path.append('.'); CASES=" + repr(CASES) + "\n" + RUNNER
            proc = subprocess.run(
                [sys.executable, "-I", "-S", "-B", "-c", program],
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=5,
                check=True,
            )
            data = json.loads(proc.stdout)
            if (
                not isinstance(data, list)
                or len(data) != len(CASES)
                or any(type(n) is not int for n in data)
            ):
                raise ValueError
    except subprocess.TimeoutExpired:
        return Result(status="TIMEOUT")
    except (OSError, ValueError, subprocess.CalledProcessError):
        return Result(status="INFRA_ERROR")
    failures = [
        f"subtract({a}, {b}) expected {expected}, got {value}"
        for (a, b, expected), value in zip(CASES, data, strict=True)
        if expected != value
    ]
    return Result(status="FAIL" if failures else "PASS", actual=data, failures=failures)


def verify(run: ExecutionState, first: Change | None = None, limit: int = 2) -> Report:
    if (
        not 1 <= limit <= 2
        or run.status != "COMPLETED"
        or not run.repository
        or not run.plan
        or run.plan.files[0] != "calculator.py"
    ):
        raise ValueError("Expected completed calculator plan")
    root = run.repository.root
    policy = load_policy(root)
    if policy.autonomy_level != 2 or security_review(policy, "calculator.py").status != "APPROVED":
        raise ValueError("Testing not authorized")
    if Path(gettempdir()).resolve().is_relative_to(root.resolve()):
        raise ValueError("Temporary directory must be outside target")
    if read(root, Path("calculator.py"), 64000).replace("\r\n", "\n") != BASE:
        raise ValueError("Expected exact trusted sample")
    baseline = check(BASE)
    report = Report(status="BASELINE_MISMATCH", baseline=baseline)
    if baseline.status in ("TIMEOUT", "INFRA_ERROR"):
        report.status = baseline.status
        return report
    if baseline.actual != [7, 5, 7, 0]:
        return report
    change = first
    for _ in range(limit):
        try:
            patch = preview(run, "calculator.py", change, expected_source=BASE)
            source = rewrite(BASE, patch.change)
            result = check(source)
        except ValueError:
            report.status = "REJECTED"
            break
        except subprocess.TimeoutExpired:
            report.status = "TIMEOUT"
            break
        except (OSError, subprocess.SubprocessError):
            report.status = "INFRA_ERROR"
            break
        regressions = [
            f"subtract({a}, {b})"
            for i, (a, b, expected) in enumerate(CASES)
            if result.actual and baseline.actual[i] == expected != result.actual[i]
        ]
        report.attempts.append(Attempt(patch=patch, result=result, regressions=regressions))
        if result.status in ("TIMEOUT", "INFRA_ERROR"):
            report.status = result.status
            break
        if result.status == "PASS" and not regressions:
            report.status = "VERIFIED"
            break
        report.status = "CODE_FAILED"
        # A reversed pair distinguishes an absolute difference from signed subtraction.
        if source not in (PARTIAL, CONSTANT) or result.actual[2] != 3:
            break
        change = Change(path="calculator.py", before="left + right", after="left - right")
    return report
