"""Offline release checks against synthetic inventories and analysis summaries."""

import json
import runpy
from pathlib import Path

import pytest
import yaml

checks = runpy.run_path("scripts/security_checks.py")


def test_workflows():
    workflow = yaml.safe_load(Path(".github/workflows/security.yml").read_text())
    assert workflow["permissions"] == {"contents": "read"}
    for job in workflow["jobs"].values():
        for step in job["steps"]:
            if "uses" in step:
                ref = step["uses"].split("@")[1]
                assert len(ref) == 40 and int(ref, 16) > 0
    updates = yaml.safe_load(Path(".github/dependabot.yml").read_text())["updates"]
    assert {(item["package-ecosystem"], item["directory"]) for item in updates} == {
        ("pip", "/"),
        ("github-actions", "/"),
        ("npm", "/dashboard"),
    }
    assert checks["pins"](Path("."))


def test_inventory(tmp_path: Path):
    for filename in ["requirements.lock", "requirements-core.lock"]:
        (tmp_path / filename).write_text("foo_bar==1.0\n")
    (tmp_path / "dashboard").mkdir()
    (tmp_path / "dashboard/package-lock.json").write_text(
        json.dumps({"packages": {"node_modules/@a/b": {"version": "1.0"}}})
    )
    for name, pkg in [("python", "foo-bar"), ("npm", "@a/b")]:
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"bomFormat": "CycloneDX", "components": [{"name": pkg, "version": "1.0"}]})
        )
    checks["inventories"](tmp_path, tmp_path)
    (tmp_path / "npm.json").write_text('{"bomFormat":"CycloneDX","components":[]}')
    with pytest.raises(ValueError, match="inventory differs"):
        checks["inventories"](tmp_path, tmp_path)
    (tmp_path / "requirements.lock").write_text("other==2\n")
    with pytest.raises(ValueError, match="diverged"):
        checks["pins"](tmp_path)


@pytest.mark.parametrize(
    "severity,level,blocked",
    [
        ("6.9", "warning", False),
        ("7", "warning", True),
        ("3", "error", True),
        ("nan", "warning", True),
    ],
)
def test_codeql(tmp_path: Path, severity: str, level: str, blocked: bool):
    with pytest.raises(ValueError, match="Missing"):
        checks["codeql"](tmp_path)
    driver = {
        "name": "CodeQL",
        "rules": [{"id": "sample", "properties": {"security-severity": severity}}],
    }
    report = {
        "runs": [{"tool": {"driver": driver}, "results": [{"ruleId": "sample", "level": level}]}]
    }
    (tmp_path / "test.sarif").write_text(json.dumps(report))
    if blocked:
        with pytest.raises(ValueError):
            checks["codeql"](tmp_path)
    else:
        checks["codeql"](tmp_path)
