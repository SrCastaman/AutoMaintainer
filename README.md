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
