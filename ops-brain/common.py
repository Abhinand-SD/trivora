import os, time
from concurrent.futures import ThreadPoolExecutor
import docker, httpx, psycopg

PROM = os.environ.get("PROM", "http://prometheus:9090")
DB = os.environ.get("DATABASE_URL", "postgresql://postgres:trivora@postgres/trivora")
SERVICES = ("gateway", "orders", "payments")
dk = docker.from_env()


def db():
    return psycopg.connect(DB, autocommit=True)


def init_db():
    for _ in range(30):
        try:
            with db() as c:
                c.execute("""
                create table if not exists incidents(id serial primary key, started_at timestamptz default now(),
                  last_alert_at timestamptz default now(), closed_at timestamptz, status text default 'open', outcome text);
                alter table incidents add column if not exists outcome text;
                create table if not exists alerts(id serial primary key, incident_id int references incidents(id),
                  at timestamptz default now(), service text, metric text, value float, zscore float);
                create table if not exists diagnoses(incident_id int primary key references incidents(id),
                  at timestamptz default now(), root_cause text, evidence jsonb);
                create table if not exists actions(id serial primary key, incident_id int references incidents(id), pos int,
                  action text, service text, risk text, status text, result text, at timestamptz default now());
                create table if not exists audit_log(id serial primary key, at timestamptz default now(), incident_id int,
                  actor text, event text, detail text)""")
            return
        except psycopg.OperationalError:
            time.sleep(2)
    raise RuntimeError("postgres unreachable")


def audit(iid, actor, event, detail=""):
    with db() as c:
        c.execute("insert into audit_log(incident_id,actor,event,detail) values(%s,%s,%s,%s)", (iid, actor, event, str(detail)))
    print(f"AUDIT inc={iid} {actor} {event} {detail}", flush=True)


def prom(q):
    r = httpx.get(f"{PROM}/api/v1/query", params={"query": q}, timeout=5).json()["data"]["result"]
    return {x["metric"].get("service", "_"): float(x["value"][1]) for x in r if x["value"][1] != "NaN"}


def svc_containers():
    return [c for c in dk.containers.list() if c.labels.get("com.docker.compose.service") in SERVICES]


def container_stats(c):
    s = c.stats(stream=False)
    cpu, pre = s["cpu_stats"], s["precpu_stats"]
    dsys = cpu.get("system_cpu_usage", 0) - pre.get("system_cpu_usage", 0)
    dcpu = cpu["cpu_usage"]["total_usage"] - pre["cpu_usage"]["total_usage"]
    pct = dcpu / dsys * cpu.get("online_cpus", 1) * 100 if dsys > 0 else 0
    m = s["memory_stats"]
    mem = (m.get("usage", 0) - m.get("stats", {}).get("inactive_file", 0)) / 2**20
    return c.labels.get("com.docker.compose.service"), pct, mem


def sample():
    out = {}
    for svc, v in prom("histogram_quantile(0.95, sum by (le,service)(rate(http_request_seconds_bucket[15s])))").items():
        out[(svc, "latency_p95")] = v
    for svc, v in prom("sum by (service)(rate(http_errors_total[15s])) / sum by (service)(rate(http_request_seconds_count[15s]))").items():
        out[(svc, "error_rate")] = v
    cs = svc_containers()
    with ThreadPoolExecutor(len(cs) or 1) as ex:
        for svc, pct, mem in ex.map(container_stats, cs):
            out[(svc, "cpu_pct")], out[(svc, "mem_mb")] = pct, mem
    return out
