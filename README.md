# AutoMaintainer

Planning rejects a database inside the target before opening SQLite. Use a dedicated external path for AM_DB. Saved analyses and plans can include the full issue title and body, and model output can repeat comments or reproduction details. These records persist in plaintext until you remove the database. Keep secrets out of issues and protect both the database and JSON output.

Read-only issue triage and planning for trusted local samples. Python 3.14 on Windows was used to generate requirements.lock. No GitHub access or keys required.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.lock
.\.venv\Scripts\python -m pip install -e ".[dev]"
$env:AM_DB = "$PWD\.demo.sqlite"
.\.venv\Scripts\automaintainer analyze --issue examples/issues/ambiguous.json
.\.venv\Scripts\automaintainer plan --issue examples/issues/bug.json --repo examples/sample_repository
.\.venv\Scripts\pytest --cov=automaintainer
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .
.\.venv\Scripts\mypy src
```

On Linux use .venv/bin/ instead of .venv\Scripts\ and export AM_DB. The default database is ~/.automaintainer.sqlite. Keep it outside target repositories. Execution IDs go to stderr. Pass the ID to `automaintainer status ID` or `automaintainer cancel ID`. Cancellation and the 20-minute deadline are checked between nodes. Interrupted runs are inspectable but cannot resume. Use --max-bytes to limit issue size.

The example subtracts incorrectly. Running `python -m pytest examples/sample_repository` deliberately fails until the sample is fixed. The planner never executes sample code.

The default classifier uses English keyword rules. Confidence is illustrative. Set AM_OLLAMA_MODEL only to opt into sending issue data to a trusted local Ollama server on port 11434. Unset it for offline use. The adapter has mock coverage only. No automatic downloads. See SECURITY.md.
