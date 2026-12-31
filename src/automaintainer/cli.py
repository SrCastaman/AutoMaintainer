import json
import os
import subprocess
from contextlib import closing
from pathlib import Path
from time import time_ns

import httpx
import typer

from .domain import ExecutionState, Issue
from .observability import export, record, summary
from .ollama import Ollama, Settings
from .patches import Change, preview
from .policy import Decision, Policy, load_policy, security_review
from .pull_review import Snapshot, inspect_pr
from .qa import Report, verify
from .rehearsal import LocalSession, Trigger
from .review import review
from .workflow import Store, execute

app = typer.Typer(pretty_exceptions_enable=False)


@app.command()
def dashboard(
    ci_checkout: Path | None = typer.Option(
        None,
        exists=True,
        file_okay=False,
        resolve_path=True,
        help="Enable local decisions for verified Sandbox CI proposals.",
    ),
    port: int = typer.Option(8765, min=1024, max=65535),
    report: Path | None = typer.Option(None, exists=True, dir_okay=False),
) -> None:
    """Serve the optional local monitor from a built checkout."""
    import secrets

    import uvicorn

    from .dashboard import create_app

    assets = Path(__file__).resolve().parents[2] / "dashboard" / "dist"
    if not (assets / "index.html").is_file():
        raise typer.BadParameter(
            "Build dashboard first with npm ci and npm run build in dashboard/"
        )
    db = Path(os.getenv("AM_DB", str(Path.home() / ".automaintainer.sqlite"))).resolve()
    try:
        password = secrets.token_hex(24)
        env_path = os.getenv("AM_WEBHOOK_DB")
        hooks = (
            Path(env_path)
            if env_path
            else (
                Path(os.environ["LOCALAPPDATA"]) / "AutoMaintainer" / "sandbox-app" / "sandbox.db"
                if "LOCALAPPDATA" in os.environ
                else None
            )
        )
        monitor = create_app(db, assets, report, port, password, hooks, ci_checkout)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
        raise typer.BadParameter("Invalid dashboard report or CI checkout") from None
    typer.echo(f"Dashboard user am | Password {password}", err=True)
    uvicorn.run(monitor, host="127.0.0.1", port=port, proxy_headers=False, access_log=False)


@app.command()
def benchmark(
    output: Path = typer.Option(...),
    dataset: Path = Path("benchmarks/tasks.json"),
    model: str = "qwen2.5:7b",
    repeats: int = typer.Option(2, min=1, max=10),
    rate: float = typer.Option(0, min=0),
) -> None:
    """Run controlled local Ollama experiments in a new output directory."""
    from .benchmark import run_trials
    from .reporting import reports

    try:
        run_trials(dataset, output, model, repeats)
        typer.echo(json.dumps(reports(output, rate), indent=2))
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        raise typer.BadParameter(str(error)) from None


def finish(
    state: ExecutionState, root: Path, stage: str, start: int, outcome: str, diff: str = ""
) -> None:
    record(state, stage, start, outcome)
    if diff:
        if os.getenv("AM_STORE_DIFFS") == "1":
            state.dashboard_diff = diff[:32000]
        state.trace.files_changed = 1
        state.trace.lines_changed = sum(
            line.startswith(("+", "-")) for line in diff[diff.index("@@") :].splitlines()
        )
    if outcome not in {"VERIFIED", "APPROVED", "PREVIEW", "REHEARSED"}:
        state.trace.failure = state.trace.failure or outcome
    with closing(database(root)) as store:
        store.save(state)


def checked(state: ExecutionState, root: Path, proposal: Path | None, attempts: int) -> Report:
    start = time_ns()
    try:
        report = verify(state, load_change(proposal), attempts)
    except (ValueError, OSError) as exc:
        finish(state, root, "QA", start, type(exc).__name__)
        raise
    state.trace.tests = [report.baseline.status, *[a.result.status for a in report.attempts]]
    finish(
        state,
        root,
        "QA",
        start,
        report.status,
        report.attempts[-1].patch.diff if report.attempts else "",
    )
    return report


def authorize(repo: Path, level: int, path: str | None = None) -> Policy:
    try:
        policy = load_policy(repo)
    except (ValueError, OSError):
        raise typer.BadParameter(
            "Invalid or untrusted .automaintainer.yml or AM_MAX_LEVEL"
        ) from None
    gate = Decision(status="REJECTED", reason="Autonomy level too low")
    if policy.autonomy_level >= level:
        if path is None:
            return policy
        gate = security_review(policy, path)
        if gate.status == "REJECTED" and level == 1:
            raise typer.BadParameter("Patch rejected by path policy")
        if gate.status == "APPROVED":
            return policy
    typer.echo(gate.model_dump_json(indent=2))
    raise typer.Exit(1)


def database(root: Path | None = None) -> Store:
    path = Path(os.getenv("AM_DB", str(Path.home() / ".automaintainer.sqlite"))).resolve()
    if root is not None:
        target = root.resolve()
        for suffix in ("", "-journal", "-wal", "-shm"):
            candidate = Path(str(path) + suffix)
            if candidate.resolve().is_relative_to(target) or (
                candidate.exists() and candidate.stat().st_nlink > 1
            ):
                raise typer.BadParameter("Use an unlinked AM_DB outside the target repository")
    return Store(path)


def run(
    issue: Path,
    root: Path | None,
    limit: int,
    emit: bool = True,
    *,
    offline: bool = False,
    hybrid: bool = False,
) -> ExecutionState:
    try:
        with issue.open("rb") as stream:
            content = stream.read(limit + 1)
        if len(content) > limit:
            raise ValueError
        request = Issue.model_validate_json(content)
    except (OSError, ValueError):
        raise typer.BadParameter("Invalid issue JSON, size or schema") from None
    state = ExecutionState()
    with closing(database(root)) as store:
        typer.echo(state.id, err=True)
        model = None if offline else os.getenv("AM_OLLAMA_MODEL")
        provider = None
        if model:
            try:
                provider = Ollama(
                    Settings.model_validate(
                        {
                            "model": model,
                            "timeout": os.getenv("AM_TIMEOUT", "90"),
                            "rate_per_million": os.getenv("AM_RATE_PER_MILLION", "0"),
                        }
                    )
                )
            except ValueError:
                raise typer.BadParameter("Invalid model, timeout or token rate") from None
            state.model_name = model
        result = execute(request, store, root, provider, state=state, hybrid=hybrid)
    if emit or result.status != "COMPLETED":
        typer.echo(result.model_dump_json(indent=2))
    if result.status in ("FAILED", "TIMEOUT"):
        raise typer.Exit(1)
    return result


def proposal_input(path: Path) -> Issue:
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError
    return Issue.model_validate_json(raw)


@app.command()
def propose(
    repo: Path = typer.Option(...),
    issue: Path | None = None,
    checks: Path | None = None,
    pytest_file: str | None = typer.Option(
        None, help="Repository-relative pytest file with one literal parameter table."
    ),
    expression: bool = typer.Option(
        False, "--expression", help="Generate a local expression from binary pytest examples."
    ),
    retry: bool = typer.Option(
        False,
        "--retry",
        help="Allow one correction after Docker tests of a structurally valid but failing expression.",
    ),
    run_isolated: bool = typer.Option(
        False,
        "--run-isolated",
        help="Authorize Docker execution of the selected pytest table on original and proposed expressions.",
    ),
    sandbox_issue: int | None = typer.Option(None, min=1),
) -> None:
    """Ask local Qwen for a tested Python proposal. No target writes."""
    from . import proposals
    from .operators import InvalidExamples, load_checks
    from .pytest_cases import extract

    if retry and not run_isolated:
        raise typer.BadParameter("--retry requires --run-isolated")
    if run_isolated and not expression:
        raise typer.BadParameter("--run-isolated requires --expression")
    if expression and not pytest_file:
        raise typer.BadParameter("--expression requires --pytest-file")
    if pytest_file is not None and (not pytest_file or checks or not issue):
        raise typer.BadParameter("--pytest-file requires --issue and excludes --checks")
    authorize(repo, 2, None if checks or pytest_file else "calculator.py")
    if checks and not issue:
        raise typer.BadParameter("--checks requires a local --issue")
    if (issue is None) == (sandbox_issue is None):
        raise typer.BadParameter("Choose --issue or --sandbox-issue")
    try:
        request = (
            proposal_input(issue) if issue else proposals.sandbox_issue(repo, sandbox_issue or 0)
        )
        with closing(database(repo)) as store:
            result = proposals.propose(
                repo,
                request,
                store,
                sandbox_issue is not None,
                expression=expression,
                run_isolated=run_isolated,
                retry=retry,
                checks=extract(repo, pytest_file, aliases=expression)
                if pytest_file
                else load_checks(checks)
                if checks
                else None,
            )
    except InvalidExamples as error:
        raise typer.BadParameter(str(error)) from None
    except (
        subprocess.SubprocessError,
        ValueError,
        TypeError,
        KeyError,
        OSError,
        httpx.HTTPError,
        IndexError,
        AttributeError,
    ):
        raise typer.BadParameter(
            "Isolated proposal not verified. Check the examples, local Qwen, Docker, the pinned image and pytest dependencies."
            if run_isolated
            else "No verified proposal. Check the issue, file, examples, policy and local Qwen."
        ) from None
    typer.echo(json.dumps(result, indent=2))
    if expression:
        typer.echo(
            "Include --replacement with the exact quoted expression when approving.", err=True
        )
    typer.echo(
        "Human decision required. Use decide with this ID, --repo and --approve or --reject. Repeat --issue and any --checks or --pytest-file for local approval.",
        err=True,
    )


@app.command()
def decide(
    key: str,
    repo: Path = typer.Option(...),
    approve: bool = typer.Option(False),
    reject: bool = typer.Option(False),
    publish: bool = typer.Option(
        False, "--publish", help="After approval, request a Sandbox draft using AM_SANDBOX_TOKEN."
    ),
    issue: Path | None = None,
    checks: Path | None = None,
    pytest_file: str | None = typer.Option(
        None, help="Repository-relative pytest file with one literal parameter table."
    ),
    replacement: str | None = None,
) -> None:
    """Record one local decision. Publication requires a separate explicit flag."""
    from . import proposals
    from .operators import load_checks
    from .pytest_cases import extract

    if replacement is not None and (not pytest_file or not approve):
        raise typer.BadParameter("--replacement requires --pytest-file and --approve")
    if pytest_file is not None and (not pytest_file or checks or not issue or publish):
        raise typer.BadParameter(
            "--pytest-file requires a local issue and excludes --checks and publication"
        )
    if publish and (not approve or reject or issue or checks):
        raise typer.BadParameter("--publish requires --approve on a live Sandbox proposal")
    if approve == reject:
        raise typer.BadParameter("Choose exactly one of --approve and --reject")
    try:
        with closing(database(repo)) as store:
            status = proposals.decide(
                repo,
                key,
                store,
                approve,
                proposal_input(issue) if issue else None,
                extract(repo, pytest_file, aliases=replacement is not None)
                if pytest_file
                else load_checks(checks)
                if checks
                else None,
                replacement=replacement,
            )
    except (
        subprocess.SubprocessError,
        ValueError,
        TypeError,
        KeyError,
        OSError,
        httpx.HTTPError,
        IndexError,
        AttributeError,
    ):
        raise typer.BadParameter(
            "Missing, stale, unauthorized or already decided proposal"
        ) from None
    if publish:
        typer.echo("Local approval recorded. Checking Sandbox draft.", err=True)
        sandbox_draft(key, repo, True)
        return
    typer.echo(json.dumps({"status": status, "publication_allowed": False}))


@app.command()
def sandbox_inbox(db: Path = typer.Option(..., exists=True, dir_okay=False)) -> None:
    """List recent Sandbox CI deliveries and local proposal IDs, without starting analysis."""
    import sqlite3

    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT job,head,state AS processing_result,proposal FROM ci_jobs ORDER BY rowid DESC LIMIT 20"
            ).fetchall()
    except sqlite3.Error:
        raise typer.BadParameter("No readable CI queue in this database.") from None
    typer.echo(json.dumps([dict(row) for row in rows], indent=2))


@app.command()
def sandbox_repair(repo: Path = typer.Option(...)) -> None:
    """Inspect one checked-out Sandbox revision and propose a local fix for a verified CI failure."""
    from .ci_repair import repair

    try:
        with closing(database(repo)) as store:
            result = repair(repo, store)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OSError,
        IndexError,
        httpx.HTTPError,
        subprocess.SubprocessError,
    ):
        raise typer.BadParameter(
            "No verified CI repair. Check the revision, GitHub job and quota, policy and local Qwen."
        ) from None
    typer.echo(json.dumps(result, indent=2))
    if result["status"] == "WAITING_FOR_APPROVAL":
        typer.echo(
            "Human decision required. Save the issue object as JSON for local decide --issue. Publication disabled.",
            err=True,
        )
    elif result["ci"] != "PASSED":
        raise typer.Exit(1)


@app.command()
def sandbox_ci(head: str) -> None:
    """Check the Sandbox arithmetic job at a full commit SHA without credentials."""
    from .audit_draft import sandbox_ci

    try:
        result = sandbox_ci(head)
    except (ValueError, KeyError, TypeError, AttributeError, httpx.HTTPError):
        raise typer.BadParameter(
            "Cannot verify this Sandbox commit. Check the SHA and public API quota."
        ) from None
    typer.echo(json.dumps(result, indent=2))
    if result["ci"] != "PASSED" or result["arithmetic"] != "PASSED":
        raise typer.Exit(1)


@app.command()
def sandbox_audit(
    receipt: Path,
    ci: bool = typer.Option(
        False, "--ci", help="Require successful public checks and no reported conflicts."
    ),
) -> None:
    """Compare the public Sandbox draft with a trusted phase 25 report."""
    from .audit_draft import audit

    try:
        result = audit(json.loads(receipt.read_bytes())["creation"], ci=ci)
    except (ValueError, KeyError, TypeError, OSError, AttributeError, httpx.HTTPError):
        raise typer.BadParameter(
            "Audit unavailable. Check the report, GitHub access and API quota."
        ) from None
    typer.echo(json.dumps(result, indent=2))
    if result["status"] != "MATCH" or (ci and not result.get("review_checks_passed")):
        raise typer.Exit(1)


@app.command()
def sandbox_draft(
    key: str,
    repo: Path = typer.Option(...),
    publish: bool = typer.Option(
        False, "--publish", help="Create a branch and draft in the designated Sandbox only."
    ),
) -> None:
    """Check an approved live calculator proposal. Read-only unless --publish is supplied."""
    from .drafts import draft

    try:
        with closing(database(repo)) as store:
            result = draft(repo, store, key, publish)
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        AttributeError,
        IndexError,
        httpx.HTTPError,
        subprocess.SubprocessError,
    ):
        raise typer.BadParameter(
            "Draft not confirmed. Check the approval, source, AM_SANDBOX_TOKEN and remote state. Inspect Sandbox branches and PRs before retrying."
        ) from None
    typer.echo(json.dumps(result, indent=2))


@app.command()
def sandbox_check(
    repo: Path = typer.Option(...),
    issue: int | None = typer.Option(None, min=1),
    pull: int | None = typer.Option(None, min=1),
) -> None:
    """Verify public Sandbox samples and optionally read an open issue or PR. GET only."""
    from .sandbox import check

    authorize(repo, 1)
    try:
        with closing(database(repo)) as store:
            result = check(repo, store, issue, pull)
    except httpx.HTTPStatusError as error:
        raise typer.BadParameter(f"GitHub returned HTTP {error.response.status_code}") from None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, httpx.HTTPError):
        raise typer.BadParameter(
            "Check GitHub availability and the Sandbox main checkout and inputs"
        ) from None
    typer.echo(json.dumps(result, indent=2))


@app.command()
def pr_review(snapshot: Path = typer.Option(...)) -> None:
    """Review a saved PR snapshot without executing or posting anything."""
    try:
        with snapshot.open("rb") as stream:
            data = stream.read(1048577)
        if len(data) > 1048576:
            raise ValueError
        result = inspect_pr(Snapshot.model_validate_json(data))
    except (ValueError, OSError):
        raise typer.BadParameter("Invalid PR snapshot") from None
    typer.echo(result.model_dump_json(indent=2))


@app.command()
def rehearse(
    issue: Path = typer.Option(...),
    repo: Path = typer.Option(...),
    trigger: Path = typer.Option(...),
    update_existing: bool = False,
    proposal: Path | None = None,
    attempts: int = typer.Option(2, min=1, max=2),
) -> None:
    """Rehearse a publication in a temporary local mirror only."""
    authorize(repo, 2, "calculator.py")
    try:
        with trigger.open("rb") as stream:
            data = stream.read(4097)
        if len(data) > 4096:
            raise ValueError
        command = Trigger.model_validate_json(data)
        command.authorize()
        state = run(issue, repo, 65536, emit=False, offline=True)
        state.trace.issue_number = command.issue
        if state.status != "COMPLETED":
            raise typer.Exit(1)
        report = checked(state, repo, proposal, attempts)
        if report.status != "VERIFIED":
            typer.echo(report.model_dump_json(indent=2))
            raise typer.Exit(1)
        start = time_ns()
        try:
            with LocalSession() as session:
                if update_existing:
                    session.seed_review_branch()
                draft = session.simulate(command, state, report, update_existing=update_existing)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            finish(state, repo, "REHEARSAL", start, type(error).__name__)
            raise
        finish(state, repo, "REHEARSAL", start, "REHEARSED")
        typer.echo(draft.model_dump_json(indent=2))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        raise typer.BadParameter(f"Local rehearsal rejected ({type(error).__name__})") from None


@app.command()
def review_patch(
    issue: Path = typer.Option(...),
    repo: Path = typer.Option(...),
    proposal: Path | None = None,
    attempts: int = typer.Option(2, min=1, max=2),
) -> None:
    """Run trusted QA and review the final diff without publishing."""
    authorize(repo, 2, "calculator.py")
    state = run(issue, repo, 65536, emit=False)
    if state.status != "COMPLETED":
        raise typer.Exit(1)
    try:
        report = checked(state, repo, proposal, attempts)
        start = time_ns()
        try:
            result = review(state, report, authorize(repo, 2, "calculator.py"))
        except (typer.Exit, typer.BadParameter, ValueError, OSError):
            finish(state, repo, "REVIEW", start, "REJECTED")
            raise
        state.trace.review = result.decision.status
        if result.decision.status == "APPROVED":
            state.trace.solution = "Use signed subtraction and test both operand orders."
        finish(state, repo, "REVIEW", start, result.decision.status)
    except (ValueError, OSError):
        raise typer.BadParameter("Invalid review input") from None
    typer.echo(result.model_dump_json(indent=2))
    if result.decision.status != "APPROVED":
        raise typer.Exit(1)


@app.command()
def qa(
    issue: Path = typer.Option(...),
    repo: Path = typer.Option(...),
    proposal: Path | None = None,
    attempts: int = typer.Option(2, min=1, max=2),
) -> None:
    """Run fixed checks on trusted calculator variants only."""
    authorize(repo, 2, "calculator.py")
    state = run(issue, repo, 65536, emit=False)
    if state.status != "COMPLETED":
        raise typer.Exit(1)
    try:
        report = checked(state, repo, proposal, attempts)
    except (ValueError, OSError):
        raise typer.BadParameter("Expected trusted calculator fixture and valid proposal") from None
    typer.echo(report.model_dump_json(indent=2))
    if report.status != "VERIFIED":
        raise typer.Exit(1)


def load_change(proposal: Path | None) -> Change | None:
    if not proposal:
        return None
    with proposal.open("rb") as stream:
        data = stream.read(16385)
    if len(data) > 16384:
        raise ValueError("Oversized proposal")
    return Change.model_validate_json(data)


@app.command()
def patch(
    issue: Path = typer.Option(...),
    repo: Path = typer.Option(...),
    allow: str = typer.Option(...),
    proposal: Path | None = None,
) -> None:
    """Preview a single authorized edit in a disposable Git branch."""
    authorize(repo, 1, allow)
    state = run(issue, repo, 65536, emit=False)
    if state.status != "COMPLETED":
        raise typer.Exit(1)
    start = time_ns()
    try:
        result = preview(state, allow, load_change(proposal))
        finish(state, repo, "DEVELOPER", start, "PREVIEW", result.diff)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        finish(state, repo, "DEVELOPER", start, type(error).__name__)
        raise typer.BadParameter(
            f"Patch rejected ({type(error).__name__}). Check proposal, allowed path and Git."
        ) from None
    typer.echo(result.model_dump_json(indent=2))


@app.command()
def analyze(
    issue: Path = typer.Option(...),
    max_bytes: int = typer.Option(65536, min=1, max=1000000),
) -> None:
    run(issue, None, max_bytes)


@app.command()
def plan(
    issue: Path = typer.Option(...),
    repo: Path = typer.Option(...),
    hybrid: bool = False,
    max_bytes: int = typer.Option(65536, min=1, max=1000000),
) -> None:
    authorize(repo, 1)
    run(issue, repo, max_bytes, hybrid=hybrid)


@app.command()
def retrieve(
    repo: Path = typer.Option(...),
    query: str = typer.Option(...),
    mode: str = "hybrid",
    kind: str | None = None,
) -> None:
    """Synchronize the Python index and rank matching symbols."""
    import json

    from .retrieval import Index, cache_path
    from .screening import unsafe_context

    authorize(repo, 1)
    if (
        mode not in {"lexical", "semantic", "hybrid"}
        or kind not in {None, "function", "class"}
        or not query.strip()
        or unsafe_context(query)
    ):
        raise typer.BadParameter(
            "Choose a safe query, lexical, semantic or hybrid and optionally function or class"
        )
    try:
        index = Index(repo, cache_path())
        stats = index.sync(lexical_only=mode == "lexical")
        hits = index.search(query, mode, kind)
    except (OSError, ValueError, RuntimeError) as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(json.dumps({"index": stats, "hits": [h.model_dump() for h in hits]}, indent=2))


@app.command()
def evaluate(repo: Path = typer.Option(...), cases: Path = typer.Option(...)) -> None:
    """Compare file and symbol retrieval on labeled queries."""
    import json

    from .retrieval import Index, cache_path, evaluate_cases

    authorize(repo, 1)
    try:
        index = Index(repo, cache_path())
        index.sync()
        typer.echo(json.dumps(evaluate_cases(index, cases), indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        raise typer.BadParameter(str(error)) from None


@app.command()
def history(repo: Path | None = None, limit: int = typer.Option(10, min=1, max=500)) -> None:
    """Inspect recent local traces without issue text."""
    with closing(database(repo)) as store:
        typer.echo(json.dumps([summary(item) for item in store.recent(repo, limit)], indent=2))


@app.command()
def accept(key: str, repo: Path = typer.Option(...)) -> None:
    """Remember an approved local review without granting permissions."""
    with closing(database(repo)) as store:
        try:
            store.accept(key, repo)
        except (KeyError, ValueError):
            raise typer.BadParameter("Expected an approved review in this repository") from None
    typer.echo("Accepted locally")


@app.command()
def memory(repo: Path = typer.Option(...)) -> None:
    with closing(database(repo)) as store:
        typer.echo(json.dumps([summary(s) for s in store.recent(repo, 50, True)], indent=2))


@app.command()
def prune(
    days: int = typer.Option(30, min=1, max=36500, envvar="AM_RETENTION_DAYS"), apply: bool = False
) -> None:
    """Preview retention cleanup. Pass --apply to delete expired runs and associated memories."""
    with closing(database()) as store:
        typer.echo(json.dumps({"expired": store.prune(days, apply), "applied": apply}))


@app.command()
def export_trace(key: str) -> None:
    """Explicitly send a metadata-only trace to the configured Langfuse endpoint."""
    try:
        with closing(database()) as store:
            export(store.get(key))
    except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
        raise typer.BadParameter(
            "Export failed. Check execution and Langfuse configuration. Local trace retained."
        ) from None
    typer.echo("Trace exported")


@app.command()
def status(key: str) -> None:
    try:
        with closing(database()) as store:
            typer.echo(store.get(key).model_dump_json(indent=2))
    except KeyError:
        raise typer.BadParameter("Unknown execution") from None


@app.command()
def cancel(key: str) -> None:
    try:
        with closing(database()) as store:
            store.cancel(key)
    except KeyError:
        raise typer.BadParameter("Unknown execution") from None
    typer.echo("Cancellation requested")
