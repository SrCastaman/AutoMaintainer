# Contributing

Start with the [core installation](README.md#quick-start) in a fresh checkout. Read AGENTS.md, PROJECT_STATE.md, ROADMAP.md and TASKS.md. Use a focused branch and describe a reproducible issue, expected outcome and affected trust boundary. Keep domain types in Python, isolate external adapters and keep policy independent of model output.

Use synthetic fixtures and mocked network clients. Never execute arbitrary repository code or commit local databases, model caches, credentials or private traces. Add a regression test for bug fixes. Run these checks in the activated environment.

```powershell
python -m pip check
ruff check .
ruff format --check .
mypy src
python -m pytest -q
python scripts/demo.py
npm.cmd --prefix dashboard ci --ignore-scripts
npm.cmd --prefix dashboard run build
```

For dependency changes, update both Python locks together and verify the [security checks](SECURITY.md#continuous-security). Avoid adding real credentials even to examples. Core checks exercise SQLite retrieval with synthetic vectors and skip live inference. For UI changes run the [Edge smoke check](README.md#optional-local-dashboard) and check keyboard focus and mobile width. Follow SECURITY.md for sensitive findings. Include test evidence, skips, remaining limitations and documentation changes in the pull request. Never push to someone else's repository or merge automatically.
