# Demo script (three scenarios)

**Before you start:** stack up for at least 60 s (`docker compose ps`), dashboard open at http://localhost:3000, `.env` has a valid key. Between scenarios wait until the incident list shows the previous one as closed (about a minute after recovery).

The dashboard status line should read "All services healthy". Say: *"This is a three-service app. Trivora is watching it. I am going to break it three different ways."*

## 1. CPU hog (about 90 s, fully automatic)

```sh
python3 injector/inject.py cpu orders 300
```

- About 20 s: an incident opens, orders turns red and the gateway turns amber or red.
- Point at the root cause and its evidence (orders CPU near 100%, latency up on orders and gateway).
- Point at the fix list: **restart container**, low risk, runs on its own.
- About 75 s: "Fixed it", status returns to healthy. Show the recovery time.

*Say:* a downstream service being slow makes the one in front look slow too; the AI named orders, not the gateway.

## 2. Memory leak (about 90 s, fully automatic)

```sh
python3 injector/inject.py leak orders 150
```

Same flow. Show the memory figure in the evidence. The fix is again a restart, since memory returns to normal.

## 3. Bad deploy (about 100 s, needs one click)

```sh
python3 injector/inject.py baddeploy orders
```

- About 20 s: error rate 100%. Latency does *not* spike here, which is why error rate is monitored separately.
- The AI checks the deployed image tag and the logs, and names the bad release.
- **The approval banner appears** at the top: "Roll back to last good image on orders needs your approval (medium risk)". A restart would not fix a bad release, so the AI chose rollback, and a human has to approve it.
- Click **Approve**. Orders is recreated on the good image, three verification samples pass, status goes green.

*Say:* the AI never runs a command. It picks from three actions, and only the safe one runs by itself.

## Then show

1. **Timeline and audit log** (collapsed at the bottom): every tool call, the approval, the verification.
2. **Evaluation:** `cat eval/results.md`. 30 injected faults, all detected, diagnosed and fixed first time, no false alarms in 15 minutes.
3. **Failure of Trivora itself** (optional, about 90 s): during scenario 3, after clicking Approve, run `docker kill trivoora-ops-brain-1; sleep 5; docker start trivoora-ops-brain-1`. The incident resumes and resolves. Incident history is intact.

## If something goes wrong

- Nothing happens after an injection: the detector is still warming up (about 60 s after any restart). Wait and inject again.
- The AI step shows `agent_error`: the API key or quota is the problem. Submit a plan by hand with `POST /incidents/{id}/plan`; the rest of the loop works as normal.
- Stack in a strange state: `./reset.sh`.
- Record a backup take of all three scenarios beforehand.
