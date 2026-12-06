# AI implementation

## What the AI does, and what it does not

The AI is the **investigator and planner**. It does not detect (statistics do), does not execute (the ops brain does), and cannot run commands. Its only way to change anything is to hand back a plan that the ops brain validates.

## Model and calling pattern

- Model: Gemini via the `google-genai` SDK, default `gemini-3.5-flash-lite`, overridable with the `MODEL` environment variable. (`gemini-2.5-flash` returned 404 for new accounts when tested.)
- One investigation per incident, started 10 s after the incident opens. It is a tool-calling loop of at most 10 model turns (`ops-brain/agent.py`).
- Automatic function calling is disabled. The ops brain runs each tool itself and logs it, so every tool call appears in the audit log.

## Tools the agent can call

| Tool | Returns |
|---|---|
| `query_metrics(promql)` | An instant Prometheus query, per service |
| `get_logs(service, lines)` | Recent container log lines. Lines from the fault injector's own endpoint (`/chaos/`) are filtered out so the AI cannot read the answer off the access log. |
| `current_stats()` | p95 latency, error rate, CPU %, memory for every service |
| `deployments()` | The image tag each service is running (`v1` is good, `bad` is a broken release) |
| `submit_plan(root_cause, evidence, actions)` | Ends the investigation. `actions` is ranked best-first. |

## Guardrails

1. **Schema.** `submit_plan` declares `action` and `service` as enums.
2. **Server-side check.** Schema enums are advisory, so `submit_plan()` in `remediate.py` re-validates every action against `ACTIONS` and `SERVICES` and raises on anything else. The operator endpoint `POST /incidents/{id}/plan` goes through the same function. A request for `rm_rf` was rejected with HTTP 400 in testing.
3. **Risk gate.** Risk comes from the allow-list, not from the model: `restart_container` low, `rollback_image` medium, `isolate_service` high. Only low runs unattended.
4. **Verification.** Success is decided by measured metrics against fixed targets, never by the model's opinion.
5. **Audit.** Diagnosis, evidence, plan, each tool call, each approval and each outcome are recorded.

The system prompt tells the agent the topology (gateway to orders to payments to Postgres), to find the *actually faulty* service and not the ones merely slowed by it, to cite metric values and log lines, to prefer low-risk actions but to roll back a bad release rather than restart it.

## If the AI is unavailable

If the LLM call fails (no key, quota, network) the incident stays open and the failure is logged as `agent_error`. An operator can submit the same structured plan by hand with `POST /incidents/{id}/plan`, and everything downstream (risk gate, execution, verification, audit) works unchanged.

## Evaluation

`eval/run_eval.py` injects each fault 10 times into `orders`, waits for the incident, auto-approves any pending action, and records per run: time to detect, time to recover, whether the diagnosis names the right service and fault, whether the first action was the right one, and whether it worked first time. A separate 15-minute healthy period counts false alarms.

| Scenario | Detected | Detect (median) | Right cause | First-try fix | Recovered (median) |
|---|---|---|---|---|---|
| CPU hog | 10/10 | 19 s | 10/10 | 10/10 | 78 s |
| Memory leak | 10/10 | 14 s | 10/10 | 10/10 | 73 s |
| Bad deploy | 10/10 | 23 s | 10/10 | 10/10 | 85 s |

False alarms: 0 in 15 minutes.

### Read these numbers with the following in mind

- **"Right cause" is a keyword match** on the diagnosis text (the right service plus a fault-specific word), not a human judgement. In one early run a diagnosis named the bad image correctly but also invented a "100% CPU crash-loop"; keyword scoring would still count it.
- **Approvals are instant.** The harness plays the human, so recovery time for the bad deploy excludes real approval delay.
- **Easy, repeated faults.** Three fault types, always injected into one service, each with a clear signature. The `deployments` tool even exposes a tag literally named `bad`. This shows the loop works reliably; it does not show how it handles ambiguous failures.
- **Recovery time is dominated by verification.** About 60 s of the 73 to 85 s is the deliberate 25 s settle plus three samples, and the 10 s grouping wait.
- `cpu_hog` and `mem_leak` were run before two later fixes to the bad-deploy path (the injector and the error counter). Those fixes do not touch their code paths, but they were not re-run.
- Earlier attempts were discarded: runs invalidated by a broken Prometheus store, and by a fault injector that silently did nothing. Their causes and fixes are in the git history.
