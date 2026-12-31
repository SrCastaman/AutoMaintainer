"""Verify a non-editable installation against the trusted release tree."""

import json
import sys
import sysconfig
import tomllib
from importlib.metadata import distribution, version
from pathlib import Path


def verify(root: Path) -> dict[str, str | int]:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf8"))["project"]
    dist = distribution("automaintainer")
    if dist.version != project["version"] or dist.metadata["License-Expression"] != "Apache-2.0":
        raise ValueError("Unexpected release metadata")
    files = {f.as_posix(): Path(f.locate()) for f in dist.files or []}
    license_path = f"automaintainer-{dist.version}.dist-info/licenses/LICENSE"
    if files[license_path].read_bytes() != (root / "LICENSE").read_bytes():
        raise ValueError("License mismatch")
    scripts = {ep.name: ep.value for ep in dist.entry_points if ep.group == "console_scripts"}
    if scripts != project["scripts"]:
        raise ValueError("Console entry points differ")
    packages = Path(sysconfig.get_path("purelib")).resolve()
    modules = sorted((root / "src" / "automaintainer").rglob("*.py"))
    if not modules:
        raise ValueError("Missing source tree")
    for source in modules:
        installed = files.get(source.relative_to(root / "src").as_posix())
        if (
            not installed
            or not installed.resolve().is_relative_to(packages)
            or installed.read_bytes() != source.read_bytes()
        ):
            raise ValueError(f"Missing or different installed module: {source.name}")
    pins = (root / "requirements-core.lock").read_text(encoding="utf8").splitlines()
    for line in pins:
        name, expected = line.split("==")
        if version(name) != expected:
            raise ValueError(f"Version mismatch: {name}")
    return {
        "version": dist.version,
        "python": sys.version.split()[0],
        "modules": len(modules),
        "pins": len(pins),
        "license": "Apache-2.0",
    }


if __name__ == "__main__":
    print(json.dumps(verify(Path(__file__).resolve().parents[1]), indent=2))
