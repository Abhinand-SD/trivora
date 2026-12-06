#!/usr/bin/env python3
"""Inject each failure N times, let Trivora detect/diagnose/fix, and report the five brief metrics.
Run from the project root with docker access:  sg docker -c "python3 eval/run_eval.py --runs 10"
Pending approvals are auto-approved immediately (a stand-in for a human); the wait is recorded separately."""
import argparse, json, os, statistics, subprocess, sys, time, urllib.request
from datetime import datetime

OPS = "http://localhost:9000"
# scenario -> (inject args, keywords that make a diagnosis correct, expected first action)
SCENARIOS = {
    "cpu_hog":    (["cpu", "orders", "300"],    ("cpu",),                                   "restart_container"),
    "mem_leak":   (["leak", "orders", "150"],   ("memory", "leak"),                         "restart_container"),
    "bad_deploy": (["baddeploy", "orders"],     ("bad", "deploy", "image", "release", "version", "tag"), "rollback_image"),
}
TIMEOUT = 240
QUIET_TIMEOUT = 600  # s to wait for the previous incident to close before giving up


def api(path, post=False):
    return json.load(urllib.request.urlopen(urllib.request.Request(OPS + path, method="POST" if post else "GET", headers={"X-Ops": "1"}), timeout=10))


def ts(s):
    return datetime.fromisoformat(s).timestamp()


def latest_id():
    d = api("/incidents")
    return d[0]["id"] if d else 0


def wait_quiet():
    """Previous incident must be closed (60 s without alerts) so the next fault gets its own incident and diagnosis."""
    end = time.time() + QUIET_TIMEOUT
    while True:
        d = api("/incidents")
        if not d or d[0]["status"] != "open":
            break
        if time.time() > end:
            sys.exit(f"incident {d[0]['id']} is still open after {QUIET_TIMEOUT}s; fix the stack (./reset.sh) and rerun")
        time.sleep(3)
    time.sleep(15)


def reset_orders():
    subprocess.run(["docker", "rm", "-f", "trivoora-orders-1"], capture_output=True)  # same name-conflict workaround as the injector
    subprocess.run(["docker", "compose", "up", "-d", "--no-deps", "orders"], capture_output=True)
    time.sleep(10)


def one_run(name):
    args, keywords, expect = SCENARIOS[name]
    wait_quiet()
    prev = latest_id()
    t0 = time.time()
    subprocess.run([sys.executable, "injector/inject.py", *args], capture_output=True)
    iid, approved_at, wait_s, d = None, {}, 0.0, None
    while time.time() - t0 < TIMEOUT:
        time.sleep(2)
        if iid is None:
            if latest_id() > prev:
                iid = latest_id()
            continue
        d = api(f"/incidents/{iid}")
        for a in d["actions"]:
            if a["status"] == "pending_approval" and a["id"] not in approved_at:
                api(f"/actions/{a['id']}/approve", post=True)
                approved_at[a["id"]] = time.time()
        if d["outcome"]:
            break
    r = {"scenario": name, "incident": iid, "detected": iid is not None, "outcome": d and d["outcome"]}
    if d:
        tl = {t["event"]: ts(t["at"]) for t in d["timeline"]}  # first occurrence wins below
        for t in reversed(d["timeline"]):
            tl[t["event"]] = ts(t["at"])
        r["t_detect"] = ts(d["started_at"]) - t0
        ok = [ts(t["at"]) for t in d["timeline"] if t["event"] == "verified_ok"]
        r["t_recover"] = ok[0] - t0 if ok else None
        text = json.dumps(d["diagnosis"] or "").lower()
        r["diagnosis"] = d["diagnosis"] and d["diagnosis"]["root_cause"]
        r["rc_correct"] = bool(d["diagnosis"]) and "orders" in text and any(k in text for k in keywords)
        r["first_try"] = bool(d["actions"]) and d["actions"][0]["status"] == "succeeded"
        r["first_action"] = d["actions"][0]["action"] if d["actions"] else None
        r["right_action"] = r["first_action"] == expect
    if not r.get("t_recover"):
        reset_orders()  # unresolved: put the target back to a known-good state
    print(json.dumps({k: (round(v, 1) if isinstance(v, float) else v) for k, v in r.items()}), flush=True)
    open("eval/results.jsonl", "a").write(json.dumps(r) + "\n")  # survives an interrupted run
    return r


def quiet_period(minutes):
    wait_quiet()
    n0, end = latest_id(), time.time() + minutes * 60
    time.sleep(max(0, end - time.time()))
    return latest_id() - n0


def table(results, false_alarms, quiet_min):
    f = lambda xs: f"{statistics.mean(xs):.0f}s (median {statistics.median(xs):.0f}s)" if xs else "n/a"
    rows = ["| Scenario | Runs | Detected | Time to detect | Root cause correct | Right fix chosen | First-try fix | Recovered | Time to recover |", "|---|---|---|---|---|---|---|---|---|"]
    for name in SCENARIOS:
        rs = [r for r in results if r["scenario"] == name]
        if not rs:
            continue
        n = len(rs)
        pct = lambda k: f"{sum(1 for r in rs if r.get(k))}/{n}"
        rows.append(f"| {name} | {n} | {pct('detected')} | {f([r['t_detect'] for r in rs if r.get('t_detect') is not None])} | {pct('rc_correct')} | {pct('right_action')} | {pct('first_try')} | "
                    f"{sum(1 for r in rs if r.get('t_recover'))}/{n} | {f([r['t_recover'] for r in rs if r.get('t_recover')])} |")
    out = "\n".join(rows)
    if false_alarms is not None:
        out += f"\n\nFalse alarms: {false_alarms} incidents in {quiet_min} min of healthy traffic ({false_alarms / quiet_min * 60:.1f}/hour)."
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--scenarios", nargs="*", default=list(SCENARIOS))
    ap.add_argument("--quiet-minutes", type=int, default=0)
    a = ap.parse_args()
    for s in a.scenarios:
        for _ in range(a.runs):
            one_run(s)
    if a.quiet_minutes:
        open("eval/results.jsonl", "a").write(json.dumps({"false_alarms": quiet_period(a.quiet_minutes), "quiet_min": a.quiet_minutes}) + "\n")
    rows = [json.loads(l) for l in open("eval/results.jsonl")]
    results = [r for r in rows if "scenario" in r]
    fa = next((r for r in reversed(rows) if "false_alarms" in r), None)
    fa, a.quiet_minutes = (fa["false_alarms"], fa["quiet_min"]) if fa else (None, 0)
    md = table(results, fa, a.quiet_minutes)
    os.makedirs("eval", exist_ok=True)
    json.dump(results, open("eval/results.json", "w"), indent=1)
    open("eval/results.md", "w").write(md + "\n")
    print("\n" + md)
