# Cost and scaling

## What it costs to run today (one VM, Docker Compose)

Measured on the demo machine with the full stack idle, traffic generator on:

| Container | Memory |
|---|---|
| prometheus | 217 MiB |
| cadvisor | 191 MiB |
| ops-brain | 71 MiB |
| orders, gateway, payments | 40, 24, 17 MiB |
| dashboard, postgres, traffic | 25, 18, 5 MiB |
| **Total** | **about 610 MiB** |

CPU is a few percent; cAdvisor is the busiest at roughly 8%. Images take about 3 GB on disk and the Postgres data after 49 incidents and 544 audit entries was 8 MB. A 2 vCPU, 4 GB, 30 GB VM has comfortable headroom, and the extra memory is mostly for building images.

**Daily cost = VM hourly price x 24 + LLM usage.** I have not put a price on either, because prices differ by provider and change. The VM cost is flat. The LLM cost is **per incident, not per hour**: an investigation is one short conversation (a few tool-calling rounds, then the final plan), and nothing is spent while the system is healthy. I have not measured tokens per incident. Incident counts on a real system would decide this line, so measure it with real traffic before quoting a number.

## How it would scale

| Concern | Today | At scale |
|---|---|---|
| Executor | Docker API on one host | Kubernetes API: restart = delete pod, rollback = `rollout undo`, isolate = apply a NetworkPolicy. The action list and risk gate stay the same; only `execute()` and `undo()` change. |
| Metrics | One Prometheus, one scrape job | Managed Prometheus (or Thanos/Mimir). Detection cost grows with the number of series, since each carries a small EWMA state. |
| Database | Postgres container with a volume | Managed Postgres |
| Ops brain | One instance | Needs leader election or sharding by service group so two instances do not act on the same incident; persist detector baselines (Redis or Postgres) so a restart does not blind it |
| Dashboard | Container behind an SSH tunnel | Put it behind SSO, and add authentication to the ops brain API |
| LLM | One call chain per incident | Rate limits and a fallback model; cache by incident fingerprint |
| Autonomy | Rollback and isolate need a human | Keep that; widen the auto-run set only where verification has a long clean record |

## Honest gaps

- No authentication on the ops brain API; protection today is binding to `127.0.0.1`.
- Detector baselines are in memory.
- The ops brain holds the Docker socket, which is root-equivalent on the host.
- The scaling table is a design sketch. Nothing beyond one host has been built or tested.
