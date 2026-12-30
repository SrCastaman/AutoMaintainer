"""Validate CI inventories and summarize CodeQL without logging source or secrets."""

import json
import math
import re
import sys
from pathlib import Path


def package(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(root: Path) -> set[tuple[str, str]]:
    locked = (root / "requirements.lock").read_text(encoding="utf8")
    if locked != (root / "requirements-core.lock").read_text(encoding="utf8"):
        raise ValueError("Python locks diverged")
    result = set()
    for line in locked.splitlines():
        if not re.fullmatch(r"[a-zA-Z0-9._-]+==[a-zA-Z0-9.+!-]+", line):
            raise ValueError("Expected exact public package pins")
        name, version = line.split("==")
        result.add((package(name), version))
    if not result or len({n for n, _ in result}) != len(locked.splitlines()):
        raise ValueError("Empty or duplicated Python pins")
    return result


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def inventories(root: Path, folder: Path) -> None:
    packages = load(root / "dashboard/package-lock.json")["packages"]
    npm = {
        (key.rsplit("node_modules/", 1)[-1], row["version"]) for key, row in packages.items() if key
    }
    for ecosystem, expected in [("python", pins(root)), ("npm", npm)]:
        data = load(folder / f"{ecosystem}.json")
        actual = {
            (package(c["name"]) if ecosystem == "python" else c["name"], c["version"])
            for c in data["components"]
        }
        if not expected or data["bomFormat"] != "CycloneDX" or actual != expected:
            raise ValueError(f"{ecosystem} inventory differs from lock")
        print(f"{ecosystem} inventory matches {len(expected)} distinct package versions")


def codeql(folder: Path) -> None:
    runs = [run for report in folder.glob("*.sarif") for run in load(report)["runs"]]
    if not runs:
        raise ValueError("Missing CodeQL analysis")
    blocking = total = 0
    for run in runs:
        driver = run["tool"]["driver"]
        if "CodeQL" not in driver["name"]:
            raise ValueError("Unexpected analyzer")
        rules = {
            rule["id"]: rule
            for component in [driver, *run["tool"].get("extensions", [])]
            for rule in component.get("rules", [])
        }
        for result in run["results"]:
            total += 1
            print("CodeQL rule", re.sub(r"[^a-zA-Z0-9._/-]", "_", result["ruleId"])[:120])
            rule = rules[result["ruleId"]]
            severity = float(rule.get("properties", {}).get("security-severity", 0))
            if not math.isfinite(severity) or not 0 <= severity <= 10:
                raise ValueError("Invalid security severity")
            level = result.get("level", rule.get("defaultConfiguration", {}).get("level"))
            blocking += int(severity >= 7 or level == "error")
    print(f"CodeQL findings {total}, blocking {blocking}")
    if blocking:
        raise ValueError("Review high severity or error findings")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["pins"]:
            pins(Path.cwd())
        case ["inventory", folder]:
            inventories(Path.cwd(), Path(folder))
        case ["codeql", folder]:
            codeql(Path(folder))
        case _:
            raise SystemExit("Expected pins, inventory DIR or codeql DIR")
