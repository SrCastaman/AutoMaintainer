# AM-066 · Capability audit at 4845464

**Decision.** Suitable for a supervised demonstration. A general repository maintainer is still unproven. Keep the Sandbox allowlist, local approval and explicit publication command. This phase changes no runtime permissions or repair rules.

## Where each workflow ends

| Entry | Evidence and implementation | Boundary |
| --- | --- | --- |
| Local issue | workflow.execute can finish with an architect plan. The CLI can opt into Ollama and hybrid retrieval. | COMPLETED does not imply a patch. The proposal path starts its own default FakeProvider plan. |
| Signed GitHub events | webhook_analysis.run_job analyzes issues and reviews. The special CI route checks the repository, workflow and checkout. See [live delivery](../phase30/live.json). | A matching workflow failure can produce a local proposal. Arbitrary jobs and unrelated repositories are outside this route. |
| Local proposal | pytest_cases.extract reads literal examples. proposals.collect constrains candidates before Qwen responds. The verifier checks supported operations, branches and loops. | Static FAIL/PASS describes evaluated examples. No target pytest suite ran. The separate calculator QA runner is limited to fixed fixtures, including in Docker mode. |
| Human review | The local dashboard displays persisted runs. ci_panel.verify distinguishes CI proposals from Sandbox publication records. | Local approval records a decision. A CI proposal cannot be passed directly to drafts.approved for publication. Protect local databases and retained diffs as repository data. |
| Draft PR | [CLI publication](../phase25/validation.json) used a dedicated approved calculator proposal and explicit authorization. drafts rechecks the issue and base. | One controlled Sandbox workflow. No automatic merge or proof of general publishing support. |

## Reproduce the boundary

From a development checkout with the project installed, run `python scripts/audit_scope.py` for offline probes. Add `--ollama` with local qwen2.5:7b for the [recorded trial](scope.json). The script uses temporary files and a disposable store. WAITING_FOR_APPROVAL describes the observed state before cleanup. There is no outstanding user action.

All four English variants located eligibility.py. For the direct comparison, two equality cases failed initially. Qwen selected >= and all five static examples matched. Adding a future import or storing the expression in a local variable stopped candidate collection. Aliasing the imported function stopped example extraction. The script labels the rejecting stage for these fixtures. It does not diagnose every possible ValueError.

Two separate controls stopped earlier. The Spanish wording needed clarification under default triage. The sensitive request correctly required approval. Neither tests Qwen's language ability. These are deliberately selected variations of one bug, not an independent sample. Previous curated demonstrations and prompt iterations cannot estimate success on unfamiliar projects.

## Release evidence and gaps

The read-only command `automaintainer sandbox-audit reports/phase25/validation.json --ci` found draft #3 open, matching the expected change, without conflicts, check runs or commit statuses. NO_CHECKS correctly failed the gate. The [failure](../phase28/FAILED.json) and [success](../phase28/PASSED.json) belong to a separate branch. No remote writes or new webhook deliveries were requested.

Both lock checks and inventories matched (70 Python and 104 npm components). pip check passed. pip-audit 2.10.1 on requirements.lock and npm audit on the dashboard lock reported no known vulnerabilities at check time. These checks do not cover undisclosed issues or prove isolation. Hosted scans, fresh-machine installation, live telemetry and an end-to-end run on an unfamiliar repository were not revalidated.

## Recommended sequence

1. Separate planning, candidate rejection, static examples and executed tests in public results. Evaluate broader changes on held-out repositories with a documented baseline.
2. Before running target tests, require explicit authorization and disposable isolation with no credentials, network or host writes and bounded resources.
3. Require baseline reproduction, regression checks and bounded retries. Verify CI on the actual PR head.
4. Test repository isolation and permission revocation before extending the allowlist. Rehearse a clean install and rerun release checks on the final commit.
