"""Run local Qwen on the phase 37 fixtures plus one composite expression."""

import argparse
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from audit_scope import CASES, SOURCE, TABLE

from automaintainer.domain import Issue
from automaintainer.proposals import propose
from automaintainer.pytest_cases import extract
from automaintainer.workflow import Store

COMPOSITE = (
    SOURCE.replace("days > minimum", "days + minimum"),
    TABLE.replace(
        "(30, 30, True), (29, 30, False), (31, 30, True), (0, 0, True), (7, 5, True)",
        "(30, 30, 90), (29, 30, 88), (31, 30, 92), (0, 0, 0), (7, 5, 19)",
    ),
    "Incorrect calculation in eligibility.py. The eligible function should return twice days plus minimum.",
)


def trial(name: str, case: tuple[str, str, str], isolated: bool = False) -> dict[str, Any]:
    source, table, body = case
    with TemporaryDirectory() as directory:
        root = Path(directory) / "repo"
        root.mkdir()
        files = {"eligibility.py": source, "test_eligibility.py": table}
        for path, text in files.items():
            (root / path).write_bytes(text.encode())
        with closing(Store(root.parent / "trial.sqlite")) as store:
            result = propose(
                root,
                Issue(title="Eligibility", body=body),
                store,
                checks=extract(root, "test_eligibility.py", aliases=True),
                expression=True,
                run_isolated=isolated,
            )
        assert all((root / path).read_bytes() == text.encode() for path, text in files.items())
        return {
            "case": name,
            **({"pytest_report": result["pytest_report"]} if isolated else {}),
            **{
                k: result[k]
                for k in (
                    "model",
                    "status",
                    "validation",
                    "replacement",
                    "cases",
                    "baseline_failures",
                    "publication_allowed",
                    "diff",
                )
            },
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-isolated", action="store_true")
    args = parser.parse_args()
    cases = {key: CASES[key] for key in ("threshold", "import", "alias", "intermediate")}
    print(
        json.dumps(
            [trial(k, v, args.run_isolated) for k, v in {**cases, "composite": COMPOSITE}.items()],
            indent=2,
        )
    )
