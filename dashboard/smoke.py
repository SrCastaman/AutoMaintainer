import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

from automaintainer.ci_repair import job_issue
from automaintainer.domain import ExecutionState
from automaintainer.observability import repo_id
from automaintainer.proposals import stamp
from automaintainer.qa import BASE
from automaintainer.workflow import Store

with tempfile.TemporaryDirectory() as d:
    db = Path(d) / "ui.sqlite"
    hooks = Path(d) / "hooks.db"
    with closing(sqlite3.connect(hooks)) as con, con:
        con.executescript("""
        CREATE TABLE webhook_analysis(delivery,number,state,model,classification,decision,tokens,created);
        CREATE TABLE webhook_jobs(delivery,head,attempts,conclusion);
        INSERT INTO webhook_analysis VALUES('a',42,'COMPLETED','qwen2.5:7b','bug','investigate',123,1);
        INSERT INTO webhook_jobs VALUES('a',NULL,2,'Inspect the subtraction operator.');
        INSERT INTO webhook_analysis VALUES('b',43,'QUEUED',NULL,NULL,NULL,0,2);
        INSERT INTO webhook_jobs VALUES('b','abc',0,NULL);
        """)
    checkout = Path(d) / "checkout"
    (checkout / ".git").mkdir(parents=True)
    (checkout / ".git/HEAD").write_text("a" * 40)
    (checkout / "calculator.py").write_text(BASE)
    with closing(Store(hooks)) as store, store.db:
        store.db.execute("CREATE TABLE ci_jobs(job,head,state,proposal)")
        for job in (71, 72):
            proposal = ExecutionState(status="WAITING_FOR_APPROVAL")
            proposal.trace.repo_id = repo_id(checkout)
            proposal.trace.review = "APPROVED"
            proposal.trace.tests = ["FAIL", "PASS"]
            proposal.proposal_digest = stamp(checkout, job_issue(job), False)
            store.save(proposal)
            store.db.execute(
                "INSERT INTO ci_jobs VALUES(?,?,?,?)", (job, "a" * 40, proposal.status, proposal.id)
            )
    with closing(Store(db)) as store:
        for i, status in enumerate(["PLANNING", "WAITING_FOR_APPROVAL", "COMPLETED"]):
            r = ExecutionState(status=status)
            r.trace.repo_id = str(i) * 64
            r.trace.started_ns = i + 1
            r.trace.outcome = status
            if status == "WAITING_FOR_APPROVAL":
                r.proposal_digest = "a" * 64
                r.trace.files_changed = 2
                r.sandbox_proposal = True
            r.dashboard_diff = "<img src=x onerror=alert(1)>"
            store.save(r)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    cli = shutil.which("automaintainer")
    if not cli:
        raise RuntimeError("Activate the virtual environment first")
    proc = subprocess.Popen(
        [
            cli,
            "dashboard",
            "--ci-checkout",
            str(checkout),
            "--report",
            "reports/phase13-repeat/results.json",
            "--port",
            port,
        ],
        env=dict(os.environ, AM_DB=str(db), AM_WEBHOOK_DB=str(hooks)),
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
