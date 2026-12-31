import runpy

import pytest


def test_phase37_offline_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AM_MAX_LEVEL", "2")
    monkeypatch.delenv("AM_POLICY_SHA256", raising=False)
    rows = runpy.run_path("scripts/audit_scope.py")["audit"]()
    assert {r["case"]: (r["plan"], r["scope"]) for r in rows} == {
        "threshold": ("COMPLETED", "SUPPORTED"),
        "import": ("COMPLETED", "SOURCE_UNSUPPORTED"),
        "alias": ("COMPLETED", "TEST_FORMAT_UNSUPPORTED"),
        "intermediate": ("COMPLETED", "SOURCE_UNSUPPORTED"),
        "spanish": ("NEEDS_CLARIFICATION", "STOPPED_AT_TRIAGE"),
        "sensitive": ("WAITING_FOR_APPROVAL", "STOPPED_AT_TRIAGE"),
    }
    assert all(r["primary"] == "eligibility.py" for r in rows[:4])
    assert all("model" not in r for r in rows)
