import threading, time
from fastapi import FastAPI
from common import SERVICES, db, init_db, sample, svc_containers
from detect import Ewma
from remediate import resume_interrupted, router

AI_TRIES, MISS_AFTER = 3, 3  # AI attempts; samples a service may be down before it counts as an outage
down = {}  # service -> consecutive samples with no running container
INTERVAL, WINDOW, SETTLE = 5, 60, 10  # sample period; alert join window; s of alerts before the AI is called
app = FastAPI()
app.include_router(router)
detectors = {}  # (service, metric) -> Ewma
investigating = set()
latest = {}  # last sample, served to the dashboard
# floor = smallest change worth caring about, min_abs = ignore below this regardless of z-score
CFG = {"latency_p95": (0.02, 0.15), "error_rate": (0.02, 0.1), "cpu_pct": (5, 60), "mem_mb": (10, 100)}


def record(svc, metric, value, z):
    """Correlate: join the open incident if its last alert is within WINDOW s, else open a new one."""
    with db() as c:
        row = c.execute("select id from incidents where status='open' and outcome is null and last_alert_at > now() - make_interval(secs => %s)", (WINDOW,)).fetchone()
        iid = row[0] if row else c.execute("insert into incidents default values returning id").fetchone()[0]
        c.execute("update incidents set last_alert_at=now() where id=%s", (iid,))
        c.execute("insert into alerts(incident_id,service,metric,value,zscore) values(%s,%s,%s,%s,%s)", (iid, svc, metric, value, z))


def check_running():
    """Metrics of a stopped container just vanish, so a dead service never trips the z-score. Alert on the container itself."""
    up = {c.labels["com.docker.compose.service"] for c in svc_containers()}
    for svc in SERVICES:
        down[svc] = 0 if svc in up else down.get(svc, 0) + 1
        n = down[svc]
        if n >= MISS_AFTER and (n - MISS_AFTER) % 6 == 0:  # repeat every 30 s so the incident stays open while it is down
            print(f"ALERT {svc} not running for {n} samples", flush=True)
            record(svc, "not_running", n, 0.0)


def dispatch_agent():
    """Call the AI once per incident, after SETTLE s so related alerts are grouped first."""
    with db() as c:
        ids = [r[0] for r in c.execute("""select id from incidents i where status='open' and started_at < now() - make_interval(secs => %s)
            and not exists (select 1 from diagnoses d where d.incident_id=i.id)""", (SETTLE,))]
    for iid in ids:
        if iid not in investigating:
            investigating.add(iid)
            threading.Thread(target=run_agent, args=(iid,), daemon=True).start()


def run_agent(iid):
    from common import audit
    for attempt in range(1, AI_TRIES + 1):
        try:
            from agent import investigate
            return investigate(iid)
        except Exception as e:  # rate limit, timeout, bad key... after the last try the operator can still POST /incidents/{id}/plan
            audit(iid, "system", "agent_error", f"try {attempt}/{AI_TRIES}: {e!r}")
            with db() as c:
                planned = c.execute("select 1 from diagnoses where incident_id=%s", (iid,)).fetchone()
            if planned or attempt == AI_TRIES:  # a plan already exists: retrying would duplicate its actions
                return
            time.sleep(10 * attempt)


def loop():
    global latest
    init_db()
    resume_interrupted()
    while True:
        t0 = time.time()
        try:
            snap = sample()
            latest = snap  # one reference swap: /status never sees a half-updated or changing dict
            for (svc, metric), v in snap.items():
                d = detectors.setdefault((svc, metric), Ewma(*CFG[metric]))
                z = d.update(v)
                if z is not None:
                    print(f"ALERT {svc} {metric}={v:.3f} z={z:.1f}", flush=True)
                    record(svc, metric, v, z)
            check_running()
            with db() as c:  # close incidents that went quiet
                c.execute("update incidents set status='closed', closed_at=now() where status='open' and last_alert_at < now() - make_interval(secs => %s)", (WINDOW,))
            dispatch_agent()
        except Exception as e:  # keep the brain alive through transient scrape/db errors
            print("loop error:", repr(e), flush=True)
        time.sleep(max(0, INTERVAL - (time.time() - t0)))


@app.on_event("startup")
def start():
    threading.Thread(target=loop, daemon=True).start()


@app.get("/incidents")
def incidents():
    with db() as c:
        rows = c.execute("""select i.id, i.started_at, i.status, i.outcome, count(a.id) from incidents i
            left join alerts a on a.incident_id=i.id group by i.id order by i.id desc limit 50""").fetchall()
    return [dict(zip(("id", "started_at", "status", "outcome", "alerts"), r)) for r in rows]


@app.get("/status")
def status():
    from common import svc_containers
    out = {s: {"image": None} for s in SERVICES}
    for c in svc_containers():
        out[c.labels["com.docker.compose.service"]]["image"] = c.attrs["Config"]["Image"]
    for (s, m), v in latest.copy().items():
        out[s][m] = v
    return out


@app.get("/audit")
def audit_log():
    with db() as c:
        rows = c.execute("select at,incident_id,actor,event,detail from audit_log order by id desc limit 60").fetchall()
    return [dict(zip(("at", "incident_id", "actor", "event", "detail"), r)) for r in rows]
