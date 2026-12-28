# Phase 3 — Python agent layer

**Scope:** requirement understanding, codebase reasoning, architecture, dependency planning, and a proposed implementation artifact. The full stateful orchestrator, actual tool execution, parallel scheduling, approval binding, retries, rollback, metrics and release gates come in Phase 4. This phase does not edit or execute Java source.

Install the folder `agentic-orchestrator` alongside your already validated `url-shortener-service` in the working Git project (not inside it). Keep the existing Spring Boot application and PostgreSQL database unchanged.

## Step 1 — Verify Python, open VS Code

At the project root:
```sh
python3 --version
ls
cd agentic-orchestrator
python3 -m venv .venv
source .venv/bin/activate
python --version
```
Python 3.11+ is recommended. In VS Code open the `agentic-orchestrator` folder and select the virtual environment interpreter. The Python extension is helpful. No third-party Python dependencies are required for this phase.

## Step 2 — Run deterministic tests (no AI API required)
```sh
python -m unittest discover -s tests -v
python -m agentic_engineering.cli --provider fixture --scenario greenfield
python -m agentic_engineering.cli --provider fixture --scenario brownfield --service-dir ../url-shortener-service
python -m agentic_engineering.cli --provider fixture --scenario ambiguous
```

Expected statuses: PLAN_PROPOSED, PLAN_PROPOSED, WAITING_CLARIFICATION. The output is labeled fixture-test-only. Test fixtures prove validation and control flow, not actual model intelligence. No model was called, no code was generated or applied, and Java was not rebuilt by this pipeline.

## Step 3 — Real LLM option without a paid API
ChatGPT Plus is not an API credential. If permitted for your synthetic assessment project, run a local model through Ollama (download from https://ollama.com/download/mac). Install and start its local app. Check available memory; the 7B model download is approximately 4.7 GB and needs additional RAM for inference and context. A 3B model is smaller, generally lower quality, and may be more practical on a constrained Mac. Do not use company source or internal documents.

```sh
ollama --version
ollama pull qwen2.5-coder:7b
ollama list
python -m agentic_engineering.cli --provider ollama --scenario greenfield
```

For a smaller locally installed model use `--model qwen2.5-coder:3b`. The model adapter sends structured messages only to http://127.0.0.1:11434/api/chat with JSON mode, no redirects and no proxy. Model availability, speed and output quality on your Mac are not verified; if the model cannot meet contract validation, execution safely stops.

Live brownfield and ambiguity examples:
```sh
python -m agentic_engineering.cli --provider ollama --scenario brownfield --service-dir ../url-shortener-service
python -m agentic_engineering.cli --provider ollama --scenario ambiguous
python -m agentic_engineering.cli --provider ollama --scenario ambiguous   --clarification "Limit authenticated creation to 10 requests per minute per admin identity; return 429 when exceeded. Keep public redirects unchanged. Local single-instance limiter accepted."
```

Example developer proposal, **not applied**:
```sh
mkdir -p outputs
python -m agentic_engineering.cli --provider ollama --scenario brownfield --service-dir ../url-shortener-service --draft > outputs/brownfield-proposal.json
```
Inspect the output in VS Code. The model returns proposed full-file content with paths, operations and suggested tests. The model may be wrong, especially with partial file context. Validate diffs, compile/test, review and approve before any application. The CLI never writes Java files or executes model-supplied commands.

## Agent responsibilities
| Agent | Input | Validated output |
|---|---|---|
| Requirements | Synthetic requirement and optional clarification | Summary, acceptance criteria, assumptions, constraints, questions/status |
| Codebase impact | Requirement + bounded read-only inventory | Actual impacted paths, data flows and risks |
| Architecture | Requirement + impact report | Components, API/schema decisions and risks |
| Planner | Requirement + impact + design | Explicit acyclic task dependency graph; build, parallel validations, release join |
| Developer | Requirement + plan + architecture + source inventory | Proposed source files and test cases, no application |

Greenfield may be run with no existing service inventory; Brownfield must specify the service directory. The scanner reads bounded Java and SQL source, never .env or .git; it omits obvious credential literals but is not a complete secret scanner, so use only the synthetic assessment code. Contract validation is not a security scanner or quality guarantee. The input/output limits may truncate context and larger projects need a richer source retrieval strategy.

## Phase 3 verification
Test suite uses Python unittest with deterministic fixtures. The authoring environment ran all 12 tests successfully and ran the three fixture CLI scenarios. The actual local Ollama model was not installed or invoked in that environment. Real-model behavior, model availability, Java patch quality and Phase 4 orchestration remain pending. Keep this disclosure in the interview demo.

## Official reference
- https://docs.ollama.com/api/chat
- https://ollama.com/library/qwen2.5-coder:7b
