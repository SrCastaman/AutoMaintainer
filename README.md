# AutoMaintainer

Licensed under the [Apache License 2.0](LICENSE). Third-party components retain their own terms.

Local issue triage, planning and isolated patch previews for trusted samples. [v0.1.0](https://github.com/SrCastaman/AutoMaintainer/releases/tag/v0.1.0) is the first prerelease. Publication is off by default. Phase 25 permits explicitly requested drafts for the fixed Sandbox calculator only.

## 0.1.0 preview status

The [release rehearsal](docs/release-notes.md) covers a non-editable Python installation and the separate source dashboard. See the [local evidence and remaining checks](reports/phase42/validation.json). Download the source ZIP for the guide, examples and dashboard. The wheel contains the CLI. Automatic merging remains disabled.

## Continuous security

See the [audit thresholds, CycloneDX inventories and response guide](SECURITY.md#continuous-security). The weekly schedule and Dependabot take effect on the default branch.

## Quick start

Use a fresh checkout with Git and Python 3.14 on Windows. The core demo needs no credentials, Node, Ollama or target execution. In PowerShell from the project root run

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-core.lock
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python scripts/demo.py
```

To plan one issue directly, run `.\.venv\Scripts\automaintainer plan --issue examples/issues/bug.json --repo examples/sample_repository`. This writes a snapshot to your regular AM_DB.

On Windows, double-click **Demo.cmd** in the project folder after installation. The script resolves its sample paths relative to the checkout, so you can also invoke it from another working directory. For an offline walkthrough without Python, open [the interactive guide](arquitectura.html#demo).

The [demo](scripts/demo.py) checks five [example issues](examples/issues) with a fresh temporary database and deterministic provider. Expect clarification for the ambiguous request, rejection for zero latency, a human review stop for authentication, and completed plans for the feature and bug. IDs and timings vary. Run `.\.venv\Scripts\automaintainer --help` for commands. Activate the environment with `.\.venv\Scripts\Activate.ps1` before using unqualified commands.

[Architecture](docs/architecture.md) · [Spanish interactive guide](arquitectura.html) · [Configuration](docs/configuration.md) · [Security](SECURITY.md) · [Dependency inventory](docs/dependencies.md) · [Contributing](CONTRIBUTING.md) · [Release notes](docs/release-notes.md)

[![Actual local dashboard after running the example issues](docs/monitor.png)](docs/monitor.png)

See the [human review stop](docs/approval.png). To regenerate both screenshots after building the dashboard, install Microsoft Edge and run `python scripts/demo.py --screenshots` in the activated environment. This overwrites the two PNG files. The benchmark table uses the saved second batch. The demo does not run inference.

Planning rejects a database inside the target before opening SQLite. Use a dedicated external path for AM_DB. Saved analyses and plans can include the full issue title and body, and model output can repeat comments or reproduction details. These records persist in plaintext until pruned or removed. Keep secrets out of issues and protect both the database and JSON output.

## Optional local dashboard

From an editable checkout with the Python environment activated and Node installed (tested with Node 26.15), run the following from the project root.

```powershell
npm.cmd --prefix dashboard ci
npm.cmd --prefix dashboard run build
automaintainer dashboard --report reports/phase13-repeat/results.json
```

Open http://127.0.0.1:8765/ and sign in as `am` with the random password printed to the launching terminal. Stop with Ctrl+C. Restarting rotates the password. Stop earlier dashboard processes before upgrading. Omit --report for execution data alone. The React and TypeScript client polls FastAPI every five seconds. The repository filter uses hashed identifiers from the latest 100 snapshots in AM_DB. Active means last known graph state, including potentially interrupted runs. Cancellation requests take effect at graph checkpoints and cannot interrupt a model call or subsequent QA. Approval requests are read-only. Missing actual costs differ from estimated benchmark costs.

Use on a trusted single-user machine only. Keep the terminal private. HTTP Basic authentication protects both the interface and API but provides no transport encryption. Never forward its port. Use an operator-controlled database outside target repositories. Setting AM_STORE_DIFFS=1 for preview or QA retains up to 32,000 characters in new standard snapshots. Masking is heuristic and may leave private code or secrets. Strict redaction omits diffs. Changing settings does not erase existing snapshots. Apply the existing retention command to prune old records.

Optional Windows Edge check after building with the environment activated: `python dashboard/smoke.py`. It uses temporary synthetic records and a separate local server.

## Controlled maintenance benchmark

[Phase 16 SQLite results](reports/phase16/report.html) reproduced the previous success counts across 80 trials. End-to-end median latency increased in every mode, including the single mode without retrieval. Hybrid went from 802 to 3,464 ms. These runs do not isolate the cause. A separate local check of the five sample queries repeated three times on a warm five-symbol index measured 34 ms median hybrid search time including query embedding.

Generating new results uses [local retrieval](#python-retrieval-opt-in) and Ollama.

From the project root, start Ollama with qwen2.5:7b and all-minilm already installed. Use only the bundled, trusted dataset. The command creates a new directory and refuses to overwrite an existing one.

```powershell
$out = "reports/run-" + (Get-Date -Format yyyyMMdd-HHmmss)
.\.venv\Scripts\automaintainer benchmark --output $out --repeats 2
```

See [tasks and snapshot](benchmarks/tasks.json), [first report](reports/phase13/report.html) and [repeat report](reports/phase13-repeat/report.html). Each directory includes trials.jsonl (original observations), trials.csv, results.json and report.html. The first run completed all 80 observations before a Windows Chroma file lock interrupted temporary cleanup. Its report was reconstructed from the log. Explicit client closure fixed cleanup in the second run.

Each seed (42 onwards) shuffles ten tasks across four modes. Single sends all seven files to one model. Staged workflows use the deterministic analyst, a lexical, semantic or hybrid researcher returning up to three files, then the same model for eligible edits. All modes apply the same sensitive-request gate. This isolates a bounded variation of the maintenance pipeline, not the complete production graph. Each task allows at most one chat request, 4096 context tokens, 160 generated tokens and temperature 0.1. The recorded Windows runs used Ollama qwen2.5:7b (845dbda0ea48) and all-minilm (1b226e2802db). Seeds do not guarantee identical outputs.

The grader checks target, supplied context and independent arithmetic cases using a fixed operation vocabulary. It never executes model code. Tests and expected answers are excluded from prompts. T7 additionally requires an explanation of squaring x. The initial rubric mistakenly accepted a placeholder signature containing square. Reports regrade the preserved raw logs consistently with the corrected wording check. Use results.json or CSV for corrected scores. The rubric is heuristic.

Success includes routing. Functional and regression rates use the seven edit tasks. Regression counts proposals breaking previously correct cases on the target. Human rate counts clarification or review. Review accuracy compares model confidence with the evaluator on scored chat responses only. Recall measures expected file presence in the top three for ranked tasks. Attempts count chat calls. Latency includes routing, retrieval, generation and grading but excludes index build and reporting. Token counts exclude embeddings and unreported usage. --rate sets an estimated price per million chat tokens (default zero, excluding electricity). Errors remain in the denominator. This small, repeated dataset does not establish general superiority or separate routing effects from retrieval.

## Local observability and repository memory

```powershell
$am = ".\.venv\Scripts\automaintainer.exe"
$repo = "examples/sample_repository"
$r = & $am review-patch --issue examples/issues/bug.json --repo $repo --proposal examples/partial.json | ConvertFrom-Json
& $am history --repo $repo --limit 5
& $am status $r.execution_id
# Optional owner decision after inspection
& $am accept $r.execution_id --repo $repo
& $am memory --repo $repo
& $am prune --days 30
```

SQLite records planning and follow-up stages of local issue commands. Use trace.outcome for the last operation and status for the graph. The optional JSON fields issue_number and pull_request_number identify local inputs. Durations use wall time. Changed-file counts refer to disposable patches. Lines count additions plus deletions. The first test result is the baseline. Token usage covers reported Ollama chat calls, excluding embeddings. Estimated cost uses AM_RATE_PER_MILLION. Actual cost stays null when unavailable.

Memory returns up to 50 explicitly accepted local reviews for the resolved repository path. It records a fixed lesson for the trusted benchmark. No permissions or automatic edits follow from acceptance. Use AM_REDACTION=strict to omit paths, free-form analysis, model name and plans from new snapshots. Standard mode masks common credential patterns heuristically. Neither mode filters CLI stdout or rewrites old rows.

Prune previews expired records by default. Only prune --apply deletes timestamped runs and linked memories older than AM_RETENTION_DAYS (default 30, overridden by --days). This is manual maintenance. Legacy undated records, webhook storage and vector indexes are separate.

Optional export-trace ID sends one trace to LANGFUSE_BASE_URL with LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY via OTLP/HTTP JSON. Use HTTPS or loopback. Only execution identifiers, stage names, outcomes, timings, token counts and estimated cost are sent. There is no automatic export. An unavailable endpoint leaves SQLite intact. Tested with mock transport only.

## Python retrieval (opt-in)

SQLite and NumPy are included in the standard installation. Lexical retrieval needs no embedding server. For semantic search install Ollama and run `ollama pull all-minilm` once. The embedding model is independent of AM_OLLAMA_MODEL. No remote embedding API is used.

```powershell
.\.venv\Scripts\automaintainer retrieve --repo examples/sample_repository --query "Compute the difference between numbers"
.\.venv\Scripts\automaintainer evaluate --repo examples/retrieval --cases examples/queries.json
.\.venv\Scripts\automaintainer plan --hybrid --issue examples/issues/bug.json --repo examples/sample_repository
```

Use --mode lexical for symbol matching without model calls, semantic for vector similarity or hybrid (retrieve default) for both. Filter with --kind function or --kind class. Normal planning remains lexical. Hybrid planning requires successful embedding calls. If the model is unavailable, rerun plan without --hybrid. All modes share the heuristic credential filter. Hybrid planning prioritizes hits scoring at least 0.12 then fills remaining slots from the original scan. The planner consumes paths and symbol names. Evidence includes line ranges and relevance, not generated explanations or raw code.

Each sync rescans at most 2,000 directories and 250,000 source bytes, skipping files over 64,000 bytes. It parses valid Python, with a 1,500-symbol cap. Only new or changed path/symbol/content keys need embeddings. Metadata updates cover line shifts, top-level imports and loose Git HEAD changes. Changed content is detected even without Git. Deleted or excluded chunks leave the active index. Embeddings use the symbol name and first 1,800 characters, subject to model truncation. Hybrid ranking combines 55% lexical overlap, 45% cosine similarity across all eligible symbols and a 0.03 boost for matching imported modules. Scores are ranking signals, not probabilities.

AM_INDEX selects a private external cache (default ~/.automaintainer-index). Each resolved root and model namespace gets its own vectors-v1-*.sqlite file. The first semantic sync rebuilds from source. Legacy Chroma files are neither loaded nor removed. Recreate older environments from the current lock to remove obsolete dependencies. Use a fresh cache when replacing the embedding model or reusing a directory for another project. Use one writer per cache. The scanner follows SECURITY.md exclusions, not full gitignore rules. Treat vectors, metadata and local Ollama inputs as sensitive. Never index untrusted or credential-bearing projects.

Evaluation expects JSON records with query and expected relative file path. Rank 0 means missing from the first eight hits. Hit@1, recall@3 and mean reciprocal rank use distinct paths. On the five bundled examples baseline and symbol lexical each scored 3/5 first hits, semantic and hybrid each scored 5/5. This tiny demonstration does not establish general superiority.

## Pull request review

```powershell
$pr = .\.venv\Scripts\automaintainer pr-review --snapshot examples/github/pr.json | ConvertFrom-Json
$pr.comments | Format-Table path,line,side,body
```

The CLI accepts a saved JSON snapshot up to 1 MiB. The signed webhook retrieves up to 100 changed files, checks head and base again after analysis and discards obsolete results. Larger PRs are rejected. SQLite stores review drafts once per PR number, base commit and head commit in the dedicated repository database. A new synchronize delivery can review a new head. This is cooperative cancellation, not background job termination.

The deterministic rules inspect added Python lines for bare except clauses and the sample subtraction error. They suggest regression coverage if no Python test additions are detected anywhere in the PR. This heuristic does not measure test coverage. Missing, malformed and oversized Python patches are listed in skipped. Inline comments are local JSON drafts only. There is no checkout or execution of PR code.

Append `--update-existing` to the rehearsal below to exercise an authorized fast-forward on a disposable pre-existing branch. Only the internal issue-7 fixture can receive the deterministic correction after policy, review, QA and stale-head checks. External snapshots and all webhook reviews remain read-only.

## Offline publication rehearsal

```powershell
$draft = .\.venv\Scripts\automaintainer rehearse --issue examples/issues/bug.json --repo examples/sample_repository --trigger examples/github/fix.json | ConvertFrom-Json
$draft.body
$draft.comments
```

The fixture represents a simulated collaborator (ID 33) issuing /agent fix on demo/sample. The file is test input, never a credential. The live webhook still denies write commands. Level 2 and dry-run mode are required. The CLI runs planning, trusted sample QA and final review before pushing a reviewed commit over the file protocol to a newly created disposable bare repository. The simulator uses an explicitly fictional Git author only in its temporary repositories. It verifies main before and after the push. The output contains draft text and proposed comments only. No GitHub writes, remote URL, merge, or persistent Git history are supported. Duplicate suppression is per issue within one simulation session. Each CLI invocation starts a new session. Save stdout to retain evidence.

## Public Sandbox validation

[Phase 19 evidence](reports/phase19/validation.json) covers a real public GitHub repository and a controlled local calculator review. The [seed commit](https://github.com/SrCastaman/AutoMaintainer-Sandbox/commit/94b6b875cd8f5212a8bec7369931685cc93c544a) deliberately contains a subtraction defect. From an installed checkout run the following in PowerShell. Skip cloning if this checkout is already present.

```powershell
git clone https://github.com/SrCastaman/AutoMaintainer-Sandbox.git .sandbox/checkout
$env:AM_DB = "$PWD\.sandbox\live.sqlite"
.\.venv\Scripts\automaintainer sandbox-check --repo .sandbox/checkout --issue 1 --pull 3
```

This opt-in command sends unauthenticated GET requests to api.github.com for the fixed public Sandbox. It checks the numeric repository ID, public visibility, main revision and seven reference files, inspects the actual commit diff and uses the deterministic provider on the five JSON examples. Fixtures run in memory. Only the final real issue snapshot is saved after rechecking the issue, PR revisions and main. Omit both optional flags for a fixture-only check. Use a fresh, trusted, unchanged main checkout. These checks do not certify every local file. Requests are subject to GitHub rate limits. No downloaded program is executed.

Optional --issue NUMBER reads an existing open issue and plans locally. Optional --pull NUMBER reads an open PR based on the verified SHA and summarizes review findings without posting. Both paths have mocked coverage and were verified against [issue #1](https://github.com/SrCastaman/AutoMaintainer-Sandbox/issues/1) and [draft #2](https://github.com/SrCastaman/AutoMaintainer-Sandbox/pull/2). Draft #2 was closed without merging. Use [draft #3](https://github.com/SrCastaman/AutoMaintainer-Sandbox/pull/3) for new checks. Both items must be open to repeat the example. Neither option authorizes writes or tests GitHub App delivery. See [live validation requirements](#optional-live-validation). The Sandbox received signed App deliveries in phase 19. No automatic publication or merge is enabled.

## GitHub webhook (read-only dry run)

Run `.\.venv\Scripts\python -m pytest tests/test_webhook.py -q` offline. Tests sign examples/github/event.json, exercise FastAPI in process and verify RS256 app JWTs with a disposable key. HTTPX mocks installation grants, authorization and retrieval. No hosted installation has been verified.

Supported events include issues opened/edited (opt-in), issues labeled with the trigger, pull requests opened/synchronized/reopened/edited, and issue or PR comments containing exactly `/agent analyze`. PR comments also accept `/agent review`. Other agent commands are denied. Only humans with verified write/admin permission can trigger analysis. The app requests read-only Issues, Pull requests and Metadata for one repository. The webhook never invokes Git, Ollama, testing, publication or merge. The only outbound POST exchanges an app JWT for an installation token.

### Optional live validation

Use a private JSON file outside the checkout. Provide positive integer app_id, installation_id and repository_id, repository as owner/name, webhook_secret (high entropy, minimum 16 characters), private_key (absolute PEM path), and database (private SQLite path). Optional label defaults to ai-analyze. Optional auto_analyze defaults to false. Use separate configuration and storage for each installation and repository.

```powershell
$env:AM_GITHUB_CONFIG = 'C:\trusted\github.local.json'
.\.venv\Scripts\python -m uvicorn automaintainer.webhook:factory --factory --host 127.0.0.1 --port 8000
```

Loopback cannot receive remote deliveries. With separately authorized HTTPS infrastructure configure JSON at /webhooks/github, subscribe to Issues, Issue comment and Pull request events and use the same secret. Label a test issue, check ANALYZED, redeliver to check DUPLICATE and confirm no repository writes. Check a PR and a read-only actor separately. No public endpoint is provisioned here.

Payloads are limited to 1 MiB. Delivery UUIDs, body digests and decisions persist in SQLite. Identical bodies are suppressed even with different IDs. Concurrent requests can repeat reads but only one analysis commits. A 503 requires redelivery after recovery. Rate limits return Retry-After. The synchronous prototype has no queue, automated redelivery or retention policy. Slow API calls may exceed GitHub's delivery deadline.

## Local policy and final review

```powershell
$r = .\.venv\Scripts\automaintainer review-patch --issue examples/issues/bug.json --repo examples/sample_repository | ConvertFrom-Json
$r.decision
```

The command runs fresh planning and QA, then verifies the final calculator diff, execution identity, baseline, requirements and regression results separately from path and credential checks. APPROVED means local acceptance only. REJECTED and WAITING_FOR_APPROVAL stop execution. The review command does not record human consent or publish. Save stdout for review evidence. SQLite stores planning and review summaries.

The optional repository file is `.automaintainer.yml`. See [.automaintainer.example.yml](.automaintainer.example.yml). Only the following fields are supported. Unknown fields, duplicate keys, aliases and invalid types fail closed.

| Field | Meaning |
|---|---|
| version | Required integer 1 |
| autonomy_level | Required integer 0 (issue analysis), 1 (also plan and temporary Git preview), or 2 (also QA and review) |
| dry_run | Defaults to true. False is rejected. |
| security.forbidden_paths | Additional blocked patterns, default empty |
| security.require_approval | Additional patterns that stop for human review, default empty |

Use forward-slash relative paths. Matching is case-insensitive Python fnmatch, so * crosses directory boundaries. A leading **/ also matches the root. A prohibition overrides approval. Built-in restrictions cannot be removed.

For each target, obtain the file digest from a separately reviewed trusted revision with identical bytes, including line endings. Never use a candidate checkout to approve itself. Set AM_POLICY_SHA256 externally before running repository commands. Missing, changed or unpinned policy files are rejected when either side of the pin is present. For example, with a trusted export outside the checkout:

```powershell
$env:AM_POLICY_SHA256 = (Get-FileHash -Algorithm SHA256 C:\trusted\sample\.automaintainer.yml).Hash
$env:AM_MAX_LEVEL = '1'
```

The effective level is the lower of AM_MAX_LEVEL and repository level. For compatibility with explicit local commands, the ceiling and the unconfigured local sample default to 2 with dry-run enforced. Set AM_MAX_LEVEL to 0 for observation. The standalone analyze command reads issue JSON without a repository. Test and review commands remain limited to the calculator. Credential detection is heuristic.

## Controlled QA (Git required)

Only four trusted arithmetic fixtures are eligible. The default local interpreter uses isolated Python with a five-second timeout. Set AM_QA_RUNTIME to disabled to prevent launching an interpreter or to docker for the restricted Linux container. With a trusted local Docker engine, prepare the pinned image once, then run

```powershell
docker pull docker.io/library/python@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
$env:AM_QA_RUNTIME = 'docker'
.\.venv\Scripts\automaintainer qa --issue examples/issues/bug.json --repo examples/sample_repository
```

Docker mode never pulls automatically or falls back to local execution. Missing engine or image results in an infrastructure error. See [runtime controls](SECURITY.md).

Run the fixed arithmetic checks on the bundled fixture after installation.

```powershell
$qa = .\.venv\Scripts\automaintainer qa --issue examples/issues/bug.json --repo examples/sample_repository --proposal examples/partial.json | ConvertFrom-Json
$qa.status
$qa.attempts.result
$qa.attempts[-1].patch.diff
```

Omit the proposal for the direct subtraction fix. The partial example loses the sign of negative differences. A deterministic rule uses that failure to produce a second candidate from the baseline. Add `--attempts 1` to stop after the first failure. Only VERIFIED exits successfully. No result authorizes publication. SQLite records QA summaries, so save stdout for the QA report. TIMEOUT and INFRA_ERROR stop correction. Regressions are previously passing cases that now fail.

## Patch preview (Git required)

After installation, run from the project root with the database and system temporary folder outside the sample.

```powershell
$p = .\.venv\Scripts\automaintainer patch --issue examples/issues/bug.json --repo examples/sample_repository --allow calculator.py | ConvertFrom-Json
$p.diff
```

The CLI creates a fresh plan, then authorizes one exact primary Python path. The deterministic Developer recognizes the sample subtraction bug. Ollama, if enabled, only analyzes the issue. For other edits pass `--proposal edit.json` with a literal replacement such as

```json
{"path":"calculator.py","before":"left + right","after":"left - right"}
```

Use UTF-8 and LF within snippets. Limits are 16 KiB for proposal JSON, 64,000 bytes for the source, 20 lines and 2,048 characters per side, and 16,000 bytes for the Git diff. The old snippet must occur exactly once. Only simple ASCII paths are supported. Git uses a temporary unborn branch with a staged, LF-normalized baseline. The preview restores and discards the workspace. Save stdout for review. The execution ID links planning and patch metrics. A successful plan can precede a rejected patch. No remote, commits, target execution or persistent edits are involved.

On Linux use .venv/bin/ instead of .venv\Scripts\ and export AM_DB. The default database is ~/.automaintainer.sqlite. Keep it outside target repositories. Execution IDs go to stderr. Pass the ID to `automaintainer status ID` or `automaintainer cancel ID`. Cancellation and the 20-minute deadline are checked between nodes. Interrupted runs are inspectable but cannot resume. Use --max-bytes to limit issue size.

The example subtracts incorrectly. Running `python -m pytest examples/sample_repository` deliberately fails until the sample is fixed. The planner never executes sample code.

## Local model (optional)

The default classifier uses English keyword rules. Confidence is illustrative. The CLI never downloads models. Install Ollama and pull the model once with `ollama pull qwen2.5:7b`. Only enable inference with a trusted server on 127.0.0.1:11434. The adapter sends the issue including comments and reproduction data. Repository research stays local in Python. See SECURITY.md.

```powershell
$env:AM_OLLAMA_MODEL = "qwen2.5:7b"
.\.venv\Scripts\automaintainer plan --issue examples/issues/bug.json --repo examples/sample_repository
$env:AM_LIVE = "1"
.\.venv\Scripts\pytest tests/test_live.py
Remove-Item Env:AM_LIVE, Env:AM_OLLAMA_MODEL
```

AM_TIMEOUT sets the HTTP timeout in seconds (default 90, maximum 120). AM_RATE_PER_MILLION estimates cost per million combined tokens in your chosen currency. Zero means no configured charge and excludes electricity. Model output is schema-checked but can be inaccurate. Requests matching sensitive keywords stop before inference. This filter can miss sensitive data. The provider field identifies the configured provider even when bypassed. The local adapter caps input at 12,000 serialized characters, requests a 4,096-token context and limits output to 768 tokens. Character count cannot guarantee that long prompts fit.

Open [the Spanish architecture guide](arquitectura.html) locally to explore the workflow.
Unsupported issue text (including whitespace-only bodies or over 16,000 trimmed characters) returns HTTP 422 without retry. Empty or absent descriptions use a placeholder.
The rehearsal accepts only sample issue 7 and forces deterministic offline analysis regardless of AM_OLLAMA_MODEL.

### Temporary GitHub App session (Windows, Sandbox only)

Install ngrok from Microsoft Store (9MVS1J51GMK6). Run GitHubApp.cmd with the project virtual environment installed. Paste only the ngrok authtoken in the masked Windows dialog, or provide NGROK_AUTHTOKEN via the environment. The launcher passes it to the agent in memory, disables local HTTP inspection and only forwards the webhook receiver. The account's ngrok endpoint relays webhook data. The assistant opens at http://127.0.0.1:8766/. The assistant waits for DNS and checks the public HTTPS route every 20 seconds until it receives a 503 with this session's marker. Refresh the local page to see the registration form. A connected ngrok process alone cannot confirm public access. Never point the tunnel at port 8766 or the dashboard.

Register under SrCastaman, select only AutoMaintainer-Sandbox and return to verify. The assistant checks selected-repository mode and read permissions, then requests a token scoped to repository 1518286573. It does not enumerate other selected repositories. The initial delivery can fail before activation. Redeliver it from the App's Advanced tab and refresh the local page. A valid signature alone does not indicate a successful analysis. The session stores the PEM, registration secret and local database under the user-restricted %LOCALAPPDATA%/AutoMaintainer/sandbox-app directory. Never share that directory.

Stop from the assistant or wait for the one-hour timeout. Disable the webhook in GitHub when done. On restart update the existing App's webhook URL and reactivate it before verifying. This is a temporary test endpoint, not a production deployment.

### Phase 20 — Ollama webhooks

GitHubApp.cmd enables local qwen2.5:7b inference. Start Ollama with this model installed before using the assistant. For the standalone factory set `webhook_ollama` to true in the local GitHub settings to opt in. The default factory remains deterministic. After authorization and repository reads, QUEUED acknowledges a new delivery before inference. Refresh the assistant to see recent outcomes. Only the title and description go to the local model. Diff inspection remains deterministic. Identical PR base/head pairs are skipped even across upgrades.

SQLite stores state, classification, decision and usage without the prompt. SCREENED and FAILED require human review. See reports/phase20/validation.json for live and isolated results.

### Phase 21 — Recovery and dashboard

Activate the receiver after a restart. Pending jobs persist in SQLite with actor, repository, installation, content fingerprint and PR revision references. Recovery fetches the source again and checks permissions. Changed work is marked STALE. The active receiver checks every 30 seconds and on delivery, with three total attempts for transient failures. An interrupted model call may run again. A separate SQLite worker lock serializes inference per database. Terminal jobs clear actor and fingerprint fields.

Build with `npm --prefix dashboard run build` and start `.venv\Scripts\automaintainer dashboard`. Sign in as am with the startup password. The authenticated Webhook queue reads the Windows Sandbox database by default. Set AM_WEBHOOK_DB to a different trusted webhook database for a standalone receiver. Review the latest 100 analyses and expand a row for its screened model conclusion (up to 600 characters). Screening is heuristic and generated text may include issue details. Phase 20 records have no stored conclusion and pending legacy jobs cannot resume.

### Phase 22 — Generate a local proposal

With Ollama running and qwen2.5:7b installed, use the public Sandbox checkout on main or the bundled local sample. Run one of these commands from the project root.

```powershell
.\.venv\Scripts\automaintainer propose --repo .sandbox/checkout --sandbox-issue 1
.\.venv\Scripts\automaintainer propose --repo examples/sample_repository --issue examples/issues/bug.json
```

Only the exact trusted subtraction task is supported. Deterministic planning precedes model generation. The local model receives the validated reproduction step and trusted calculator source. Only known sample variants reach QA. The model's actual edit gets one attempt without a fallback repair. Four fixed checks and independent code and policy review must pass. No target program is executed.

Inspect the printed diff and execution ID. Set AM_STORE_DIFFS=1 before generation to retain the preview in the dashboard under Approvals. Strict redaction still suppresses stored diffs. The CLI records a local decision once, with a fresh check of the source and issue on approval. Replace ID and choose one flag. For a local sample include the original --issue file on approval.

```powershell
.\.venv\Scripts\automaintainer decide ID --repo .sandbox/checkout --approve
.\.venv\Scripts\automaintainer decide ID --repo .sandbox/checkout --reject
```

Approval alone never applies or publishes the patch. This command is separate from automated webhook classification and from accepting past solutions into memory.

### Phase 23 — Local Python operator proposals

Provide a local issue and a separate, trusted JSON file with expected results. See examples/operators/tasks for total_price, meets_minimum and comes_before.

```powershell
$t = "examples/operators/tasks/total_price"
.\.venv\Scripts\automaintainer propose --repo examples/operators/repo --issue "$t.json" --checks "$t.checks.json"
```

Name the function and relative path in the issue body (up to 1200 characters). The checks file specifies path, function and 4–24 distinct integer pairs with expected integers or booleans. Integers must be between -1000000 and 1000000. Only ASCII Python modules containing top-level functions are supported. The planned target must have two plain integer parameters, a single return expression in parameter order, one space around the operator and a unique expression in the file. The original calculator benchmark keeps its own checks.

The model receives the reproduction step, parameter names, current operator and examples. A separate verifier calculates the unique matching operator among +, -, * or the six comparisons. The proposed operator must match that result, preserve the return type and pass all examples. No target module is imported. A disposable Git repository verifies the diff. This is example-based verification of one expression, not a full project test suite.

To approve locally, replace ID with the run ID and supply the same inputs. Changing the checks, source, issue or revision invalidates approval. Use --reject instead to decline. Neither option edits files or publishes changes.

```powershell
.\.venv\Scripts\automaintainer decide ID --repo examples/operators/repo --issue "$t.json" --checks "$t.checks.json" --approve
```

### Phase 24 — Conditional checks and coordinated proposals

Run the order example with local Ollama and qwen2.5:7b. To retain the preview in the dashboard, set AM_STORE_DIFFS=1 before generation.

```powershell
$d = "examples/orders"
.\.venv\Scripts\automaintainer propose --repo "$d/repo" --issue "$d/issue.json" --checks "$d/checks.json"
```

A checks file can still specify one function. For a group use a targets array of two to four distinct path/function entries with four to 24 examples each. Mention every file and function in the issue body. The existing operator constraints apply. A two-argument function may also compare its parameters in one if with an explicit else or a final fallback. Branches may return a parameter or a nonnegative integer literal, or raise ValueError with an optional constant string. Use the JSON string "ValueError" as the expected outcome for rejected input. Each example must distinguish the two branches. Repeated edits in the same file require a module of at most 20 lines and 2048 characters.

Qwen selects one replacement operator per function. The verifier derives the expected branch from each example, compares the results using fixed operations and inspects the combined Python syntax and disposable Git previews. It does not import the target or run a project test suite. A failing member blocks the whole proposal.

After reviewing every file in the CLI output or dashboard Approvals, replace ID with the run ID. Use --reject instead of --approve to decline the entire group.

```powershell
.\.venv\Scripts\automaintainer decide ID --repo "$d/repo" --issue "$d/issue.json" --checks "$d/checks.json" --approve
```

Approval rechecks the input files, policy, repository revision, issue and examples. The decision is local. No edits are applied or sent to GitHub. See reports/phase24/validation.json for the isolated model run.

### Phase 25 — Explicit Sandbox draft

Only a human-approved live calculator proposal for SrCastaman/AutoMaintainer-Sandbox is eligible. Local files, batch edits, automated reviews and webhook results cannot publish. Check a previously approved ID first, from the original checkout and database.

```powershell
.\.venv\Scripts\automaintainer sandbox-draft ID --repo .sandbox/checkout
```

This command uses public reads, rechecks the proposal, issue, main, source and four fixture tests, and returns EXISTING or PREVIEW. An equivalent open PR on the same base is reused even if its branch name differs. No writes are made by default.

For an authorized new draft, provide AM_SANDBOX_TOKEN to the CLI process via a secret manager. Use a short-lived fine-grained token limited to this Sandbox with Contents and Pull requests read/write, Issues read and Metadata read. Keep the GitHub App read-only. Never put the token into a command argument, file in the project or chat. The CLI does not verify the token's scope. Explicit publication is unavailable with a repository policy file. The default local policy and all webhook actions remain dry-run.

For a pending live proposal use `decide ID --repo .sandbox/checkout --approve --publish` to record consent and request the draft together. For an already approved proposal, or after a failed remote step, use `sandbox-draft ID --repo .sandbox/checkout --publish` only with separate publication authorization. If no equivalent PR exists, GitHub receives the fixed change on a deterministic new branch and a draft targeting main. No force updates, merges, comments or deletions are supported.

Local approval persists if publication fails. Network operations are not atomic. Inspect the remote before retrying. An interrupted attempt can leave Git objects or a branch. Retries reuse a matching branch only after checking its parent, message and contents. Closed or conflicting generated branches require manual review. The detector stops at 100 PRs targeting main. On 2026-12-31 the owner authorized closing draft #2 without merging and using the existing Git session for a one-time publication. The CLI created draft #3, then returned EXISTING with zero writes on repeat. Both branches remain intact. Authenticated publication uses the supplied credential from the first check. Preview remains anonymous and subject to public rate limits. See reports/phase25/validation.json.

## Phase 26 — Verify a published Sandbox draft

From the repository root, run `automaintainer sandbox-audit reports/phase25/validation.json` in the activated environment. Use a trusted creation report. The CLI uses anonymous GitHub GETs and never runs repository code. Exit 0 means the open draft and both revisions matched at inspection. Exit 1 indicates a lifecycle or content mismatch (the JSON hashes are expected values). Exit 2 means verification was unavailable, including public API rate limits. This snapshot does not check CI, issue edits or merge readiness.

## Phase 27 — Inspect public CI and conflicts

Run `automaintainer sandbox-audit reports/phase25/validation.json --ci` from the repository root. This option reads the latest public GitHub check runs and combined commit statuses for the recorded head, then checks the draft and refs again. The original command still performs the phase 26 audit.

Exit 0 requires MATCH, at least one reported result, all observed results successful and GitHub reporting no conflict. Exit 1 covers mismatches, conflicts, unknown mergeability, absent, pending, inconclusive or failed checks. Exit 2 covers unavailable data, including incomplete lists or more than 100 results per endpoint. Check names and providers are not allowlisted. This snapshot cannot establish required-check coverage, branch protection, review approval or permission to merge.

The real Sandbox draft returned MATCH and NO_CHECKS (exit 1). See [phase 27 evidence](reports/phase27/validation.json). No workflow was installed or triggered.

## Phase 28 — Isolated Sandbox Actions trial

With the project environment active, run these public, read-only queries separately.

```powershell
automaintainer sandbox-ci bb4438b9fc140019a4f3003bf0a08baae6583bf8
automaintainer sandbox-ci 85df3f6ffcf7d95f9202c6ab584f62dc35abac6d
```

The [first job](https://github.com/SrCastaman/AutoMaintainer-Sandbox/actions/runs/52864810061) failed (exit 1). The [second](https://github.com/SrCastaman/AutoMaintainer-Sandbox/actions/runs/52864915468) passed (exit 0). Exit 2 means unavailable or ambiguous evidence, including public quota exhaustion. The CLI requires a unique GitHub Actions job named Signed subtraction and successful aggregate results. Names do not authenticate workflow contents.

The [workflow](reports/phase28/calculator.yml) runs only on pushes to automaintainer/phase28-ci. It maps two exact source fixtures to trusted operators and checks four cases without importing target code. These results do not cover PR #3 or main. The passing result was collected through the same Python checker using an authorized in-memory Sandbox transport after the anonymous quota ran out. No credentials are required by the CLI.

## Phase 29 — From a failed job to local review

Use a separate detached checkout of the Sandbox at bb4438b9fc140019a4f3003bf0a08baae6583bf8 for the historical failure or 85df3f6ffcf7d95f9202c6ab584f62dc35abac6d for the passing control. From the activated project environment, run `automaintainer sandbox-repair --repo PATH` with local Ollama qwen2.5:7b, autonomy level 2 and a writable AM_DB outside the checkout. The command inspects one revision per invocation. It does not subscribe to webhooks or deduplicate repeated runs.

The command checks the public job, failing step, workflow digest and exact calculator source. It uses a fixed issue for this known failure, without feeding logs to Qwen. It checks CI again before saving a local proposal. Exit 0 means WAITING_FOR_APPROVAL or successful CI with NO_PROPOSAL. Exit 1 means no eligible repair and unsuccessful or incomplete checks. Exit 2 means verification or generation was unavailable.

For the recorded job, use `automaintainer decide ID --repo PATH --issue reports/phase29/issue.json --approve` or `automaintainer decide ID --repo PATH --reject` with the same database. For another job, save its returned issue object instead. Decisions apply only to the local snapshot. No publication or merge is enabled. See [trial evidence](reports/phase29/validation.json).

## Phase 30 — Optional Actions webhook

The standalone receiver requires `webhook_ollama: true` and an absolute `ci_checkout` directory in its JSON config. For the Windows session helper, set `AM_CI_CHECKOUT` before launch. Keep the event database outside that checkout. Enable [Workflow job events and Actions read permission](https://docs.github.com/en/webhooks/webhook-events-and-payloads#workflow_job) on the Sandbox App and approve the installation change. The helper adds those settings to new registrations only when opted in. Existing Apps require manual configuration. Configure the HTTPS endpoint as for issue events.

Only signed completed failures for the owner and the phase 28 arithmetic job qualify. The checkout must already match the event SHA. A mismatch cancels the delivery without updating the checkout. The worker verifies the exact job and push using the public API before inference. No webhook logs are passed to Qwen. The feature starts disabled and never publishes. Anonymous quota limits apply.

Run `automaintainer sandbox-inbox --db PATH` against the event database (sandbox.db for the helper) to list the last 20 processing results and proposal IDs. Use the same database as AM_DB for local decisions as described in phase 29. The inbox records dispatch outcomes, not later human decisions. Delivery ID, payload digest and installation/job identity suppress repeats. Queued work resumes on restart. Interrupted analysis is marked INTERRUPTED to avoid regenerating a potentially saved proposal. Inspect failed or interrupted runs before using sandbox-repair manually.

[Trial evidence](reports/phase30/validation.json) uses a locally signed envelope, public job data and real Ollama. The subsequent [live trial](reports/phase30/live.json) verified the installed App via ngrok. Attempt 2 of run 52864810061 failed at the expected step. The three workflow_job events returned HTTP 200 and created one local proposal. Use reports/phase30/live-issue.json for this job only. The temporary tunnel was closed after validation.

## Phase 31 — Review CI proposals in the dashboard

Build the dashboard, then double-click ReviewCI.cmd in the original Windows workspace or run `automaintainer dashboard --ci-checkout PATH` against the checkout used by the webhook receiver. Use the URL and temporary credentials shown at startup. The launcher assumes .sandbox/phase29 and the default Windows webhook database. Set AM_WEBHOOK_DB for another event database. Keep both databases outside the checkout.

CI proposals shows the 20 most recent proposal records independently of the general run filters. The default monitor does not enable CI decisions. With an explicit checkout, the panel verifies the job-bound digest, local policy, source, revision and technical review before displaying the known calculator example and again before recording the choice. The example uses the fixed four cases, without disclosing stored diffs or logs. A confirmed decision is final and local. The inbox retains the original processing outcome. The dashboard reads current decision status from the proposal record.

The [illustration](reports/phase31/panel.png) contains synthetic jobs. The historical phase 30 job was inspected without deciding it.

## Phase 32 — Use pytest examples directly

From the activated project environment, with local Ollama qwen2.5:7b and autonomy level 2, run:

```powershell
automaintainer propose --repo examples/inventory --issue examples/inventory-issue.json --pytest-file tests/test_stock.py
```

For a local decision, use `automaintainer decide ID --approve` with the same three options and database, or `automaintainer decide ID --repo examples/inventory --reject`. Approval rechecks the source, policy, issue and test file digest. Publication is disabled. The phase 31 CI panel is separate.

The test path is repository-relative with forward slashes. The ASCII test module (up to 32 KiB) must contain import pytest, a direct unaliased function import and one pytest.mark.parametrize table with 4–24 literal triples, using a comma-separated parameter string. The sole assertion must compare the function on the first two arguments with the third. Inputs are bounded integers, results are integers or booleans. The source must resolve uniquely at the root or under src within the existing scan budget. The issue must name its path and function. Existing operator restrictions apply. Module and function docstrings are supported. Use --checks for separate example files.

The [inventory demonstration](reports/phase32/validation.json) evaluates the operators against static examples. No collection, imports, fixtures or target tests run. This does not establish package-wide correctness.

## Phase 33 — Text, lists and validation

With local Qwen and the environment from phase 32, run:

```powershell
automaintainer propose --repo examples/catalog --issue examples/catalog-issues/labels.json --pytest-file tests/test_labels.py
```

Replace labels in both paths with quantities or codes for the other trials. Use the same options with decide ID --approve to recheck the inputs before a local decision. These examples are independent of GitHub and its CI panel.

For one-input transformations use 4–24 distinct literal pairs and a single assertion such as `assert clean_label(value) == expected`. Use a source module containing one plain function and a single return expression. Allowed families include strip/lstrip/rstrip/lower/upper, isalpha/isdigit/isalnum, and integer lists sorted ascending or descending, reversed by slicing, or deduplicated in first-occurrence order. Text uses Python semantics, including Unicode digits. Examples accept printable strings up to 64 characters or up to 16 integers in the existing range. The serialized example budget is 3000 characters. Use synthetic data. Screened examples and the issue requirement go to local Ollama.

[Catalog evidence](reports/phase33/validation.json) records initial rejections and the final three proposals. Verification compares fixed operations against examples without importing target code. It does not cover arbitrary functions or the full target test suite.

## Phase 34 — Two-condition business rules

With local Qwen and the environment from phase 32, run:

```powershell
automaintainer propose --repo examples/fulfillment --issue examples/fulfillment-issues/shipping.json --pytest-file tests/test_shipping.py
```

Replace shipping with reservations in both paths for the second example. Use decide ID --approve with the same options and database for a local decision. Publication is disabled.

Provide one function with three or four integer parameters and a single return of two comparisons joined by and/or. Use single spaces, every parameter, and optional nonnegative decimal integer constants up to 1000000. Supply 4–24 distinct literal pytest rows in parameter order followed by strict boolean outcomes. Include true and false outcomes, boundaries and mixed conditions. The checker compares all 11 one-operator substitutions, rejects ambiguous, unsolved or already passing examples, and validates the model choice and resulting source. Nested conditions, arbitrary calls and multi-operator edits are excluded.

The [fulfillment trial](reports/phase34/validation.json) is a static local demonstration with 14 cases. The package was never imported or executed.

## Phase 35 — Nested Python decision trees

With the phase 32 environment and Qwen 2.5 7B, run:

```powershell
automaintainer propose --repo examples/delivery --issue examples/delivery-issue.json --pytest-file tests/test_fees.py
```

The [fee trial](reports/phase35/validation.json) uses three integers and four possible fees. The first generation attempted an unnecessary third change and was rejected. The revised prompt only requests comparisons contradicted by the expected paths. The checker independently verifies the selected operators, reparses the edited tree and checks every example. For a local approval use decide ID --approve with the same options and database.

Use a single plain function of three or four integers, at most 20 lines and 2048 ASCII characters. Each branch has one comparison or one distinct nonnegative integer return. Supply explicit else branches. Two to four comparisons may use a parameter on the left and a parameter or nonnegative integer on the right, with single spaces. Integer constants are capped at 1000000. Supply 4–24 distinct pytest cases covering all return values. At most two comparisons can change and exactly one candidate must pass. No target execution, arbitrary rewrites or GitHub publication.

## Phase 36 — Filtered sums and counts

From the phase 32 environment with Ollama qwen2.5:7b, run:

```powershell
automaintainer propose --repo examples/orders_loop --issue examples/orders-loop-issues/sum.json --pytest-file tests/test_sum_orders.py
```

Replace sum with count in both paths for the second proposal. Use decide ID --approve with the same options and database to record a local decision. The [trial report](reports/phase36/validation.json) contains both verified changes.

The input function must take a list of integers and an integer threshold, initialize a local accumulator to zero, iterate over the list once, compare the current value with the threshold, add either the value or 1, and return the accumulator. The module is limited to 20 lines and 2048 ASCII characters. Provide 4–24 distinct pytest triples (literal list of at most 16 integers, threshold, integer result). Include an empty list and an item equal to the threshold. Only a unique correction among six comparisons and two updates is accepted. The checker uses fixed operations without running target code or applying edits.

## Phase 37 capability audit

See the [workflow boundaries and reproduction steps](reports/phase37/AUDIT.md). A completed plan, a statically verified proposal and a published Sandbox draft are separate outcomes.

## Phase 38 — Local expression generation

With the development environment active and qwen2.5:7b running locally, use `python scripts/trial_expressions.py` to reproduce the [five temporary trials](reports/phase38/validation.json). Each trial discards its store. For a persistent proposal, use a level 2 checkout and a local issue naming the source path and function. Adapt these paths and quote the exact replacement you reviewed.

```text
automaintainer propose --repo repo --issue issue.json --pytest-file test_eligibility.py --expression
automaintainer decide ID --approve --repo repo --issue issue.json --pytest-file test_eligibility.py --replacement "days >= minimum"
```

The optional mode accepts one unannotated Python function with two integer arguments, a direct return or one returned assignment, and an optional future annotations import. The literal pytest table can use a direct import alias. Qwen receives the requirement, parameter names, current expression and examples. The verifier interprets a bounded AST using both parameters, small nonnegative integer literals, addition, subtraction, multiplication and single comparisons. It rejects calls, unknown names, unsupported syntax, wrong result types and candidates that fail any example.

STATIC_EXAMPLES means the original failed at least one row and the proposal matched all supplied rows. The target suite never runs. Several formulas can fit the same examples. Review the diff for unseen inputs. Approval rechecks the local inputs and exact expression against the recorded digest. This mode cannot publish or write target files. Default proposal behavior and initial triage remain unchanged.

## Phase 39 — Opt-in Docker pytest replay

Use the locked development environment, a local Linux Docker engine and the Python image in the calculator QA instructions. Pull the digest once before going offline. The runner never pulls images. To repeat the [recorded five trials](reports/phase39/validation.json) with local Qwen, run the first command. The second illustrates a separate checkout you have permission to execute.

```text
python scripts/trial_expressions.py --run-isolated
automaintainer propose --repo repo --issue issue.json --pytest-file test_eligibility.py --expression --run-isolated
```

Adding `--run-isolated` authorizes execution of the selected module and test table inside two disposable containers. Static verification remains mandatory. Only a single standalone module at the root or directly under src and one supported pytest table are eligible. Dependencies, fixtures, plugins and configuration from the target are excluded. Test paths are normalized inside the container. This is a focused reproduction, not the repository's full suite.

Look for `validation=DOCKER_PYTEST` and compare the ordered baseline and candidate rows in `pytest_report`. The original must reproduce the predicted failures in the same positions and the proposal must pass every row. Skips, collection errors, Docker failures and timeouts block the proposal. There is no host fallback. Omit the flag for STATIC_EXAMPLES. Setting AM_QA_RUNTIME to disabled blocks the Docker replay. Review and approve with the phase 38 command only after inspecting the actual diff. Approval rechecks inputs without executing the tests again.

The five synthetic trials used pytest 9.2.0 and ten containers. Passing rows increased from 13/25 to 25/25. These are the same examples used to generate the proposals. No independent coverage of other inputs is implied.

## Phase 40 — One optional correction from pytest feedback

Use the phase 39 prerequisites. Only enable the retry if you authorize isolated execution of a structurally valid first expression that is predicted to fail some examples.

```text
automaintainer propose --repo repo --issue issue.json --pytest-file test_eligibility.py --expression --run-isolated --retry
```

A passing first proposal follows the normal two-container path. For a failing expression the verifier first enforces the restricted grammar, types and bounds. Changed code must pass the diff and policy checks. Docker runs the original and the failed proposal separately. All row outcomes must match static predictions before the agent asks the local model for one revision. Feedback includes the attempted expression, failed inputs with expected values and one-based indices of previously passing rows that failed. It excludes raw container output.

The revised expression must pass static checks and a fresh pair of Docker runs. Original outcomes, image and pytest version must match across both pairs. Unsupported expressions, repository drift, infrastructure failures, inconsistent reports and exhausted retries stop the operation. Only the final verified replacement is eligible for the phase 38 local decision. The CLI reports attempts and failed_attempt on success. No retry is requested by default.

Run `python scripts/trial_retry.py` to reproduce the [controlled regression trial](reports/phase40/validation.json) with Docker and Ollama. The script supplies an intentionally wrong first response, then requests the correction from local Qwen. Both the original and the seeded attempt passed three rows but the latter broke rows 3 and 5. The corrected expression passed all five. This demonstrates feedback handling on the supplied examples, not general model accuracy.

## Phase 41 — Multiple repositories on one read-only receiver

Run `python scripts/trial_registry.py` from the development checkout to reproduce the [offline evidence](reports/phase41/validation.json). The script creates disposable keys and SQLite files. It sends signed ASGI requests through the actual receiver with a simulated GitHub API. It never uses your GitHub credentials or a tunnel.

The original single-repository configuration remains supported. To select the new mode, point AM_GITHUB_CONFIG at a separate private JSON file like this. Use absolute resolved paths outside all checkouts. Create the dedicated state directory first. Replace all example values locally.

```json
{
  "app_id": 1,
  "private_key": "C:/trusted/app.pem",
  "webhook_secret": "replace-with-your-own-private-webhook-secret",
  "registry": "C:/trusted/grants.json",
  "state_dir": "C:/trusted/receiver-state"
}
```

Copy [the registry example](examples/github/registry.example.json) to the registry path. Enter the numeric installation, repository and actor IDs and the owner/name for each project. One installation can cover multiple repositories. Choose issues, pull_requests or both for access. Each actor must also have write or admin permission on that repository. auto_analyze defaults to false and controls opened and edited issues. Labels, explicit commands and PR events still use the existing event rules. Start the existing webhook factory with the development environment active.

```powershell
$env:AM_GITHUB_CONFIG = 'C:/trusted/multi.local.json'
python -m uvicorn automaintainer.webhook:factory --factory --host 127.0.0.1 --port 8000
```

Replace the registry file atomically to add or remove a repository, change its allowed actors or restrict access without restarting. An empty repositories array denies all projects. The registry accepts up to 100 unique repositories and 100 actors per entry. Invalid configuration stops startup or returns 503 during live reload. Missing grants return 403. Credentials and state directory changes require restarting.

The receiver checks signatures, routes by installation ID, repository ID and name, and requests a fresh token for a single repository with metadata and the selected read scope. It checks actor permission before retrieving issue or PR content. Each app, installation and repository tuple has a separate owner-bound SQLite file. Local deterministic analysis and read-only PR findings are available. Background Ollama jobs, CI repair, host execution and publication are excluded. Existing Sandbox workflows retain their original configuration.

The controlled trial used the same delivery ID and issue number in two projects. Revoking Alpha during a read prevented a new decision there. Beta continued processing. Live multi-repository GitHub permissions, token responses and deliveries remain unverified.
