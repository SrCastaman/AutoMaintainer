"""Independent deterministic review for the trusted arithmetic benchmark."""

import re

from .domain import ExecutionState, Model
from .patches import BENCHMARK, canonical, rewrite
from .policy import Decision, Policy, security_review
from .qa import BASE, FIX, Report


class Review(Model):
    execution_id: str
    code: Decision
    security: Decision
    decision: Decision
    qa: Report


def code_review(state: ExecutionState, report: Report) -> Decision:
    reject = Decision(status="REJECTED", reason="Inconsistent plan, QA or final diff")
    if (
        state.status != "COMPLETED"
        or not state.plan
        or not state.plan.files
        or state.plan.files[0] != "calculator.py"
        or not state.analysis
        or state.analysis.classification != "bug"
        or state.analysis.decision != "investigate"
        or not state.plan.steps
        or state.plan.steps[0] != BENCHMARK
        or report.status != "VERIFIED"
        or report.baseline.status != "FAIL"
        or report.baseline.actual != [7, 5, 7, 0]
        or not 1 <= len(report.attempts) <= 2
    ):
        return reject
    last = report.attempts[-1]
    patch = last.patch
    if (
        patch.execution_id != state.id
        or patch.branch != "automaintainer/" + state.id
        or patch.change.path != "calculator.py"
        or last.regressions
        or last.result.failures
        or last.result.status != "PASS"
        or last.result.actual != [3, 5, -3, 0]
    ):
        return reject
    try:
        if rewrite(BASE, patch.change) != FIX:
            return reject
    except ValueError:
        return reject
    header = r"diff --git a/calculator\.py b/calculator\.py\nindex [0-9a-f]{7,64}\.\.[0-9a-f]{7,64} 100644\n"
    if not re.fullmatch(header + re.escape(canonical("calculator.py", BASE, FIX)), patch.diff):
        return reject
    return Decision(
        status="APPROVED", reason="Minimal subtraction fix and all four checks verified"
    )


def review(state: ExecutionState, report: Report, policy: Policy) -> Review:
    code = code_review(state, report)
    security = Decision(status="REJECTED", reason="No authorized final patch")
    if policy.autonomy_level == 2 and report.attempts:
        patch = report.attempts[-1].patch
        security = security_review(policy, patch.change.path, patch.diff)
    decision = code if code.status == "REJECTED" or security.status == "APPROVED" else security
    return Review(execution_id=state.id, code=code, security=security, decision=decision, qa=report)
