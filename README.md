# Trivora

An AI-powered autonomous operations system. It watches a small microservice app, detects faults, groups the alerts into an incident, has an AI agent find the root cause with cited evidence, applies a fix from a **fixed list of safe actions** (risky ones need a human to approve), and then verifies the fix against service targets before recording everything.

One complete loop, working live: **detect, correlate, diagnose, fix, verify, record.**

**Evaluation (30 injected faults):** 30/30 detected, 30/30 diagnosed correctly, 30/30 fixed on the first try, 0 false alarms in 15 quiet minutes. Median recovery 73 to 85 s. Details and caveats in [`eval/results.md`](eval/results.md) and [`docs/ai-implementation.md`](docs/ai-implementation.md).

## What is in the box

| Folder | What it is |
|---|---|
| `target-app/` | The app being monitored: gateway, orders, payments (one small FastAPI image run three ways) plus Postgres |
| `injector/` | Fault injector: CPU hog, memory leak, latency, crash, bad deploy |
| `ops-brain/` | Detection, correlation, AI investigator, safeguards, execution, verification (FastAPI) |
| `dashboard/` | Next.js dashboard: health chain, incidents, approve/reject, timeline, audit log |
| `eval/` | Evaluation harness and results |
| `docs/` | Architecture, AI implementation, third-party list, cost and scaling, demo script |

## Quick start

You need Docker with Compose, and a Gemini API key.

```sh
cp .env.example .env          # then put your key in GEMINI_API_KEY
./setup.sh                    # builds the good (v1) and broken (bad) service images
docker compose up -d --build
```

Open **http://localhost:3000**. Wait about 60 seconds first: the detector learns each metric's normal range before it will alert.

Break something:

```sh
python3 injector/inject.py cpu orders 120      # CPU hog on orders
python3 injector/inject.py leak orders 150     # memory leak (MB)
python3 injector/inject.py baddeploy orders    # deploy the broken image
```

Watch the dashboard. Low-risk fixes (restart) run automatically. Medium and high-risk fixes (roll back, isolate) wait for **Approve** in the dashboard.

Other commands:

```sh
./reset.sh                                                        # clean restart, keeps incident history
sg docker -c "python3 eval/run_eval.py --runs 10 --quiet-minutes 15"   # full evaluation (about 2 h)
```

Use `./reset.sh` rather than `docker compose down/up` after an automatic rollback. Compose cannot manage a container the ops brain recreated through the Docker API, and `reset.sh` removes the project's containers by label first. Postgres data lives in a named volume and is kept.

## Safety model

- The AI can only submit a plan made of `restart_container`, `rollback_image`, `isolate_service` on `gateway`, `orders`, `payments`. Anything else is rejected server-side.
- Risk levels: restart is **low** (auto-runs), rollback is **medium** and isolate is **high** (both need a human).
- Every action is verified against the service targets (p95 latency under 200 ms, error rate under 5%, CPU under 80%) three times in a row. A failed fix is undone where it can be, and the next action in the plan is tried.
- Every step is written to the audit log.
- All published ports are bound to `127.0.0.1`. The ops brain API has **no authentication** (it can approve actions), so on a server, reach the dashboard through an SSH tunnel: `ssh -L 3000:localhost:3000 user@host`.
- The ops brain mounts the Docker socket, which is root-equivalent on the host. Treat that container as trusted.

## Known limits

- Detector baselines are in memory. After an ops brain restart there is about a 60 s window in which a new fault is not detected. Incident state is not lost (see [`docs/architecture.md`](docs/architecture.md)).
- A detector learns whatever it sees. If the ops brain starts while a service is already failing, or the host disk fills and metrics stop arriving, the failing state can become its baseline and the next fault goes unnoticed for a few minutes. Restart the ops brain once everything is healthy and wait about 90 s. This happened during testing.
- Only `orders` was used as the fault target in the evaluation, and there are three fault types. 30/30 on a small demo app does not show how it copes with messier real failures.
- `scale_replicas` from the original plan is not implemented.
- Single ops brain instance, single host.
