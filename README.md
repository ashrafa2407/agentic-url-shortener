# Agentic URL Shortener

A Java 25 / Spring Boot 4 URL shortener with a Python agentic engineering control plane.
The application baseline is intentionally kept unchanged so isolated feature workflows
can be reproduced. No cloud service, paid API key, or graphical UI is required.

## Prerequisites

- Git, JDK 25, Docker Desktop (or compatible locally accessible Docker engine).
- Python 3.9+ (3.12 recommended). The orchestrator uses the Python standard library.
- Ollama and the `qwen2.5-coder:3b` model for live agent responses. Fixture mode is a
  deterministic test double and does not need Ollama.
- Internet access on first setup to download the committed Gradle wrapper distribution,
  Maven dependencies, PostgreSQL image and Ollama model (when selected).
- The Gradle wrapper is committed; a global Gradle installation is not needed.
  Versions in this repository: Gradle 9.9.4, Spring Boot 4.0.10, PostgreSQL 16.

Clone the repository using its GitHub HTTPS or SSH URL. For a private repository, the
reviewer must have access. From the clone root:

```sh
git status --short
java -version
docker info
cd url-shortener-service
./gradlew --version
./gradlew clean test
cd ..
```

Choose Java 25 as both the IntelliJ Project SDK and Gradle JVM. If needed, on macOS
set `JAVA_HOME=$(/usr/libexec/java_home -v 25)` and export it in your shell.
Tests use disposable PostgreSQL Testcontainers, not the application Compose database.

## Run the baseline REST API

From the clone root (do not overwrite an existing .env; use its existing database password):
```sh
if [ ! -f .env ]; then
    (umask 077; printf 'DB_PASSWORD=%s\nADMIN_TOKEN=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > .env)
fi
set -a
. ./.env
set +a
docker compose up -d --wait postgres
cd url-shortener-service
./gradlew bootRun
```

In another terminal, from the clone root, load the same local environment securely:
```sh
set -a; . ./.env; set +a
curl -i http://localhost:8080/actuator/health
curl -i -X POST http://localhost:8080/api/v1/urls \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"originalUrl":"https://example.com/article"}'
```

Copy the returned code:
```sh
CODE="REPLACE_WITH_RETURNED_CODE"
curl -i "http://localhost:8080/$CODE"
curl -i -H "Authorization: Bearer $ADMIN_TOKEN" "http://localhost:8080/api/v1/urls/$CODE/analytics"
curl -i -X DELETE -H "Authorization: Bearer $ADMIN_TOKEN" "http://localhost:8080/api/v1/urls/$CODE"
curl -i "http://localhost:8080/$CODE"
```

Expected responses: health 200 UP, create 201, redirect 302, analytics 200 with one
click, deactivate 204, subsequent redirect 410. Missing management token returns
401. Stop the application with Ctrl+C, then `docker compose down` from the root.
Do not delete volumes unless you deliberately want to remove their data.

## Run the engineering workflow (CLI)

```sh
cd agentic-orchestrator
python3 -m venv .venv
. .venv/bin/activate
python -m unittest discover -s tests -v
```

For actual model-backed analysis/development, install Ollama separately, start it
locally (default API 127.0.0.1:11434), and run `ollama pull qwen2.5-coder:3b`.
On an 8 GB Mac keep only one model active. For fixture mode skip Ollama.

Start one of the following supported scopes:

| Mode | Scenario | Executable result |
|---|---|---|
| `migration` | brownfield | Original additive V2 migration demo |
| `expiry` | brownfield | Complete optional-expiry API, schema, and tests |
| `greenfield_feature` | greenfield | New authenticated URL validation API and tests |
| `greenfield_feature` | ambiguous | Clarification and new revision before same bounded feature |
| `analysis` | greenfield/brownfield/ambiguous | Requirements, impact, architecture, plan; no application |

For the complete steps and approval commands see [Scenario walkthrough](docs/FINAL_SCENARIOS.md).
Example:
```sh
python -m agentic_engineering.workflow_cli new --mode expiry --scenario brownfield --provider ollama --repo ..
```
Copy the resulting run ID. Advance, read the artifacts, and approve each gate
explicitly. All proposed files and their origins must be reviewed before applying.
The workflow builds/tests a detached Git worktree under ignored `.agentic-state`.
It never automatically merges, pushes, or deploys. Reviewable candidates remain
there for inspection. The baseline must stay unchanged to replay the demos.

## Architecture and evidence

```mermaid
flowchart TD
  R[Requirement understanding] --> I[Impact]
  I --> A[Architecture]
  A --> P[Plan]
  R --> P
  I --> P
  P --> H1{Human plan approval}
  H1 --> D[Developer proposal and pinned reference code]
  D --> H2{Human change approval}
  H2 --> W[Apply in isolated Git worktree]
  W --> B[Gradle compile]
  B --> T[Regression and feature tests]
  B --> S[Scope and provenance policy]
  B --> O[Documentation artifact]
  T --> J[Join candidate-bound evidence]
  S --> J
  O --> J
  J --> H3{Human release review}
  H3 --> F[Reviewable candidate]
  H3 -->|Reject| RB[Scoped rollback]
  R -->|Needs clarification| C[Human revision]
  C --> R
```

- [REST API reference](docs/API.md)
- [Final engineering summary, controls, and known limitations](docs/FINAL_ENGINEERING_SUMMARY.md)
- [Reproducible scenario walkthrough, metrics, fallback and evidence](docs/FINAL_SCENARIOS.md)
- [Original detailed engineering design](docs/PHASE_1_ENGINEERING_DESIGN.md)
  (historical; current README supersedes original tooling and proposed future scope).
- Existing, recorded migration success and rollback metrics are in
  `agentic-orchestrator/evidence/`. Newly executed verdicts should be exported only
  after local validation using the `evidence` command.

## Boundaries

This is a local, controlled prototype, not a universal autonomous coding system.
The model's plan is reviewed evidence; a deterministic executable graph enforces
governance. The new feature workflows compose one model-generated, tightly
constrained file with pinned, AI-assisted reference code/tests. Fixture mode only
simulates model responses. Java commands and validation are real on the reviewer's
machine. Source rollback is not production database rollback. The local SQLite audit
records hashes and lineage but is not tamper-proof against a privileged operator.

The API uses a development shared bearer credential and a loopback HTTP server.
Production would need TLS, strong identity/authorization, abuse controls, external
audit retention, comprehensive security scanning, operational monitoring and an
execution sandbox. Do not run model-generated unrestricted code or use production
credentials/databases with this prototype. No UI is required by the assignment.

**Validation status:** historical baseline and migration tests passed on the user's
Mac. The final extension's Python tests and real temporary Git worktree tests were
validated separately; its new Java feature verdicts must be obtained by actually
running the workflows on JDK 25 with Docker before claiming they have passed.

- [Final Validation Results](docs/FINAL_VALIDATION_RESULTS.md)
