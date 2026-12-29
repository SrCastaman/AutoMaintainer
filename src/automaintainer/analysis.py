import re

from .domain import AnalysisResult, Issue, Provider


def sensitive(issue: Issue) -> bool:
    return bool(
        re.search(
            r"auth|credential|secret|password|permission|production|drop table|delete|deploy|payment|private key",
            issue.text,
            re.IGNORECASE,
        )
    )


class FakeProvider:
    def analyze(self, issue: Issue) -> AnalysisResult:
        text = issue.text.lower()
        impossible = any(
            x in text for x in ("zero latency", "impossible", "perpetual motion", "100% uptime")
        )
        bug = bool(re.search(r"incorrect|wrong|bug|crash|fails|error|instead|should return", text))
        feature = bool(re.search(r"\b(add|implement|support|introduce|create)\b", text))
        unclear = not (bug or feature) or len(issue.body.split()) < 4
        reason = "Concrete change described"
        decision = "investigate"
        if impossible:
            decision, reason = "reject", "Unachievable guarantee"
        elif unclear:
            decision, reason = "needs_clarification", "Behavior is underspecified"
        expected = issue.body.split("should ")[-1]
        return AnalysisResult.model_validate(
            {
                "classification": "bug" if bug else "feature" if feature else "unknown",
                "summary": issue.title,
                "requirements": [issue.body],
                "acceptance_criteria": [expected] if decision == "investigate" else [],
                "missing_information": ["Expected behavior and reproduction steps"]
                if decision == "needs_clarification"
                else [],
                "complexity": "low" if bug else "medium",
                "risk": "low",
                "decision": decision,
                "confidence": 0.4 if unclear else 0.8,
                "reasoning_summary": reason,
            }
        )


def analyst(issue: Issue, provider: Provider) -> AnalysisResult:
    if sensitive(issue):
        return (
            FakeProvider()
            .analyze(issue)
            .model_copy(
                update={
                    "decision": "requires_human_review",
                    "risk": "high",
                    "reasoning_summary": "Sensitive operation requires approval",
                }
            )
        )
    return provider.analyze(issue)
