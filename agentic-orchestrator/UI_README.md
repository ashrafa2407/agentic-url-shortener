# Agentic Engineering — Local Workflow Dashboard

A browser interface to the existing Python workflow CLI. No Streamlit, npm,
third-party UI libraries, or paid API credentials are required.

## Start

From the repository root:

```sh
cd agentic-orchestrator
source .venv/bin/activate
python -m unittest discover -s tests -v
python -m agentic_engineering.dashboard
```

Open http://127.0.0.1:8501 in your browser. Keep the terminal running.
Use `python -m agentic_engineering.dashboard --port 8502` if port 8501 is occupied.
The dashboard uses the same `.agentic-state` directory as the CLI by default;
existing runs remain available. A clean clone starts with no run history.

## Demonstration

1. Choose an engineering scenario. For your own requirement, choose **Custom
   requirement (analysis only)** and **Ollama**, then enter requirements.
   For an executable example, select URL validation, URL expiration,
   clarification/replanning, or the migration-only scope.
2. Select the live Ollama model (`qwen2.5-coder:3b`, or an installed compatible
   model) or the fixture provider. Fixture produces deterministic simulated
   agent outputs; it is not a live LLM.
3. Create the workflow, then start it. The UI polls the durable CLI state.
4. Read the requirements, impact, architecture and plan artifacts at the
   approval gate. Enter your reviewer name, confirm review, and explicitly
   approve or reject. Advance to the developer proposal.
5. Review source and provenance in **Artifacts**. Approve the exact change
   digest, then advance to the build, testing, policy and documentation stages.
6. Review the actual test evidence. Approve or reject release review, then
   advance to finalization if approved.
7. Use **Audit trail**, **Metrics**, **Reliability portfolio** and **Export
   evidence** to view and download observed results.

For the ambiguous executable scenario, use the supported scoped clarification
when prompted and advance the new revision. Custom analysis uses your own
clarification. Failed live executable workflows can offer an explicitly
selected fixture fallback; no live-model provenance is silently substituted.

## Prerequisites and safeguards

- Python 3.9+ with the existing orchestrator code and a clean Git repository
  containing the Spring Boot service. Executable scenarios retain the existing
  baseline file/content policies. Start a fresh run if the baseline changed.
- For live Ollama workflows: Ollama must be running and the selected model
  downloaded. For executable Java validation: Java 25, the Gradle wrapper,
  Docker running, and access to dependencies and PostgreSQL Testcontainers.
- The dashboard is bound only to 127.0.0.1. It is a single-user local tool,
  not an authenticated or hardened shared web application. Do not expose it
  through a reverse proxy, forwarded port or public network.
- Custom text is analysis-only. Existing reviewed execution scopes keep their
  allowlists, digest-bound approvals, build/test checks, isolated Git worktrees,
  and rollback behavior. No automatic merge, push or cloud deployment.
- The dashboard delegates every mutation to the real CLI and reads persisted
  workflow state. Only one dashboard command can run at a time; the CLI's
  existing file lock still applies. Wait for active commands to finish before
  stopping the server with Ctrl+C or running mutating CLI commands separately.
- Raw review artifacts and log tails are shown locally. Review exported
  evidence before sharing. Do not commit local state, credentials, or the venv.

## Verification

Five new Python tests cover input restrictions, single-job execution,
HTTP origin/session protection, and a real fixture CLI lifecycle through
clarification, re-planning, approval, rejection and evidence export.
They do not require Ollama or Docker and do not rerun the full Java workflow.
The Java service and existing CLI/policy code are unchanged.
