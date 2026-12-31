# Roadmap

Each phase depends on its predecessor. Initial status for all phases is NOT_IMPLEMENTED. See PROJECT_STATE.md for validated overrides.

### PHASE 0 — PROJECT INITIALIZATION

Objectives:

- Inspect the environment.
- Initialize the repository if necessary.
- Configure the Python project.
- Create an isolated development environment.
- Configure dependency management.
- Configure Ruff.
- Configure MyPy.
- Configure Pytest.
- Create initial project documentation.
- Create persistent development agent definitions.
- Create the roadmap.
- Define architectural principles.
- Define initial domain models.
- Configure .gitignore.
- Create .env.example.
- Create initial quality checks.

Acceptance criteria:

- The project can be installed locally.
- The Python package can be imported.
- A basic CLI command works.
- Initial tests run successfully.
- Formatting and linting checks pass.
- Type checking passes for implemented modules.
- Project state documentation exists.

### PHASE 1 — DOMAIN MODELS AND LOCAL ISSUE ANALYSIS

Objectives:

- Implement Issue data model.
- Implement Repository data model.
- Implement AnalysisResult.
- Implement ExecutionState.
- Implement agent result schemas.
- Implement LLM provider interface.
- Implement deterministic fake provider.
- Implement Issue Analyst.
- Implement local JSON issue loading.
- Implement local analysis CLI.
- Implement configurable validation.

Example target command:

automaintainer analyze --issue examples/issues/bug.json

Acceptance criteria:

- A local issue can be analyzed.
- Structured JSON output is generated.
- Invalid input is rejected.
- Ambiguous requirements are handled.
- Unsupported requests are handled.
- The entire phase works without API credentials.
- Automated tests verify actual behavior.

### PHASE 2 — LOCAL REPOSITORY INVESTIGATION

Objectives:

- Implement repository inspection.
- Implement Git metadata extraction.
- Implement safe file reading.
- Implement file filtering.
- Implement textual search.
- Implement initial symbol discovery.
- Implement context budgeting.
- Implement Code Researcher.
- Implement feasibility evaluation.
- Implement Solution Architect.
- Create a small trusted sample repository.

Example target command:

automaintainer plan \
  --issue examples/issues/bug.json \
  --repo examples/sample_repository

Acceptance criteria:

- The application identifies relevant files.
- The application produces an actionable plan.
- File references exist in the repository.
- Excluded files remain excluded.
- File access restrictions are tested.
- No source code is modified during planning.

### PHASE 3 — MULTI-AGENT ORCHESTRATION

Objectives:

- Integrate LangGraph.
- Implement shared workflow state.
- Connect the analyst, researcher and architect.
- Implement conditional transitions.
- Implement execution persistence.
- Implement unique execution IDs.
- Implement cancellation.
- Implement bounded retries.
- Implement failure classification.
- Implement preliminary policy checks.

Acceptance criteria:

- The workflow executes end to end locally.
- The workflow supports multiple outcomes.
- The workflow stops correctly when blocked.
- Failed executions do not create infinite loops.
- Execution status can be inspected.
- Workflow transition tests pass.

### PHASE 4 — REAL LLM INTEGRATION

Objectives:

- Implement the first real LLM provider.
- Add a second provider when justified.
- Implement structured output validation.
- Implement configurable model selection.
- Implement timeouts.
- Implement usage metadata.
- Implement cost estimation.
- Implement prompt templates.
- Implement provider error handling.

Acceptance criteria:

- Provider interfaces are interchangeable.
- Fake provider tests continue to work.
- No credentials are committed.
- Real provider calls are optional.
- Actual provider tests are clearly separated from mocked tests.

If credentials are unavailable, complete all independent
implementation work and document pending live validation.

### PHASE 5 — CODE MODIFICATION ENGINE

Objectives:

- Implement isolated Git workspaces.
- Implement local branch creation.
- Implement Developer agent.
- Implement structured code modification proposals.
- Implement validated patch application.
- Implement diff generation.
- Implement file modification restrictions.
- Implement change size limits.
- Implement workspace cleanup.
- Implement rollback.

Acceptance criteria:

- A trusted sample repository can be modified.
- The original working directory remains unchanged.
- The generated diff can be inspected.
- Unauthorized changes are rejected.
- Invalid patches fail safely.
- No changes are remotely published.

### PHASE 6 — TESTING AND SELF-CORRECTION

Objectives:

- Implement controlled test execution.
- Implement QA agent.
- Implement test result parsing.
- Implement baseline test collection.
- Implement execution timeouts.
- Implement failure feedback.
- Implement bounded implementation retries.
- Implement regression validation.
- Implement disposable execution environments.

Acceptance criteria:

- A known sample bug can be corrected.
- Tests demonstrate the original bug.
- Tests demonstrate the corrected behavior.
- An unsuccessful implementation triggers bounded feedback.
- Failed tests prevent publication.
- Infrastructure failures are distinguishable from code failures.

### PHASE 7 — INDEPENDENT REVIEW AND POLICIES

Objectives:

- Implement Code Reviewer.
- Implement Security Reviewer.
- Implement deterministic policy enforcement.
- Implement human approval states.
- Implement sensitive path checks.
- Implement final diff validation.
- Implement autonomy levels 0 through 2.
- Implement configuration file support.

Acceptance criteria:

- Review rejection prevents publication.
- Sensitive changes require approval.
- Restricted files cannot be modified.
- An LLM cannot override permission restrictions.
- All autonomy levels behave as documented.

### PHASE 8 — GITHUB READ INTEGRATION

Objectives:

- Implement GitHub App authentication.
- Implement FastAPI webhook endpoint.
- Implement webhook signature validation.
- Implement issue retrieval.
- Implement pull request retrieval.
- Implement delivery deduplication.
- Implement authorization checks.
- Implement bot event filtering.
- Implement dry-run processing.

Acceptance criteria:

- Valid webhook payloads are processed.
- Invalid signatures are rejected.
- Duplicate deliveries are ignored.
- Unauthorized commands are rejected.
- GitHub integration can be tested using fixtures.
- Live validation is documented separately.

### PHASE 9 — GITHUB AUTOMATED PUBLICATION

Objectives:

- Implement authorized remote branch creation.
- Implement commit creation.
- Implement remote push operations.
- Implement pull request creation.
- Implement progress comments.
- Implement execution summaries.
- Implement stale base validation.
- Implement duplicate publication protection.
- Implement authorized slash commands.

Acceptance criteria:

- An authorized issue can result in a new pull request.
- The original default branch remains untouched.
- The pull request links to its corresponding issue.
- Tests and reviews are included in the summary.
- Failed executions cannot publish code.
- Remote operations require explicitly configured authorization.

This phase represents the core MVP.

### PHASE 10 — PULL REQUEST AUTOMATION

Objectives:

- Implement pull request diff analysis.
- Implement automated code review.
- Implement inline review comments.
- Implement missing test suggestions.
- Implement authorized correction proposals.
- Implement authorized updates to eligible branches.
- Implement synchronization handling.
- Implement cancellation of outdated reviews.

Acceptance criteria:

- Pull requests can be reviewed automatically.
- Comments refer to actual changed lines.
- Duplicate review comments are prevented.
- External contributions default to review-only mode.
- Unauthorized changes are prevented.

### PHASE 11 — ADVANCED RAG

Objectives:

- Implement Tree-sitter parsing.
- Implement symbol-aware chunking.
- Implement embeddings.
- Implement ChromaDB.
- Implement incremental indexing.
- Implement hybrid search.
- Implement retrieval evaluation.
- Implement context relevance metrics.

Acceptance criteria:

- Relevant code can be retrieved semantically.
- Indexes update after repository changes.
- Repository contexts remain isolated.
- Retrieval quality can be measured.
- Baseline retrieval remains available for comparison.

### PHASE 12 — OBSERVABILITY AND MEMORY

Objectives:

- Integrate Langfuse.
- Implement local execution metrics.
- Implement token accounting.
- Implement cost reporting.
- Implement execution history.
- Implement repository-specific memory.
- Implement accepted solution tracking.
- Implement configurable retention.
- Implement data redaction.

Acceptance criteria:

- Agent executions can be traced.
- Costs and latency can be inspected.
- Historical decisions can be retrieved.
- Sensitive data is protected.
- The application works without external observability services.

### PHASE 13 — BENCHMARKING AND EXPERIMENTS

Objectives:

- Implement the single-agent baseline.
- Implement benchmark execution.
- Create reproducible maintenance tasks.
- Implement independent functional evaluation.
- Compare agent architectures.
- Compare retrieval strategies.
- Implement statistical summaries.
- Generate CSV, JSON and visual reports.

Acceptance criteria:

- Experiments can be reproduced.
- Baselines are comparable.
- Results are based on executed experiments.
- Failed and unsuccessful attempts remain visible.
- Limitations are documented.

### PHASE 14 — DASHBOARD

Objectives:

- Implement an optional web dashboard.
- Display repositories.
- Display active executions.
- Display agent timelines.
- Display execution history.
- Display generated diffs.
- Display test results.
- Display human approval requests.
- Display model consumption.
- Display costs.
- Display benchmark results.
- Support execution cancellation.

Prioritize usability, accessibility and clear technical information.

Do not begin dashboard development until the core workflow is stable.

### PHASE 15 — PUBLIC RELEASE PREPARATION

Objectives:

- Complete repository documentation.
- Complete installation instructions.
- Complete configuration reference.
- Create architecture diagrams.
- Create a reproducible demo.
- Create example issues.
- Create screenshots from actual functionality.
- Configure continuous integration.
- Complete contribution guidelines.
- Review dependency licenses.
- Prepare release notes.
- Perform final security review.
- Remove temporary development artifacts.
- Verify that no credentials are included.

Prepare the project for public GitHub publication.

Do not publish the repository externally without explicit owner
authorization.

Do not select a final legal license on behalf of the owner without
confirmation.

---

### PHASE 16 — DEPENDENCY REMEDIATION

Apply the approved Apache-2.0 license. Replace ChromaDB with SQLite and NumPy, preserve retrieval behavior and verify clean installs, audits and benchmark results.

### PHASE 17 — SECURITY HARDENING

Protect dashboard access, isolate trusted QA in an opt-in restricted container, screen untrusted inputs before inference, strengthen secret handling and verify policy boundaries.

### PHASE 18 — CONTINUOUS SECURITY

Run scheduled and change-triggered dependency, secret and static checks. Produce CycloneDX inventories. Configure Dependabot and document triage and activation.

### PHASE 19 — REAL GITHUB VALIDATION

Use the owner-designated sandbox for real repository reads, controlled local QA and authorized draft review. Distinguish public API, authenticated Git and GitHub App delivery. No merge or release.

## Phase 20 — Local Ollama webhook analysis

Acknowledge authorized work before local inference. Preserve deduplication, sensitive-data screening, deterministic PR checks and read-only policy. Record decisions and token counts without raw prompts.

## Phase 21 — Durable webhook queue and dashboard

Recover interrupted local inference after revalidating GitHub identity, authorization and content. Present screened Ollama conclusions in the authenticated dashboard. Preserve historical phase 20 rows.

## Phase 22 — Model-generated proposals and human review

Generate a structured local Ollama edit for the trusted calculator issue. Test that exact edit, independently review its diff and request an explicit human decision. No target execution or publication.

## Phase 23 — Python operator proposals

Extend local proposals to arithmetic and comparison errors across Python modules. Use bounded examples, isolated previews and an explicit human decision. Never execute target modules.

## Phase 24 — Conditional and multi-file proposals

Handle bounded Python branches and input guards. Verify each function and the combined preview before a single local decision. Recheck all inputs on approval. Do not execute target code or publish patches.

## Phase 25 — Approved Sandbox drafts

Check the approved live Sandbox calculator proposal against the current issue and main. Reuse an equivalent open PR or explicitly create a new branch and draft. Never merge, overwrite a branch or grant publication to webhooks.

## Phase 26 — Post-publication verification

Compare a trusted Sandbox creation report with the open draft, pinned revisions, parent and calculator-only change. Recheck both refs without credentials or writes.

## Phase 27 — Public CI and conflict checks

Extend the Sandbox draft audit with opt-in read-only checks for the pinned commit. Require positive CI evidence and a conflict-free result before signaling a successful check. Never merge.

## Phase 28 — Isolated Sandbox Actions trial

Observe a failing and passing arithmetic job on two separate revisions of a dedicated branch. Preserve main and the phase 25 draft.

## Phase 29 — Local CI failure diagnosis and proposed repair

Inspect a specific Sandbox revision on demand. Verify the phase 28 arithmetic failure, generate a bounded Qwen edit, recheck CI and local QA, and stop for human review. Keep publication disabled.

## Phase 30 — Signed Actions job dispatch

Queue a signed Sandbox workflow_job failure once, verify the GitHub job and push against the configured checkout, and invoke local CI repair in the background. Stop at human review. Track actual App delivery separately from signed local replay.

## Phase 31 — Local CI decisions in the dashboard

Present verified Sandbox arithmetic proposals, the failing examples and the local correction. Require confirmation and a fresh checkout check before a single local approval or rejection. Keep GitHub writes disabled.

## Phase 32 — Python proposals from pytest examples

Read a bounded literal parameter table from a local Python project, resolve the imported source, verify an operator change without executing repository code and bind approval to the test file.

## Phase 33 — Text, list and validation proposals

Support literal pytest input/output pairs for bounded single-argument Python transformations. Independently validate the selected operation, reject ambiguous tables and preserve local human review.

## Phase 34 — Combined business rules

Review Python predicates with three or four integer arguments. Verify one change to either comparison or their boolean connector against static examples. Require an unambiguous repair and a local human decision.

## Phase 35 — Nested fee decisions

Support Python if/elif/else trees with complete branch examples and one or two changed comparisons. Pin correct branches and require one unique local repair.

## Phase 36 — Filtered integer loops

Read static pytest examples for a single for loop. Verify a comparison and a sum or count accumulator, preserving human approval and repository isolation.

## Phase 37 — Capability audit

Trace the boundaries between analysis, proposals, QA and publication. Reproduce limits with controlled variations before expanding repair support. See [AM-066](reports/phase37/AUDIT.md).

## Phase 38 — Local expression generation

Allow Qwen to compose a replacement without enumerating solutions. Verify a bounded expression against static examples, bind the decision to the exact change, and replay the four phase 37 variants plus a compound formula. Isolated target execution remains a separate milestone.

## Phase 39 — Isolated pytest execution

Require explicit opt-in for real pytest replay of a validated expression pair. Compare the original with the proposed source in separate restricted Docker containers. Reject missing or inconsistent results before local review. See [trial evidence](reports/phase39/validation.json).

## Phase 40 — Bounded correction after isolated failures

Compare individual pytest rows, identify regressions and allow one opt-in model revision. Repeat the original and candidate checks before local review. See the [controlled trial](reports/phase40/validation.json).

## Phase 41 — Repository isolation and revocation

Support one GitHub App with a reloadable project and actor allowlist, per-event read permissions, separate delivery histories and revocation checks. Rehearse overlapping IDs and in-flight denial through signed local webhooks. [Evidence](reports/phase41/validation.json) uses simulated GitHub responses. Live onboarding of another repository and broader write permissions are outside this trial.

## Phase 42 — Release rehearsal

Check a fresh CLI installation, dependency inventories, local audits, the five-case demo and the dashboard. Record remaining hosted checks and distribution limits in the [release notes](docs/release-notes.md). No tag or publication.
