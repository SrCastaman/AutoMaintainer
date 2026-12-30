# Configuration reference

Set environment variables in the process launching the CLI. There is no automatic dotenv loader. Relative paths resolve from the working directory. Keep writable data outside targets. Use `automaintainer COMMAND --help` for option ranges and defaults.

| Variable | Default | Scope |
|---|---|---|
| AM_QA_RUNTIME | local | local for fixed fixtures, docker for a preloaded restricted Linux image, disabled to prevent QA launches. Unknown values fail closed |
| AM_DB | ~/.automaintainer.sqlite | Private SQLite state shared by CLI and dashboard |
| AM_REDACTION | standard | Heuristic masking. Use strict for reduced snapshots. Existing rows and stdout are unaffected |
| AM_STORE_DIFFS | off | Set 1 for standard snapshots only, up to 32,000 characters per patch |
| AM_RETENTION_DAYS | 30 | Manual prune window, 1–36500 days. Deletion requires --apply |
| AM_MAX_LEVEL | 2 | Ceiling from 0 to 2. Use 1 for planning without QA |
| AM_POLICY_SHA256 | unset | Required digest of exact repository policy bytes when present |
| AM_OLLAMA_MODEL | unset | Default deterministic classifier. Set a local model name to enable inference |
| AM_TIMEOUT | 90 | Ollama request timeout in seconds, greater than 0 and at most 120 |
| AM_RATE_PER_MILLION | 0 | Nonnegative token price estimate for analysis. Benchmark uses --rate separately |
| AM_INDEX | ~/.automaintainer-index | Private SQLite retrieval cache, one file per repository and embedding model |
| AM_GITHUB_CONFIG | unset | External JSON for the optional read-only webhook |
| LANGFUSE_BASE_URL | unset | Explicit export destination, HTTPS or loopback HTTP |
| LANGFUSE_PUBLIC_KEY | unset | Export client identifier |
| LANGFUSE_SECRET_KEY | unset | Export secret. Supply through protected process configuration |

See the [policy schema](../README.md#local-policy-and-final-review), [example YAML](../.automaintainer.example.yml) and [GitHub configuration](../README.md#optional-live-validation). Missing policy uses the global ceiling. A missing pinned file or a changed digest stops authorization. Publication stays disabled. The dashboard generates a fresh password for user am on every launch and prints it to the terminal. It defaults to 127.0.0.1 on port 8765. Pass --report for a local results.json of at most 1 MiB. Stop with Ctrl+C.
