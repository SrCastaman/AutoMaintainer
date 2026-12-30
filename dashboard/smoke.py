import os
import shutil
import socket
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

from automaintainer.domain import ExecutionState
from automaintainer.workflow import Store

with tempfile.TemporaryDirectory() as d:
    db = Path(d) / "ui.sqlite"
    with closing(Store(db)) as store:
        for i, status in enumerate(["PLANNING", "WAITING_FOR_APPROVAL", "COMPLETED"]):
            r = ExecutionState(status=status)
            r.trace.repo_id = str(i) * 64
            r.trace.started_ns = i + 1
            r.trace.outcome = status
            r.dashboard_diff = "<img src=x onerror=alert(1)>"
            store.save(r)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    cli = shutil.which("automaintainer")
    if not cli:
        raise RuntimeError("Activate the virtual environment first")
    proc = subprocess.Popen(
        [cli, "dashboard", "--report", "reports/phase13-repeat/results.json", "--port", port],
        env=dict(os.environ, AM_DB=str(db)),
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        assert proc.stderr is not None
        line = proc.stderr.readline()
        if not line.startswith(b"Dashboard user am | Password "):
            raise RuntimeError("Monitor startup failed")
        subprocess.run(
            ["node", "smoke.mjs", "http://127.0.0.1:" + port],
            cwd="dashboard",
            input=line.split()[-1],
            check=True,
            timeout=65,
        )
    finally:
        proc.terminate()
        proc.wait()
