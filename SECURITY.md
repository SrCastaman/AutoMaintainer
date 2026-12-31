# Security and release review

## Continuous security

[Continuous security](.github/workflows/security.yml) runs on pushes and pull requests. After it reaches the default branch, GitHub can dispatch it manually or schedule it on Mondays at 05:23 UTC. [Dependabot](.github/dependabot.yml) checks Python manifests, the dashboard and GitHub Actions weekly on Mondays at 07:00 Europe/Madrid. The configuration requests pull requests, never automatic merges. Review changes and regenerate both Python lockfiles together. Dependabot support for project manifests does not guarantee updates to custom lock filenames.

| Job | Failure condition | Response |
|---|---|---|
| dependencies | Python locks diverge, an audit fails, npm reports low or higher severity, or an inventory differs from its lock | Review the affected packages. Test a compatible update and regenerate locks. Investigate registry outages separately |
| secrets | Gitleaks reports a match in fetched Git history or its pinned binary checksum fails | Keep findings private. Revoke exposed credentials before rotation and cleanup. Coordinate any history rewrite with the owner |
| bandit | Medium or high severity in Python application or support scripts | Review the flagged operation. Preserve parameterized SQL and explicit process boundaries |
| codeql | Python or JavaScript/TypeScript analysis fails, SARIF is missing, a result has error level or security severity at least 7 | Review rule IDs and reproduce the affected checks in a trusted environment. Do not copy sensitive source into a public issue |

Jobs have read-only repository permissions. CodeQL inspects SARIF on the runner without uploading results or databases to the Security tab. CodeQL logs include rule identifiers and totals. No branch protection settings are changed. A failed job marks the workflow red. Enforcing required checks before merge is a separate repository setting.

The dependencies job uploads two verified CycloneDX JSON files as a commit-specific artifact retained for 14 days. They describe the locked packages, including development and optional platform dependencies. They do not enumerate host software, model weights, CI tooling or container layers. [Python snapshot](reports/phase18/python.json) and [npm snapshot](reports/phase18/npm.json) capture the phase 18 locks. Use the artifact for the commit being reviewed when versions change.

To reproduce the inventory from a trusted checkout, install pip-audit 2.10.1 and Bandit 1.9.4 in a separate tools environment. Run the following in PowerShell from the project root.

```powershell
python scripts/security_checks.py pins
pip-audit --disable-pip --no-deps -r requirements.lock --progress-spinner off -f cyclonedx-json -o "$env:TEMP/python.json"
npm.cmd --prefix dashboard audit --package-lock-only --ignore-scripts --audit-level=low
npm.cmd --prefix dashboard sbom --package-lock-only --ignore-scripts --sbom-format=cyclonedx | Out-File "$env:TEMP/npm.json" -Encoding utf8
python scripts/security_checks.py inventory "$env:TEMP"
bandit -r src scripts dashboard/smoke.py -ll -q
```

Audits check known advisories and require network access. Gitleaks and static analysis can miss issues. Review low-severity observations separately, including process launches, deterministic experiment seeds and test assertions. Keep the existing manual release review.

## Preview scope

Phase 16 removed ChromaDB and orjson from both locks and replaced the vector backend with SQLite and NumPy. The following advisories apply to historical dependencies. Upgrading an existing environment may leave old packages installed. Prefer a clean environment. Never open third-party SQLite indexes. Store AM_INDEX in an operator-controlled directory outside the target.

- ChromaDB 1.5.9 — [PYSEC-2026-311](https://osv.dev/vulnerability/PYSEC-2026-311), [PYSEC-2026-3813](https://osv.dev/vulnerability/PYSEC-2026-3813), [PYSEC-2026-3814](https://osv.dev/vulnerability/PYSEC-2026-3814), [PYSEC-2026-3815](https://osv.dev/vulnerability/PYSEC-2026-3815).
- orjson 3.13.0 — [PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403), [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404), [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405), [PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406).

Both current locks passed pip-audit locally. Repeat dependency audits before distribution, including the dashboard. Track meteorjson separately as a temporary orjson fork. Advisory matching by package name alone cannot establish that inherited code is unaffected. The Python pins do not verify artifact hashes. CI runs on Windows and Linux with read-only repository permissions, pinned action commits and no project credentials. Do not give untrusted workflows secrets or access to self-hosted runners.

Only use the dashboard on a trusted single-user workstation. Each start generates a new 192-bit password for the am account. HTTP Basic applies to all routes. Keep terminal output private. The browser may cache credentials. Restart to invalidate them. This is a local service without TLS or per-user authorization. Keep it on loopback. Use trusted report files, keep AM_STORE_DIFFS disabled and protect local output. Ollama receives issue text when enabled. Optional embeddings send selected code chunks to local Ollama. Only export trace metadata to a trusted Langfuse endpoint. Use private reporting to the owner for sensitive findings and omit credentials and source data from public issues.

## Agent and data boundaries

The shared screen normalizes Unicode and recognizes selected credential and instruction patterns. It applies before provider selection and to research source text, embedding queries and benchmark files. Sensitive issues use a reduced local response. Suspicious model fields and high-risk investigations require human review. Screening is heuristic and can miss secrets or flag legitimate material. Git subprocesses receive selected system variables and local file transport only. Approval, publication and arbitrary commands cannot be granted by model output. Protect previous snapshots separately. Start a fresh monitor when upgrading.

## Trust boundary
Explicit QA, review and rehearsal paths can start a test interpreter. It accepts the exact sample after newline normalization and runs only four built-in source variants (original, subtraction, absolute difference, constant three). It never loads target tests or arbitrary proposals into that interpreter. Both runtimes use a fresh working directory, selected environment variables and Python with -I -S -B. Local timeout is five seconds. Docker mode pins the Linux image by digest, uses an empty CLI config, disables pulling and external networking, drops capabilities, sets no-new-privileges, selects UID and GID 65534 and runs with a read-only root and no repository mounts. Limits are 128 MiB memory, 16 processes and half a CPU. After a 15-second timeout cleanup is best effort using the container ID. Check the trusted local daemon for leftovers after interruption. This is not a sandbox for external code.
Patch preview requires trusted static inputs, Git and a private system temp directory outside the target. An isolated Git index and Python compilation validate the proposed text. They provide no execution sandbox or guarantee of safe semantics. Protect diff output as source code. Forced process termination may leave temporary files behind.
Use controlled, static local samples only. No hostile checkout support. The scanner skips hidden and selected sensitive paths and links, limits text size and uses lexical evidence. It does not implement full Git ignore semantics, race-proof confinement or secret detection. Git metadata covers detached HEAD and loose refs. Never include secrets in issues or paths. SQLite stores unencrypted analysis records that can include full issue text, paths and plans. Protect the database and terminal output. Approval alone cannot publish. The only remote writer is the explicit phase 25 Sandbox draft CLI. It requires a separate AM_SANDBOX_TOKEN, a verified live proposal, human approval and --publish. Use a dedicated short-lived token scoped only to the Sandbox. Keep this credential out of the web server environment. Protect the local approval database against tampering. Remote checks cannot eliminate races between API calls. Never merge without independent review.
Keep GitHub App keys, webhook secrets and the deduplication database outside repositories. Configure a dedicated read-only installation. Protect the database against tampering. Do not expose the synchronous prototype directly to the internet.

## Opt-in execution of expression proposals

The phase 39 runner is separate from the calculator fixture runner. Only pass --run-isolated for a selected repository and test you are authorized to execute. The flag is local to one invocation. No webhook or approval starts the runner. Run the installed CLI from a trusted directory with a trusted Python development environment, PATH and local Linux Docker daemon. Keep the environment and temporary directory outside the target. Docker is a trust boundary with residual kernel and engine risk. Use a disposable VM for hostile inputs.

After static checks, the runner streams the selected source, test and pure Python test tooling from the development environment through stdin. It uses no host mounts, network access, repository configuration, inherited application tokens or plugin auto-loading. The pinned image runs Python in isolated mode as UID/GID 65534 with a read-only root, a 48 MiB temporary filesystem, dropped capabilities, no new privileges, 16 PIDs, 256 MiB memory and half a CPU. Each Docker call has a 30-second execution timeout. Forced cleanup is best effort when the client fails. Inspect leftover containers with `docker ps -a --filter name=am-qa-` after a daemon outage. Cancellation is cooperative between runs.

The output contains the proposed diff and row outcomes. Protect it as repository data. The runner does not grant write or publication rights. Docker replay does not validate the rest of the checkout, its deployment environment or behavior beyond the supplied examples.

## Diagnostic execution and retries

Adding --retry to --expression --run-isolated authorizes at most two model calls and four Docker runs. It permits a failing but structurally validated first expression inside the same isolation boundary for diagnosis. Untrusted logs are never forwarded to the model. The successful CLI response can include the failed expression and example data. Protect it like the diff. This option grants no additional host or publication privileges.

## Multi-repository receiver

Use a trusted App configuration and a private registry and state directory outside every checkout. Grant write access to these files only to trusted administrators and the receiver as necessary. Do not mix the state directory with existing databases or use links. Per-project files and owner checks isolate application data within one trusted OS account. They do not protect against a malicious local administrator.

The receiver reloads grants before and after each GitHub API call and before committing an analysis. Removing an actor or project takes effect at the next check. A request already sent cannot be recalled. The file check and SQLite commit are separate operations. Revocation does not erase historical records or revoke GitHub credentials. For an immediate shutdown stop the receiver, revoke installation access in GitHub and secure or remove retained data under your retention policy. The registry is local and does not automatically track installation lifecycle events.
