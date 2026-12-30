"""Fixed, trusted calculator fixture only. Never run arbitrary repository files."""

import json
import os
import re
import shutil
import subprocess
import sys
from contextlib import suppress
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
IMAGE = "docker.io/library/python@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0"


def _run_fixture(source: str, cwd: Path, env: dict[str, str]) -> bytes:
    if source not in (BASE, FIX, PARTIAL, CONSTANT):
        raise ValueError("Untrusted program")
    runtime = os.getenv("AM_QA_RUNTIME", "local")
    program = (
        "import json\n"
        + source
        + "\nCASES="
        + repr(CASES)
        + "\nprint(json.dumps([subtract(a,b) for a,b,_ in CASES]))"
    )
    if runtime == "local":
        command = [sys.executable, "-I", "-S", "-B", "-c", program]
    elif runtime == "docker":
        engine = shutil.which("docker")
        if not engine or not Path(engine).is_absolute():
            raise OSError("Docker unavailable")
        env["PATH"] = os.environ.get("PATH", "")
        cid = cwd / "cid"
        command = [
            engine,
            "--config",
            str(cwd),
            "run",
            "--pull=never",
            "--rm",
            "--cidfile",
            str(cid),
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65534:65534",
            "--pids-limit=16",
            "--memory=128m",
            "--memory-swap=128m",
            "--cpus=0.5",
            "--entrypoint=/usr/local/bin/python",
            IMAGE,
            "-I",
            "-S",
            "-B",
            "-c",
            program,
        ]
    else:
        raise ValueError("QA runtime disabled or unknown")
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=5 if runtime == "local" else 15,
            check=True,
        ).stdout
    except subprocess.TimeoutExpired:
        if runtime == "docker" and cid.is_file():
            identifier = cid.read_text(encoding="ascii").strip()
            if re.fullmatch("[0-9a-f]{64}", identifier):
                with suppress(OSError, subprocess.SubprocessError):
                    subprocess.run(
                        [command[0], "--config", str(cwd), "rm", "-f", identifier],
                        cwd=cwd,
                        env=env,
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        timeout=5,
                        check=False,
                    )
        raise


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
            data = json.loads(_run_fixture(source, cwd, env))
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
