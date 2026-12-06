# Trivora: Build Plan

AI-powered autonomous operations system (hackathon entry).
Draft of 2026-12-05. Waiting for Partha's edits before Step 1 starts.

## Guiding principle

Go deep on **one complete self-healing loop** that works live: detect, diagnose, fix, verify, record. Don't spread effort across all eight "advanced capabilities". One reliable live recovery scores higher than many half-finished features.

## Step 1: Lock scope, demo target and architecture (about half a day)

- **Target app to monitor and break:** 3 small services (gateway, orders, payments) plus Postgres, in Docker Compose.
- **Failure injector:** CPU hog, memory leak, latency spike, service crash, bad deploy (a broken image version).
- **Suggested stack:**
  - Metrics: Prometheus (+ cAdvisor for container stats)
  - Logs: Loki (or a simple structured-log collector)
  - Ops brain: Python + FastAPI
  - AI: an LLM with tool-calling (Claude or whatever you have credits for)
  - Storage: Postgres for incidents, actions and audit log
  - Dashboard: Next.js
- **Deliverables:** a one-page architecture diagram and a written demo script covering 3 failure scenarios.

## Step 2: Build the closed loop end to end, one scenario first

1. **Detect:** statistical anomaly detection (EWMA or z-score) on latency, CPU, memory and error rate, with thresholds that tell normal noise apart from a real incident.
2. **Correlate:** group related alerts (same time window, dependent services) into one incident.
3. **Investigate (AI agent):** the LLM queries metrics and logs through tools, names the likely root cause and **cites the evidence** (metric values, log lines, dependency path).
4. **Plan the fix:** the AI picks from a **fixed list of allowed actions** only: restart container, scale replicas, roll back to the previous image, isolate a service. Each action has a risk level.
5. **Safeguards:** low-risk actions can run automatically. Risky actions need a human to approve them in the dashboard. The AI never runs arbitrary commands. Every action is written to the audit log and has a rollback path.
6. **Execute:** through the Docker API.
7. **Verify:** check health against an SLO for N minutes. If the fix fails, mark it failed and try the next-best action.
8. **Record:** incident, diagnosis, actions, outcome and timeline.

Get scenario 1 (the CPU hog causing high latency, from the brief) working end to end before adding the memory leak and the bad deploy.

## Step 3: Dashboard, safeguards and AI evaluation

- **Dashboard:** service health map, active incidents, root cause with its evidence, recommended action with an Approve or Reject button, incident timeline, audit log and recovery report.
- **Evaluation (required by brief section 5.1):** inject each failure scenario about 10 times and measure:
  - time to detect
  - root-cause accuracy (AI diagnosis vs. the failure that was actually injected)
  - time to recover
  - false alarm rate
  - share of fixes that succeeded on the first try
- Present the results as a table. It's the strongest evidence you'll have for the judges.
- **Optional extra if time allows:** an incident knowledge base. Past incidents and their fixes are retrieved to inform new diagnoses.

## Step 4: Cloud deployment and submission package

- Deploy the full stack on **one cloud VM** with Docker Compose. It's cheap, easy to reproduce and easy to explain.
- Write a short note on cost and scaling: today's cost per day, and how it would move to Kubernetes or a managed service at scale.
- Show how Trivora handles a failure of its own (for example, the ops brain restarting without losing incident state).
- **Submission items:** README with setup steps, architecture doc, AI implementation doc, a list of third-party components, the evaluation results, and a recorded backup demo video.

## Open questions

- Deadline and hours available
- Team size (1 to 4) and who owns which part
- Cloud provider and LLM credits available
