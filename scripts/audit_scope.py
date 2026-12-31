"""Reproduce the phase 37 boundary probes without running any target code."""

import argparse
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from automaintainer.domain import Issue
from automaintainer.proposals import collect, propose
from automaintainer.pytest_cases import extract
from automaintainer.workflow import Store, execute

SOURCE = "def eligible(days, minimum):\n    return days > minimum\n"
TABLE = """import pytest
from eligibility import eligible

@pytest.mark.parametrize("days, minimum, expected", [
    (30, 30, True), (29, 30, False), (31, 30, True), (0, 0, True), (7, 5, True)
])
def test_eligible(days, minimum, expected):
    assert eligible(days, minimum) == expected
"""
EN = "Incorrect comparison in eligibility.py. The eligible function should return true when days is greater than or equal to minimum."
ES = "En eligibility.py la función eligible falla si los días son iguales al mínimo y debería aceptarlos."
CASES = {
    "threshold": (SOURCE, TABLE, EN),
    "import": ("from __future__ import annotations\n" + SOURCE, TABLE, EN),
    "alias": (
        SOURCE,
        TABLE.replace("import eligible", "import eligible as allowed").replace(
            "assert eligible", "assert allowed"
        ),
        EN,
    ),
    "intermediate": (
        SOURCE.replace("return days > minimum", "result = days > minimum\n    return result"),
        TABLE,
        EN,
    ),
    "spanish": (SOURCE, TABLE, ES),
    "sensitive": (SOURCE, TABLE, EN + " Requires production access."),
}


def probe(name: str, base: Path, live: bool) -> dict[str, Any]:
    source, tests, body = CASES[name]
    root = base / name
    root.mkdir()
    files = {root / "eligibility.py": source, root / "test_eligibility.py": tests}
    for path, text in files.items():
        path.write_bytes(text.encode())
    issue = Issue(title="Eligibility", body=body)
    result: dict[str, Any] = {"case": name, "proposal": "NOT_REQUESTED"}
    with closing(Store(base / (name + ".sqlite"))) as store:
        state = execute(issue, store, root)
        result.update(
            plan=state.status,
            provider=state.provider,
            primary=state.plan.files[0] if state.plan else None,
        )
        if state.status != "COMPLETED":
            result["scope"] = "STOPPED_AT_TRIAGE"
        else:
            try:
                checks = extract(root, "test_eligibility.py")
            except ValueError:
                result["scope"] = "TEST_FORMAT_UNSUPPORTED"
            else:
                try:
                    collect(root, issue, checks)
                except ValueError:
                    result["scope"] = "SOURCE_UNSUPPORTED"
                else:
                    result["scope"] = "SUPPORTED"
                    if live:
                        record = propose(root, issue, store, checks=checks)
                        result.update(
                            proposal=record["status"],
                            model=record["model"],
                            cases=record["cases"],
                            original_failures=record["baseline_failures"],
                            diff=record["diff"],
                            publication_allowed=record["publication_allowed"],
                        )
    if set(root.iterdir()) != set(files) or any(
        p.read_bytes() != s.encode() for p, s in files.items()
    ):
        raise RuntimeError("Probe changed its input")
    return result


def audit(live: bool = False) -> list[dict[str, Any]]:
    with TemporaryDirectory(prefix="am-audit-") as directory:
        return [probe(name, Path(directory), live) for name in CASES]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--ollama", action="store_true", help="Request local proposals for supported cases"
    )
    print(json.dumps(audit(parser.parse_args().ollama), indent=2))
