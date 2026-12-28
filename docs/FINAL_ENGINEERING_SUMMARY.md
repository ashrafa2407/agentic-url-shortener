# Engineering summary — Agentic software engineering prototype

## Requirements and approach

The prototype addresses requirement normalization, impact analysis, architecture
and task decomposition, controlled implementation, build, tests, documentation,
reviewable release evidence and human governance. It deliberately keeps the
known-good URL shortener as a reproducible baseline. A new feature candidate and
a complete brownfield enhancement can be generated and validated separately;
ambiguous input explicitly pauses until a human selects a defined contract.

The separately validated model plan is not blindly executed. The control plane
uses an explicit, deterministic dependency graph; implementation waits for plan
and change approvals; build precedes independent test, policy and documentation
nodes, and a join binds evidence to candidate content hashes. Human release
approval is never model-granted. The scope of execution is deliberately bounded.
For the final extension, one runtime model file is composed with pinned AI-assisted
reference files and tests. This is transparent hybrid automation, not unrestricted
agent coding. The original migration workflow previously demonstrated fully
model-generated additive SQL.

## Architecture and decisions

| Component | Decision and rationale |
|---|---|
| Java API | Spring MVC + service + JPA repository; stable controller/service boundaries |
| Storage | PostgreSQL 16, Flyway versioned migrations, unique code constraint and row-lock click accounting |
| Agent adapter | Local Ollama JSON schemas; no redirects, bounded input/output, strict validation, timeout |
| Planning | Require full stage set, no cycles/unknown dependencies, final join; enforce policy edges |
| Orchestration | SQLite run/revision/tasks/events; deterministic DAG, concurrent ready tasks, manual resume |
| Code change | Detached worktree from committed baseline; pinned file hashes; exact allowlist and file provenance |
| Test gate | Fresh Gradle execution with no task/build cache reuse; real JUnit XML required, named baseline/feature tests |
| Governance | Approval hashes include revision, context and completed artifacts; explicit reviewer label |
| Risk | Bound retries, explicit fixture fallback, no silent provider switch; safe stop on interruption |
| Replanning | New requirement revision invalidates downstream artifacts and approvals, retains prior digests and events |
| Release | Candidate evidence hashes, human gate, no automatic merge or deployment |
| Metrics | Run durations including human wait; group success rate, retry/rollback counts, source restore MTTR |

## Actual prior validation

The user's local run logs established:
- Java baseline: nine tests passed (three API integration, six unit); manual creation,
  redirect, analytics, unauthorized access, deletion and inactive 410 behavior.
- Actual Ollama migration run: 15 of 15 workflow stages passed, zero retries;
  nine existing Java tests passed, zero failures/errors/skips, 23-second Gradle test
  execution. LLM task duration sum was 68.85 seconds; wall time 1,622.294 seconds
  including human review. The approved candidate was intentionally not merged.
- Fixture rollback: successful validation followed by intentional human rejection;
  one scoped rollback, event restored=true, only the generated V2 removed.
- Recorded local metrics are committed under `agentic-orchestrator/evidence/`.

The final extension is separately tested in Python with real temporary Git worktrees
and controlled test doubles. The authoring environment does not have JDK 25, Gradle
dependency access, Docker or Ollama. The new Java candidates must be actually built
and tested in the user's environment; expected test counts are not observed counts.
Use portable `evidence` exports from completed runs before reporting success.

## Trade-offs and limitations

- The project is a controlled local prototype. Model-generated plan tasks are
  validated artifacts mapped to fixed, executable governance stages, not arbitrary
  code or a dynamically synthesized task runner.
- Replanning is human-triggered before application and invalidates all stages rather
  than only the minimum affected descendants; preserves traceability.
- Explicit fallback uses deterministic fixtures and is not live-model generation.
  No uncontrolled shell commands are accepted. A failed build safely stops and
  rolls back source; no blind retry or automatic repair loop.
- Scope policy is intentionally exact/template-constrained. Reference assets
  require baseline hashes, so modifying the main Java source invalidates these
  scenarios. Keep main unchanged; new features are independent review candidates.
- Hash checks and worktrees are change isolation, not an operating-system sandbox.
  Trusted baseline, build scripts and local machine are prerequisites; SQLite audit
  is local and not tamper-proof or immutable. Human reviewer labels are not strong
  identity verification. No external audit sink or enterprise compliance attestation.
- Shared development bearer token and local HTTP only; production requires managed
  TLS, per-user credentials, authorization, abuse detection, rate limiting, full
  vulnerability/SBOM scan, observability, deployment gates and incident management.
- Clicks represent successful server redirect decisions, not visits. Per-URL row
  locking favors correctness over high-volume throughput.
- The expiry implementation allows past timestamps and preserves administrative
  active status separately from expiration. Exact boundary checks run before clicks
  in the row-locked transaction. Nullable schema change leaves existing rows valid.
- Testcontainers use disposable PostgreSQL; rollback is source-level, not a
  database recovery plan. Source restore MTTR is not production MTTR.
- No UI or deployment is provided; CLI is sufficient for all demonstrated scenarios.

## Submission checklist

1. Fresh clone with Java 25, Docker, supported Python and optional Ollama.
2. Run baseline and Python suites.
3. Run the scoped greenfield, brownfield and ambiguous workflows; review evidence.
4. Demonstrate a rejected release and safe fallback or bounded retry.
5. Export sanitized real evidence, verify no secrets/state in Git, and provide
   GitHub access and clear setup instructions to the reviewer.
