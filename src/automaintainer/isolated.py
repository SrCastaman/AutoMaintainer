"""Opt-in pytest replay for validated expression pairs, never a host fallback."""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import uuid
import zipfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from typing import Any

from .expressions import Expression
from .operators import require
from .patches import rewrite
from .qa import IMAGE
from .research import sources

# Only this constant is a command argument. Source and tests enter through stdin.
RUNNER = """
import io,json,os,sys,zipfile,contextlib,pathlib
os.chdir('/tmp')
with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as bundle:
    bundle.extractall()
sys.path.insert(0,'/tmp/tools')
import pytest
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD']='1'
name,source,test=json.loads(pathlib.Path('payload.json').read_text())
assert name not in sys.modules and name not in sys.stdlib_module_names
pathlib.Path(name+'.py').write_text(source)
pathlib.Path('test_selected.py').write_text(test)
sys.path.append('/tmp')
class Results:
    def __init__(self):
        self.rows=[]
    def pytest_runtest_logreport(self,report):
        if report.when=='call':
            self.rows.append(report.outcome)
        elif not report.passed:
            self.rows.append('error')
plugin=Results()
with open(os.devnull,'w') as sink, contextlib.redirect_stdout(sink):
    status=pytest.main(['-q','--assert=plain','--noconftest','-p','no:cacheprovider',
                        '--import-mode=importlib','test_selected.py'],plugins=[plugin])
assert status in (0,1) and status==int('failed' in plugin.rows)
assert sys.modules[name].__file__=='/tmp/'+name+'.py'
print(json.dumps({'pytest':pytest.__version__,'rows':plugin.rows}))
"""


def payload(name: str, source: str, test: str) -> bytes:
    # Copy only installed pure-Python test tooling, never the checkout or env files.
    lib = Path(sysconfig.get_path("purelib"))
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(lib / "py.py", "tools/py.py")
        for package in ("pytest", "_pytest", "pluggy", "iniconfig", "packaging", "pygments"):
            directory = lib / package
            if not (directory / "__init__.py").is_file():
                raise OSError("Install locked pytest dependencies first")
            for file in sorted(directory.rglob("*.py")):
                bundle.write(file, "tools/" + file.relative_to(lib).as_posix())
        bundle.writestr("payload.json", json.dumps([name, source, test]))
    return output.getvalue()


def docker(data: bytes, root: Path) -> bytes:
    env = {
        k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP") if k in os.environ
    }
    with TemporaryDirectory(prefix="am-pytest-") as directory:
        engine = shutil.which("docker")
        if (
            not engine
            or not Path(engine).is_absolute()
            or Path(engine).resolve().is_relative_to(root.resolve())
            or (os.name == "nt" and Path(engine).suffix.lower() != ".exe")
        ):
            raise OSError("Docker unavailable")
        name = "am-qa-" + uuid.uuid4().hex
        prefix = [engine, "--config", directory]
        cmd = [
            *prefix,
            "run",
            "--rm",
            "-i",
            "--name",
            name,
            "--pull=never",
            "--network=none",
            "--read-only",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=48m,mode=1777",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65534:65534",
            "--pids-limit=16",
            "--memory=256m",
            "--memory-swap=256m",
            "--cpus=0.5",
            "--log-driver=none",
            "--entrypoint=/usr/local/bin/python",
            IMAGE,
            "-I",
            "-S",
            "-B",
            "-c",
            RUNNER,
        ]
        try:
            return subprocess.run(
                cmd,
                cwd=directory,
                env=env,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=True,
            ).stdout
        except subprocess.SubprocessError:
            with suppress(OSError, subprocess.SubprocessError):
                subprocess.run(
                    [*prefix, "rm", "-f", name],
                    cwd=directory,
                    env=env,
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
            raise


def replay(
    root: Path, target: Expression, cancelled: Callable[[], bool], *, diagnostic: bool = False
) -> dict[str, Any]:
    require(os.getenv("AM_QA_RUNTIME", "local") in ("local", "docker"))
    checks = target.checks
    require(not Path(gettempdir()).resolve().is_relative_to(root.resolve()))
    name = checks.path.removeprefix("src/").removesuffix(".py")
    require(name.isidentifier() and name not in sys.stdlib_module_names and name != "conftest")
    test = next(
        (s for p, s in sources(root, 250000, python_only=True) if p.as_posix() == checks.test_file),
        "",
    )
    require(bool(test) and hashlib.sha256(test.encode()).hexdigest() == checks.test_digest)
    require(not re.search(r"coding[:=]", "\n".join(test.splitlines()[:2])))
    expected = target.outcomes(target.original)
    candidate = target.outcomes(target.solution)
    require(("failed" in candidate) == diagnostic)
    updated = (
        target.source
        if diagnostic and target.original == target.solution
        else rewrite(target.source, target.change(diagnostic=diagnostic))
    )
    require("failed" in expected)
    result: dict[str, Any] = {"image": IMAGE}
    for stage, source, rows in (
        ("baseline", target.source, expected),
        ("candidate", updated, candidate),
    ):
        require(not cancelled())
        report = json.loads(docker(payload(name, source, test), root))
        require(isinstance(report, dict) and report.get("rows") == rows)
        version = report.get("pytest")
        require(isinstance(version, str) and bool(re.fullmatch(r"[0-9.]{3,30}", version)))
        require(result.setdefault("pytest", version) == version)
        result[stage] = rows
    return result
