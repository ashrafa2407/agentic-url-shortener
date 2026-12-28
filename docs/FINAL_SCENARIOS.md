# Assessment scenario walkthrough (no UI)

Run from `agentic-orchestrator` after committing the final upgrade and confirming
that the Java baseline is clean. JDK 25 and live Docker are required for execution.
Start Ollama locally and pull the selected model for live runs. Do not run against
production repositories, credentials or databases.

## Common review and execution loop

Each `new` command creates a fresh run ID. Assign it manually:
```sh
RUN="PASTE_NEW_RUN_ID"
python -m agentic_engineering.workflow_cli advance "$RUN"
python -m agentic_engineering.workflow_cli show "$RUN" requirements
python -m agentic_engineering.workflow_cli show "$RUN" impact
python -m agentic_engineering.workflow_cli show "$RUN" architecture
python -m agentic_engineering.workflow_cli show "$RUN" plan
python -m agentic_engineering.workflow_cli show "$RUN" approve_plan
```

If and only if requirements, impact, architecture and plan satisfy your intent,
copy the current gate's digest:
```sh
python -m agentic_engineering.workflow_cli approve "$RUN" approve_plan --digest "PASTE_PLAN_DIGEST" --actor Reviewer
python -m agentic_engineering.workflow_cli advance "$RUN"
python -m agentic_engineering.workflow_cli show "$RUN" developer
python -m agentic_engineering.workflow_cli show "$RUN" approve_change
```

Inspect every change and the provenance map. Ensure no security/deployment
configuration, V1 or unauthorized paths are modified. For a valid proposal:
```sh
python -m agentic_engineering.workflow_cli approve "$RUN" approve_change --digest "PASTE_CHANGE_DIGEST" --actor Reviewer
python -m agentic_engineering.workflow_cli advance "$RUN"
python -m agentic_engineering.workflow_cli show "$RUN" apply
python -m agentic_engineering.workflow_cli show "$RUN" build
python -m agentic_engineering.workflow_cli show "$RUN" test
python -m agentic_engineering.workflow_cli show "$RUN" security
python -m agentic_engineering.workflow_cli show "$RUN" documentation
python -m agentic_engineering.workflow_cli show "$RUN" join
python -m agentic_engineering.workflow_cli show "$RUN" approve_release
```
Only approve when build, feature-specific test evidence, scope policy and join
are satisfactory. Each gate has a unique revision-bound digest.
```sh
python -m agentic_engineering.workflow_cli approve "$RUN" approve_release --digest "PASTE_RELEASE_DIGEST" --actor Reviewer
python -m agentic_engineering.workflow_cli advance "$RUN"
python -m agentic_engineering.workflow_cli show "$RUN" finalize
python -m agentic_engineering.workflow_cli metrics "$RUN"
```

A successful run is a local candidate, not an automatically merged release.
The `finalize` output identifies its worktree. Inspect that path using Git
(`git -C "<worktree>" diff`, `git -C "<worktree>" status --short`); new untracked
files appear in status as well as the workflow's stored diff/artifacts. Leave
main untouched to reproduce the other scenarios. Do not combine independent
reference candidates by copying over each other; they share an integration test file.

## Scenario A — Greenfield new feature

A new, independently scoped authenticated validation-only API, not a second
complete application. Existing baseline endpoints and schema must remain intact.
```sh
python -m agentic_engineering.workflow_cli new --mode greenfield_feature --scenario greenfield --provider ollama --model qwen2.5-coder:3b --repo ..
```
Perform the common review/execution loop.
The model fills a narrowly constrained controller skeleton, and a pinned
reference integration test is composed into the candidate. Policy accepts
only the known controller token sequence; generated arbitrary Java is rejected.
Expected evidence: 10 passing Java tests (existing nine + validation API test).
The endpoint returns normalizedUrl and HTTP 200, invalid input 400 and missing
auth 401; it never creates a database mapping.

## Scenario B — Brownfield full expiry

```sh
python -m agentic_engineering.workflow_cli new --mode expiry --scenario brownfield --provider ollama --model qwen2.5-coder:3b --repo ..
```
Perform the common loop.
Expected: eight scoped files (new V2, DTO/controller/domain/repository/service,
two amended test classes). Runtime LLM proposes the SQL; the rest is pinned
reference implementation and regression tests. V1 and security/configuration
remain intact. Optional expiry stored at microsecond precision, past expiries
allowed, UTC years 1 through 9999. At now >= expiry, active URL returns 410
EXPIRED_URL without incrementing clickCount. Inactive takes priority. Existing
management endpoints continue to expose URL metadata, active flag (administrative
state), analytics and deactivation. URLs without expiry are unaffected.
Expected evidence: 15 passing Java tests (nine baseline, three new service unit
tests and three new API integration tests). These counts are expected gates, not
claims of passed local tests until the workflow emits the XML evidence.

## Scenario C — Ambiguous requirement and replanning

```sh
python -m agentic_engineering.workflow_cli new --mode greenfield_feature --scenario ambiguous --provider ollama --model qwen2.5-coder:3b --repo ..
RUN="PASTE_NEW_RUN_ID"
python -m agentic_engineering.workflow_cli advance "$RUN"
python -m agentic_engineering.workflow_cli show "$RUN" requirements
```
Expected WAITING_CLARIFICATION; no plan or source application has occurred.
Choose the supported concrete contract as a human:
```sh
python -m agentic_engineering.workflow_cli revise "$RUN" --actor Reviewer --clarification "Use authenticated POST /api/v1/urls/validate; return normalizedUrl with 200, invalid URL with 400, missing token with 401; no persistence or authentication changes."
python -m agentic_engineering.workflow_cli show "$RUN" requirements --revision 1
python -m agentic_engineering.workflow_cli advance "$RUN"
```
Revision 2 re-runs requirements and downstream tasks; prior artifacts and event
digests remain, and no prior approval transfers. The supported scope is deliberately
explicit rather than allowing arbitrary execution. Complete the common loop
starting with reviewing the new plan. Expected feature tests match scenario A.
For freeform requirements use analysis mode; it cannot execute arbitrary code.

## Failure injection, retries, fallback, rollback

To safely exercise an unavailable model without changing real source, start a
migration-mode run with an intentionally nonexistent Ollama model name:
```sh
python -m agentic_engineering.workflow_cli new --mode migration --scenario brownfield --provider ollama --model deliberately-missing-assessment-model --repo ..
FAIL_RUN="PASTE_NEW_RUN_ID"
python -m agentic_engineering.workflow_cli advance "$FAIL_RUN"
python -m agentic_engineering.workflow_cli metrics "$FAIL_RUN"
```
A running Ollama server should reject the missing model; the guard permits at most
three model attempts (two retries), then safe stop, with no developer execution.
If your environment behaves differently inspect the failure evidence; do not claim
unobserved behavior. To opt into deterministic fallback (no actual LLM):
```sh
python -m agentic_engineering.workflow_cli fallback "$FAIL_RUN" --actor Reviewer
```
This is a NEW labelled fixture run, with no inherited approvals. Complete the common
loop using its new ID. No silent model fallback, no retry of arbitrary failed build.
At approve_release, append `--reject` instead of accepting. This automatically
restores approved source changes if candidate hashes match. Unexpected changes
block rollback for manual reconciliation; disposable test database only. The original
migration rejection and rollback have already been demonstrated on the user's Mac.

## Export evidence (without raw local paths/logs)

Use a distinct filename per run. Run only after the observed outcome:
```sh
mkdir -p evidence
python -m agentic_engineering.workflow_cli evidence "$RUN" > "evidence/run-$RUN.json"
python -m agentic_engineering.workflow_cli portfolio > evidence/portfolio.json
```

Review these JSON files before adding to Git. `evidence` includes approval and
artifact digests, provenance, observed test counts and revision lineage, not
raw source or Gradle logs. The portfolio separates modes and live/fixture.
Success rate uses terminal-run denominator including intentional rejection;
source restore MTTR is measured from task failure/rejection to successful
source restore, not a production outage. Null means no sample. Overall time
includes human waiting. No fabricated availability or performance metrics.

Optional: inspect any prior revision using `show RUN NODE --revision N`, and
full local trace using `events RUN`. State is excluded from Git. Review any
manual evidence extracts for private paths, tokens, and confidential material
before publishing.
