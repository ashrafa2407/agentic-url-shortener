# Final Validation Results

Results recorded from local workflow execution.

| Scenario | Provider | Status | Tests | Retries | Rollbacks | Revisions |
|---|---|---|---:|---:|---:|---:|
| Greenfield | ollama | SUCCEEDED | 10 | 0 | 0 | 1 |
| Brownfield | ollama | SUCCEEDED | 15 | 0 | 0 | 1 |
| Ambiguous | ollama | SUCCEEDED | 10 | 0 | 0 | 2 |
| Migration | ollama | SUCCEEDED | 9 | 0 | 0 | 1 |
| Failure | ollama | FAILED | - | 2 | 0 | 1 |
| Fallback | fixture | SUCCEEDED | 9 | 0 | 0 | 1 |
| Rollback | fixture | REJECTED | 9 | 0 | 1 | 1 |
