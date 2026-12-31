# v0.1.0 · First prerelease

AutoMaintainer plans changes against static local examples, previews bounded patches and reviews a trusted calculator fixture. The local dashboard displays history, cancellation requests, approval stops and benchmark results. Planning and the five-issue demo need neither GitHub credentials nor a model.

The project is licensed under [Apache-2.0](../LICENSE). The two installation locks now contain the same 70 pins. Use a fresh environment when upgrading. SQLite stores normalized embeddings and NumPy scores all eligible symbols. Old Chroma collections are left untouched. Reindex from trusted source on the first semantic query. Existing execution snapshots remain compatible.

The [controlled experiment](../reports/phase13-repeat/report.html) scored 10/20 for the single mode and 18/20 per staged mode. The same ten tasks were repeated. Routing and retrieval effects overlap. These scores do not estimate success on arbitrary repositories.

## Security changes

Restart earlier dashboard instances to enable authentication. The CLI supplies the temporary password for user am. Git child processes use a restricted environment. Suspected credential exposure and selected instruction overrides trigger local controls. QA adds an opt-in Docker runtime with no automatic fallback. See [security boundaries](../SECURITY.md).

## Phase 42 release rehearsal

The 0.1.0 wheel contains the Python CLI, 39 package modules, metadata and Apache license. The guide, example data, helper scripts, lock files and React dashboard are checkout resources. For the dashboard use the editable installation and frontend build in the [README](../README.md). Run the following in a fresh Windows checkout with Git and Python 3.14 to check a normal installation before switching to development mode.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-core.lock
.\.venv\Scripts\python -m pip install --no-deps .
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -I scripts/check_install.py
.\.venv\Scripts\python -I scripts/demo.py
```

The check compares metadata, license bytes, console entry points, installed modules and dependency versions with the checkout. The five-issue demo uses a temporary database. The [rehearsal record](../reports/phase42/validation.json) identifies the local wheel by its checksum. Rebuilds can differ in archive metadata.

### Scope

- Local Qwen can propose restricted Python expressions. Opt-in Docker pytest compares the selected example table before and after the edit. One optional retry uses verified failures. Passing those rows does not establish accuracy on unseen inputs.
- Signed Sandbox deliveries and an explicitly authorized draft PR were demonstrated previously. The Sandbox draft still has no CI results for its head. Other branch runs cannot certify that draft.
- Multi-repository analysis uses separate SQLite files and read scopes. The local rehearsal simulated GitHub. Live multi-repository onboarding and live Langfuse are unverified. Keep these limitations visible in release communications.

### Hosted verification

All seven jobs passed for b0df706 on feature/sandbox-drafts. [Verify](https://github.com/SrCastaman/AutoMaintainer/actions/runs/52979456531) covered the Windows installation, demo, tests, dashboard build and Linux Docker job. [Continuous security](https://github.com/SrCastaman/AutoMaintainer/actions/runs/52979456516) passed dependency, secret, Bandit and both CodeQL gates. See the [commit-specific record](../reports/phase42/github.json). This does not certify the separate Sandbox PR.

### Main integration

The default branch advanced from 62d9994 to 8a813b1 without conflicts. [Verify on main](https://github.com/SrCastaman/AutoMaintainer/actions/runs/52981938036) and [Continuous security on main](https://github.com/SrCastaman/AutoMaintainer/actions/runs/52981938129) passed. The [integration record](../reports/phase42/main.json) also lists the first three Dependabot runs. Dependency update PRs are reviewed separately.

### Distribution

[Download v0.1.0](https://github.com/SrCastaman/AutoMaintainer/releases/tag/v0.1.0). The source ZIP contains the demo and guide. For the CLI alone, download the wheel and verify it against SHA256SUMS.txt. The release wheel uses Git line endings. Its digest differs from the earlier rehearsal build.

`0e212da809ba9c06643e3e8a5b659fab1cc1818a0116498a464b0c2521624d24  automaintainer-0.1.0-py3-none-any.whl`

Keep the original [security boundaries](../SECURITY.md) in place. Review [third-party declarations](dependencies.md) before redistribution.
