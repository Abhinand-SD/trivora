# Architecture

```mermaid
flowchart LR
  subgraph App["Target app (Docker Compose)"]
    GW[gateway] --> OR[orders] --> PAY[payments] --> PG[(Postgres)]
    TR[traffic generator] --> GW
  end
  PROM[Prometheus] -- scrapes /metrics --> App
  subgraph Brain["ops-brain (FastAPI)"]
    COL[Collect: Prometheus + Docker stats] --> DET[Detect: EWMA z-score]
    DET --> COR[Correlate into incident]
    COR --> AG[AI agent: tools + evidence]
    AG --> PLAN[submit_plan: allow-list check]
    PLAN --> RISK{Risk level}
    RISK -- low --> EXE[Execute via Docker API]
    RISK -- medium / high --> HUM[Wait for human approval]
    HUM --> EXE
    EXE --> VER[Verify against SLO]
    VER -- fail --> NEXT[Undo, try next action]
    VER -- ok --> REC[Record]
  end
  PROM --> COL
  COL -. container stats .-> App
  AG -- tool calls --> PROM
  AG -- LLM calls --> LLM[Gemini API]
  Brain --> DB[(Postgres: incidents, alerts, diagnoses, actions, audit_log)]
  EXE --> App
  DASH[Next.js dashboard] -- /api proxy --> Brain
  INJ[Fault injector] --> App
```

## Components

| Component | Role | Notes |
|---|---|---|
| gateway, orders, payments | The monitored app. Chain gateway to orders to payments to Postgres. | One image (`trivoora-app`), role set by `SERVICE`. Tag `v1` is good, `bad` fails every request. |
| Prometheus | Latency histograms and error counters | 5 s scrape. cAdvisor is deployed too, but its container labels were unusable here, so CPU and memory come from the Docker API. |
| ops-brain | The loop | `detect.py`, `main.py` (collect, correlate), `agent.py` (AI), `remediate.py` (actions, safeguards, verify), `common.py` |
| Postgres | System of record | Tables: `incidents`, `alerts`, `diagnoses`, `actions`, `audit_log` |
| Dashboard | Operator UI | Proxies `/api/*` to the ops brain, polls every 3 s |

## The loop in detail

1. **Detect.** Every 5 s, per service: p95 latency, error rate, CPU %, memory MB. Each series has an EWMA mean and variance. A sample is anomalous when its z-score is above 4 *and* above an absolute minimum (so tiny variance cannot make noise look huge). Three anomalous samples in a row raise an alert. The baseline freezes while a series is anomalous, so an incident never becomes the new normal.
2. **Correlate.** An alert joins the open incident if that incident's last alert was within 60 s, otherwise it opens a new one. An incident closes after 60 s without alerts.
3. **Investigate.** 10 s after an incident opens (so related alerts are grouped first) the agent is called once. It uses tools for metrics, logs, current stats and deployed image tags, then submits a diagnosis, evidence and up to three ranked actions.
4. **Safeguard.** `submit_plan` rejects any action or service outside the allow-list. Low-risk actions run immediately. Others sit in `pending_approval` until a human approves or rejects.
5. **Execute.** Through the Docker API: restart, recreate the container on the known-good image tag, or detach it from the network.
6. **Verify.** Wait 25 s (metrics use a 15 s window), then three samples 5 s apart must all be inside the targets. On failure the action is marked failed, an isolation is undone, and the next planned action is offered.
7. **Record.** Every step goes to `audit_log`; the incident gets an outcome of `resolved` or `unresolved`.

## Failure of Trivora itself

Tested by killing the ops brain with `docker kill` nine seconds into verifying a rollback, then starting it again:

- All incident, action and audit state is in Postgres, so nothing is lost. 49 incidents were still listed afterwards.
- On startup, actions left in `running` are re-verified (`resume_interrupted` in `remediate.py`). In the test it logged `resumed`, re-verified, and the incident ended `resolved`.
- Pending approvals survive too, since they are database rows.
- `restart: unless-stopped` brings the container back after a crash.

Limits: detector baselines are in memory, so for about 60 s after a restart a fresh fault is not detected. If the restart lands before an action executed, verification fails and the plan moves to its next action; the lost action is not retried.

## Security notes

All ports bind to `127.0.0.1`. The ops brain API is unauthenticated and can approve actions, so it must not be exposed. The ops brain mounts `/var/run/docker.sock`. Postgres uses a fixed password on an internal network that is not published; change it for anything beyond a demo.
