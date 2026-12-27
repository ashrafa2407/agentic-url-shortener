# Agentic URL Shortener — Phase 1 Engineering Design
Status: Proposed baseline, ready for owner review. No application or agent code is implemented or tested in this phase.

## 1. Objective and scope
Build an end-to-end engineering workflow that turns a requirement into reviewable code, tests, documentation, and a release candidate. Demonstrate stateful orchestration, not merely AI-assisted coding. The URL shortener is the target application; the orchestrator is the engineering control plane.
Source: supplied three-page Interview Assignment: Build an Agentic Software Engineering System — URL Shortener, sections 1–7. The exact API, data model, stack, and recovery parameters below are proposed design choices, not employer-mandated specifications.

### Acceptance criteria for the prototype
- A new requirement produces a versioned plan, dependency graph, architecture, implementation patch, actual build/test evidence and final summary.
- Two or more read-only validation tasks can execute concurrently; release cannot continue before every required gate passes.
- Ambiguous requirements pause for clarification; upstream changes invalidate dependent artifacts and trigger a revised plan and approval when relevant.
- High-impact changes and release require explicit human approval tied to the plan or candidate revision.
- Failures produce bounded retries, a safe fallback or rollback, and a terminal safe-stop when recovery is unsuccessful.
- Persist state, task transitions, decisions, approval records, tool results and metrics; demonstrate recovery after restart.
- Demonstrate greenfield, brownfield and ambiguous scenarios using actual workspace artifacts.
- Deliver runnable local setup, architecture, tests, risk register and engineering summary. No external deployment is necessary for the prototype.

## 2. Selected stack and boundaries
| Layer | Proposed selection | Reason |
|---|---|---|
| Application | Java 21, Spring Boot 3.x, Maven | Familiar Java, REST and test ecosystem; pin compatible versions at scaffolding |
| Persistence | PostgreSQL + Flyway migrations | Durable URLs, uniqueness, transactions, schema history |
| Orchestrator | Python 3.11+, explicit graph executor, SQLite | Small inspectable scheduler; persistent workflow state; no heavy orchestration dependency |
| AI | Provider-neutral adapter to an authorized LLM API | Structured requirements, impact analysis, planning and patches; credentials excluded from Git |
| Tools | Git, Maven, Docker Compose, JUnit/Mockito, Pytest | Isolated changes, real build/test evidence and local reproducibility |
| Interface | CLI first; optional web dashboard | Prioritize mandatory behavior before presentation |
| Release | Local Git branch and reviewable artifacts only | No autonomous push, merge, production access or deployment |

The live LLM provider, exact dependency versions, and local model/API availability are unconfirmed. A clearly labeled deterministic test adapter may support reproducible tests but is not evidence of real LLM reasoning. Use live authorized agent calls for the primary demo. Do not transmit the internal assessment PDF, internal code, secrets or personal data to unapproved models.

## 3. Application requirements
### Greenfield baseline
- Authenticated demo administrator creates a short URL using a valid absolute HTTP/HTTPS URL. Reject malformed values, embedded credentials and oversized inputs. No outbound fetching of the submitted URL.
- Generate an eight-character cryptographically random Base62 code; unique database constraint is authoritative. Retry collisions at most three times, then return a controlled service error.
- Redirect publicly at GET /{code}; return 302 with Location when active, 404 for unknown, 410 for inactive. Record aggregate successful redirects, not IP addresses or user-agent data.
- Retrieve metadata and click count via authenticated APIs. Deactivate via authenticated DELETE (soft delete); deactivation is idempotent for an existing URL. No click increment for unknown/inactive codes.
- Atomically increment click count using a DB update that checks active status; use transactionally consistent redirect decisions. If persistence fails, return 503 rather than silently claiming success.
- Protect administrative endpoints with a demo API token stored outside Git; require TLS and stronger identity/ownership controls before production. Public redirect is unauthenticated by design.
- Keep health endpoint minimal; use structured logging and avoid logging original URLs with query strings, secrets or tokens.

### Proposed API contracts
All administrative endpoints require Authorization: Bearer <demo-admin-token>. Error body is consistent (code, message, requestId), no stack trace.
| Method and route | Success | Expected failures |
|---|---|---|
| POST /api/v1/urls with {"originalUrl":"https://example.com/article"} | 201, code, originalUrl, shortUrl, createdAt, active; Location points to resource | 400 invalid input; 401 unauthorized; 503 unavailable |
| GET /{code} | 302 + Location | 404 unknown; 410 inactive; 503 unavailable |
| GET /api/v1/urls/{code} | 200 metadata | 401; 404 |
| GET /api/v1/urls/{code}/analytics | 200 {"code":"...","clickCount":12} | 401; 404 |
| DELETE /api/v1/urls/{code} | 204 | 401; 404 |
| GET /actuator/health | 200 healthy, 503 unhealthy | No detailed internals to unauthenticated clients |

shortUrl uses an explicitly configured public base URL, not an untrusted Host header.
### Data model
url_mapping: id BIGINT primary key; short_code VARCHAR(8) NOT NULL UNIQUE; original_url VARCHAR(2048) NOT NULL; active BOOLEAN NOT NULL DEFAULT TRUE; click_count BIGINT NOT NULL DEFAULT 0 CHECK(click_count >= 0); created_at TIMESTAMPTZ NOT NULL. Brownfield adds nullable expires_at TIMESTAMPTZ. Store timestamps in UTC; use an injectable clock for expiry tests.
### Test criteria
Valid create/redirect; invalid scheme, malformed URL and embedded credentials rejected; unique code collision controlled; inactive/unknown redirects correct; parallel clicks counted without lost updates; unauthorized management rejected; persistence failures produce controlled errors; expiration boundary tests after brownfield change (now >= expiresAt is expired). Regression tests remain green. Do not introduce expiration before the greenfield baseline, so brownfield is a genuine change.

## 4. Architecture
```mermaid
flowchart TD
  H[Engineer / reviewer] --> O[Python orchestrator]
  O --> S[(SQLite workflow state)]
  O --> M[Authorized LLM adapter]
  O --> T[Restricted tool runner]
  T --> G[Isolated Git worktree]
  G --> J[Java URL shortener]
  J --> P[(PostgreSQL)]
  T --> V[Build / tests / policy checks]
  O --> E[Audit events and metrics]
  O --> R[Release candidate and engineering summary]
  H --> O
```
Application layers: controller -> service -> repository -> database. Orchestration layers: requirement/plan/architecture/impact/patch/review agents -> graph executor -> policy and approval engine -> tool adapters -> persisted events and artifacts. Model output is proposed data; it cannot itself grant permission or mark a test successful.

## 5. Execution graph and entry/exit gates
| Node | Depends on | Entry / exit condition |
|---|---|---|
| R: Analyze requirement | none | Input supplied / normalized requirement with measurable acceptance criteria; otherwise WAITING_CLARIFICATION |
| I: Analyze codebase | R | Known requirement / inventory, impacted files and baseline revision |
| D: Design | R, I | Baseline known / API, schema, constraints and risk decisions |
| P: Plan | D | Approved-ready design / acyclic graph, scoped tasks, dependencies and expected artifacts |
| A1: Approve design | P | Plan and artifact digest fixed / explicit reviewer decision bound to digest |
| C: Implement | A1 | Approval and write scope valid / patch in isolated worktree, candidate hash |
| B: Build | C | Candidate hash fixed / actual compiler and build exit status captured |
| T: Test | B | Successful build / unit and integration evidence |
| S: Security/policy | B | Same candidate hash / actual checks and risk review |
| U: Documentation | B | Same candidate hash / README, API and decision docs; writes isolated from source validation tasks |
| J: Synchronize | T, S, U | All required results refer to correct candidate revision / all gates pass; docs integrated and checked |
| A2: Approve release | J | Candidate bundle digest fixed / human approval for exact bundle |
| F: Finalize | A2 | All evidence and approval valid / release-ready manifest and final summary, no actual deployment |

T/S/U execute concurrently using read-only application snapshot or separate isolated artifact locations. No concurrent writes to the same files. Candidate changes invalidate stale evidence and approvals. Documentation-only integration must be checked to ensure application content hashes remain unchanged.
### Failure transitions
- Transient tool/model failure: retry up to two times after initial attempt, with backoff and timeout.
- Failed build/test: record evidence, route to remediation plan; limit to two remediation cycles per workflow revision. Re-run affected tasks and downstream gates. Require design reapproval if change increases scope or risk.
- Missing credentials or ambiguous intent: WAITING_CLARIFICATION/blocked, do not fabricate success. Fallback is human intervention.
- Disallowed command, secret exposure, denied approval, or exhausted recovery: stop, restore isolated candidate to a known checkpoint if safe; retain failed patch and logs for review.
- No destructive Git reset outside the owned worktree; never reset the user's source or deploy. Baseline DB remains untouched.

## 6. Persisted state and policies
Workflow states: CREATED, RUNNING, WAITING_CLARIFICATION, WAITING_APPROVAL, REMEDIATING, ROLLING_BACK, SUCCEEDED, FAILED, CANCELLED. Each task also records PENDING, READY, RUNNING, PASSED, FAILED, BLOCKED or INVALIDATED. SQLite tables: runs, requirement_revisions, tasks, edges, task_attempts, approvals, artifacts, events. Persist task inputs/outputs/digests, candidate commit, timestamps, decisions and tool exit status. On restart mark interrupted tasks for reconciliation before any retry; do not blindly repeat side effects. Approval includes actor, timestamp, decision and artifact digest. Failure details and secrets are redacted.
Run tools using fixed argument arrays and an allowlist, not free-form model shell execution. Restrict paths and symlinks to owned workspace, block dangerous commands and unrestricted network, limit time/output/attempts. Treat source content and model output as untrusted; prevent instructions embedded in data from overriding policies. Never allow agent to self-approve, access credential files, modify governance code, publish changes or bypass failed checks.
Dynamic replanning: store dependency references and input hashes; when requirements change, compute changed nodes plus transitive dependents, invalidate them, retain unchanged evidence only when hashes and tool configuration match, and reapprove changed plan/candidate. Example: changing expiry semantics invalidates schema/API design, implementation, tests, docs and release approval; unrelated baseline inventory may remain reusable.

## 7. Three demo scenarios
| Scenario | Input | Observable proof |
|---|---|---|
| Greenfield | Create short URLs, redirect and track click counts | Graph, approval, generated patch, build/test outputs, parallel task join, reviewable candidate |
| Brownfield | Add optional expiration timestamp; reject expired redirects with 410 | Actual previous commit, impact report, migration, clock boundary tests, regression tests, revised patch |
| Ambiguous | Make the service more secure and reliable | Workflow pauses; human specifies auth/rate-limiting/reliability acceptance criteria; revised dependency graph; changed approval digest; implemented scoped change and validation |

For ambiguous demo, propose confirming a bounded admin creation rate and explicit response 429, plus no click increment for invalid redirects; record whether a local-only limiter is accepted. For failure demonstration inject a known broken test patch in an isolated demo case; show real failing command output, remediation, bounded retries, gate denial and recovery/rollback. Do not present a scripted success event as actual validation.

## 8. Observability metrics
- Success rate = successful terminal runs / all terminal runs in a stated time window (report cancelled separately and define inclusion).
- End-to-end latency = terminal timestamp minus run creation; provide elapsed approval wait separately.
- Retry frequency = retry attempts / executed task attempts; report counts.
- Rollback frequency = runs with rollback / terminal runs; report counts.
- MTTR = mean time from detected recoverable failure to restored passing state; unresolved failures excluded and separately counted.
- Record event IDs, run/task/revision IDs, actor, timestamp, candidate/artifact digest, event type and outcome. Export audit/report JSON; local SQLite is traceable, not tamper-proof. Production would require immutable protected logs, identity, retention and monitoring.

## 9. Risks, trade-offs and open decisions
| Risk | Mitigation / limitation |
|---|---|
| AI generates unsafe or incorrect code | Scoped patches, deterministic checks, tests, human review; never assume model claims are verified |
| URL shorteners can enable phishing | Validate schemes, limit creation, establish safe usage and abuse controls; public redirects remain an intentional risk; no server-side fetch |
| Token leakage | Environment-managed secrets and redacted logs; demo shared admin token is not enterprise identity |
| State/store tampering | Local persistence for prototype; production requires authenticated access and protected logs |
| Dependency vulnerabilities | Approved offline/local tooling where available; record scanner evidence; if a required scanner cannot run, block release rather than claim pass |
| Time and cost | Core local CLI first; dashboard, EKS and AWS deployment optional |
| Model availability | Choose authorized API and credentials before live demo; mark offline adapter as simulated |
| Database/rollback | Worktree and isolated test database only; irreversible production migrations require explicit plan and human approval |

## 10. Next phase and completion gates
1. Confirm stack, model access, scope and local setup.
2. Scaffold Java microservice, baseline migrations, endpoints, tests and Docker Compose.
3. Establish baseline Git commit and executable test commands. This is the reference application; final demo must separately show actual greenfield generation or patching in the orchestrated run, not claim a manually created baseline was generated by agents.
4. Build orchestrator, persisted state, control plane, agent adapter and tool runner.
5. Run three scenarios and failure/recovery tests; collect actual evidence.
6. Package release-ready prototype with setup, architecture, decisions and engineering summary.

Phase 1 completion: this proposed design records the requirements, API, data model, graph, governance, scenarios, metrics and risk decisions. It awaits owner confirmation and environment/model selection. Implementation and tests are not yet performed.
