# Phase 4 — persistent workflow and controlled execution (first slice)

This is an **add-on** for the existing Phase 3 Python package, not a replacement.
Extract it inside `agentic-orchestrator` without overwriting existing files.
Keep the locally corrected `agents.py` and `model.py` and your Java 25 baseline.

## Scope and limitations

- Model-backed requirement, impact, architecture, plan and developer artifacts are separate from the deterministic executable dependency graph.
- SQLite persists run state, task attempts, artifact hashes, approval decisions, revisions and event history.
- Three explicit human approvals bind the current revision and completed output to a SHA-256 digest.
- Independent test, scoped security-policy, and documentation tasks may run concurrently after build. Release requires the join and explicit approval.
- Model contract failures can be retried up to three total attempts per node. Requirements can be revised before application; prior history remains. Interrupted execution stops rather than blindly re-running.
- The first executable workflow is restricted to exactly one additive migration: create `V2__add_url_expiration.sql` with `ALTER TABLE url_mapping ADD COLUMN expires_at TIMESTAMPTZ;`.
- Change is applied only in a detached Git worktree under local state, not to the main working copy. Existing Gradle compile and integration tests run in that candidate.
- The test gate checks actual Gradle exit status and JUnit XML counts, including a non-skipped URL API integration suite. No claim of a passed test until these checks succeed.
- Rejected release or failed validation triggers a scoped rollback: only the matching approved migration is removed. Unexpected changes require manual reconciliation; this is not a general-purpose sandbox, database rollback, vulnerability scanner or production deployer.
- This does **not** implement the full Java expiry behavior, execute arbitrary greenfield plans, or deploy a release. Analysis mode supports greenfield/brownfield/ambiguous proposals without applying code. Fixture mode uses deterministic simulated agent outputs, not an LLM.
- Run only against your trusted assessment repository, with local Docker and disposable Testcontainers databases. Do not use production credentials or a production database. State stores model outputs and build logs locally; never commit it.

## Prerequisites

From your existing `agentic-orchestrator` working directory in VS Code:
- Activate your existing Python virtual environment.
- Have Git, Java 25, the committed executable Gradle wrapper, Docker Desktop running, and Ollama with `qwen2.5-coder:3b` available for real-model mode.
- Check that the Java baseline is committed, including `gradlew`, wrapper jar/properties, and V1. Do not commit secrets or generated build outputs.
- Ensure local workflow state is ignored:

```bash
grep -qxF '.agentic-state/' .gitignore || printf '\n.agentic-state/\n' >> .gitignore
git check-ignore -v .agentic-state/
python -m unittest discover -s tests -v
git status --short
```

## 1. Deterministic dry run (no model)

```bash
python -m agentic_engineering.workflow_cli new --mode migration --scenario brownfield --provider fixture --repo ..
```

Copy the reported `id` into your terminal (replace the example):

```bash
RUN="PASTE_RUN_ID"
python -m agentic_engineering.workflow_cli advance "$RUN"
```

Review the plan:

```bash
python -m agentic_engineering.workflow_cli show "$RUN" plan
python -m agentic_engineering.workflow_cli status "$RUN"
```

The plan waits for `approve_plan`. Copy its exact `approval_digest` from status; approve only after reading the plan.

```bash
python -m agentic_engineering.workflow_cli approve "$RUN" approve_plan --digest "PASTE_DIGEST" --actor Ashrafa
python -m agentic_engineering.workflow_cli advance "$RUN"
python -m agentic_engineering.workflow_cli show "$RUN" developer
```

The fixture run has now produced a simulated proposal. Stop here if you only want to check the first two gates. For end-to-end local validation, review the exact SQL and approve the next gate. Use the correct new digest each time.

```bash
python -m agentic_engineering.workflow_cli approve "$RUN" approve_change --digest "PASTE_NEW_DIGEST" --actor Ashrafa
python -m agentic_engineering.workflow_cli advance "$RUN"
```

Docker must be running for the integration tests. Build/test logs are captured in the workflow artifacts; this may take several minutes.

```bash
python -m agentic_engineering.workflow_cli show "$RUN" apply
python -m agentic_engineering.workflow_cli show "$RUN" build
python -m agentic_engineering.workflow_cli show "$RUN" test
python -m agentic_engineering.workflow_cli show "$RUN" security
python -m agentic_engineering.workflow_cli show "$RUN" documentation
python -m agentic_engineering.workflow_cli show "$RUN" join
```

If all checks pass, the CLI will wait at `approve_release`. Approve only after reviewing the evidence and SQL. This marks a local review candidate; no commit, push, merge or deployment is performed.

```bash
python -m agentic_engineering.workflow_cli status "$RUN"
python -m agentic_engineering.workflow_cli approve "$RUN" approve_release --digest "PASTE_RELEASE_DIGEST" --actor Ashrafa
python -m agentic_engineering.workflow_cli advance "$RUN"
python -m agentic_engineering.workflow_cli show "$RUN" finalize
python -m agentic_engineering.workflow_cli metrics "$RUN"
```

## 2. Actual local model run

After the fixture run works, start a separate run. Repeat the same review and approval steps with the new run ID and new approval digests.

```bash
ollama list
python -m agentic_engineering.workflow_cli new --mode migration --scenario brownfield --provider ollama --model qwen2.5-coder:3b --repo ..
```

The real 3B model can still misinterpret tasks or time out; the migration policy rejects anything beyond the exact additive statement. Inspect `events` and `status` if stopped.

## 3. Clarification and analysis-only workflow

```bash
python -m agentic_engineering.workflow_cli new --mode analysis --scenario ambiguous --provider ollama --repo ..
# Assign the new run ID to RUN; then advance.
python -m agentic_engineering.workflow_cli advance "$RUN"
python -m agentic_engineering.workflow_cli show "$RUN" requirements
```

If the requirements node requests clarification, answer the actual questions and create a new revision:
```bash
python -m agentic_engineering.workflow_cli revise "$RUN" --clarification "PASTE ANSWERS TO THE QUESTIONS" --actor Ashrafa
python -m agentic_engineering.workflow_cli advance "$RUN"
```

Analysis can reach approval of the plan but never applies code. The migration mode always has the same restrictive SQL execution policy. The fixture ambiguous scenario is static and cannot reason about a revision.

## 4. Evidence, reject and resume

```bash
python -m agentic_engineering.workflow_cli events "$RUN"
python -m agentic_engineering.workflow_cli metrics "$RUN"
python -m agentic_engineering.workflow_cli status "$RUN"
```

To reject a pending gate, use its actual gate and digest and append `--reject` to the approval command. Restarting the terminal does not lose state; reuse the same working directory and run ID. Do not delete active state/worktrees. To inspect remaining candidates use `git worktree list`. Clean up only after reviewing/saving relevant evidence and using Git worktree removal on the exact owned path.

## 5. Git checkpoint

After verifying the Python workflow tests and reviewing the changes:
```bash
git add agentic_engineering/workflow.py agentic_engineering/operations.py agentic_engineering/workflow_cli.py tests/test_workflow.py PHASE_4_README.md .gitignore
git diff --cached --stat
git commit -m "Add persistent approval-gated engineering workflow"
git push origin main
```

The CLI and original Phase 3 commands remain available. No new Python dependency is needed (Python standard library only for the workflow add-on).

## Packaging validation

The nine new tests exercise state persistence, approvals, retries, clarification revision, parallel scheduling, interruption handling, rollback and migration policy. The Git-worktree test uses a real temporary Git repository. Scheduler test doubles do not run an actual LLM or Gradle. Host compatibility checks also used the original Phase 3 package; local modifications and actual Gradle/Docker/Ollama execution must be verified on your Mac.
