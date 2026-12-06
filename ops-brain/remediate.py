"""Fixed action list, risk-gated execution, verification against an SLO, audit trail. The AI can only name entries of ACTIONS."""
import threading, time
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from common import SERVICES, audit, db, dk, sample



def require_ops_header(x_ops: str = Header(None)):
    """A custom header forces a CORS preflight, so a web page on another site cannot POST here from the operator's browser."""
    if x_ops != "1":
        raise HTTPException(403, "missing X-Ops header")


router = APIRouter()
# scale is deliberately absent (needs gateway load-balancing); rollback_image goes back to the known-good tag.
GOOD_TAG = "v1"
ACTIONS = {"restart_container": "low", "rollback_image": "medium", "isolate_service": "high"}
SLO = {"latency_p95": 0.2, "error_rate": 0.05, "cpu_pct": 80}  # verify: every service must be under these
VERIFY_WAIT, VERIFY_SAMPLES = 25, 3  # metric windows are 15 s, so wait before judging


def container(service):
    """all=True: a stopped service must still be found, so restart_container can bring it back."""
    return next(c for c in dk.containers.list(all=True) if c.labels.get("com.docker.compose.service") == service)


def _network(c):
    return next(n for n in c.attrs["NetworkSettings"]["Networks"] if n.endswith("_default"))


def recreate(c, service, tag):
    """Replace the container with the same config on another image tag (compose service label and network alias kept)."""
    dk.images.get(f"trivoora-app:{tag}")  # raises before anything is stopped if the target image is missing
    a, net = c.attrs, dk.networks.get(_network(c))
    ports = {p: int(b[0]["HostPort"]) for p, b in (a["HostConfig"]["PortBindings"] or {}).items()}
    name = c.name
    baked = set(dk.images.get(c.image.id).attrs["Config"]["Env"])  # image ENV (e.g. VERSION) must come from the new image
    env = [e for e in a["Config"]["Env"] if e not in baked]
    c.stop(timeout=5)
    c.remove()
    new = dk.containers.create(f"trivoora-app:{tag}", name=name, environment=env, labels={k: v for k, v in a["Config"]["Labels"].items() if k != "com.docker.compose.config-hash"},
                               ports=ports, restart_policy={"Name": "unless-stopped"})
    net.connect(new, aliases=[service])
    new.start()


def execute(action, service):
    c = container(service)
    if action == "rollback_image":
        recreate(c, service, GOOD_TAG)
    elif action == "restart_container":
        c.restart(timeout=5)
    elif action == "isolate_service":
        dk.networks.get(_network(c)).disconnect(c)


def undo(action, service):
    if action == "isolate_service":  # rollback path: reattach with the service alias so peers can resolve it again
        c = dk.containers.get(f"{__import__('os').environ.get('COMPOSE_PROJECT','trivoora')}-{service}-1")
        net = next(n for n in dk.networks.list() if n.name.endswith("_default") and "trivoora" in n.name)
        net.connect(c, aliases=[service])
    # restart_container / rollback_image: nothing to undo (restart is idempotent, the good image stays available)


def verify():
    """True if all services meet the SLO for VERIFY_SAMPLES consecutive samples."""
    time.sleep(VERIFY_WAIT)
    for _ in range(VERIFY_SAMPLES):
        try:
            smp = sample()
        except Exception as e:
            return False, f"sampling failed: {e!r}"
        missing = [f"{s}.{m}" for s in SERVICES for m in ("latency_p95", "cpu_pct") if (s, m) not in smp]
        if missing:  # a stopped service reports nothing; absence must never count as healthy
            return False, f"no data for {missing}"
        bad = {k: v for k, v in smp.items() if k[1] in SLO and v > SLO[k[1]]}
        if bad:
            return False, f"SLO breached: {bad}"
        time.sleep(5)
    return True, "all services within SLO"


def set_action(aid, status, result=None):
    with db() as c:
        c.execute("update actions set status=%s, result=coalesce(%s,result) where id=%s", (status, result, aid))


def advance(iid):
    """Run the next planned action: low risk automatically, anything else waits for a human."""
    with db() as c:
        row = c.execute("select id,action,service,risk from actions where incident_id=%s and status='planned' order by pos limit 1", (iid,)).fetchone()
        if not row:
            c.execute("update incidents set outcome='unresolved' where id=%s and outcome is null", (iid,))
            return audit(iid, "system", "plan_exhausted", "no remaining actions; needs human")
    aid, action, service, risk = row
    if risk == "low":
        audit(iid, "system", "auto_approved", f"#{aid} {action} {service} (risk low)")
        threading.Thread(target=run_action, args=(aid,), daemon=True).start()
    else:
        set_action(aid, "pending_approval")
        audit(iid, "system", "approval_required", f"#{aid} {action} {service} (risk {risk})")


def guarded(fn):
    """Run in a background thread without dying silently: a crash marks the action failed and the incident unresolved."""
    def wrapper(aid):
        try:
            fn(aid)
        except Exception as e:
            try:
                with db() as c:
                    iid, action, service = c.execute("select incident_id,action,service from actions where id=%s", (aid,)).fetchone()
                    c.execute("update actions set status='failed', result=%s where id=%s", (f"crashed: {e!r}", aid))
                    c.execute("update incidents set outcome='unresolved' where id=%s and outcome is null", (iid,))
                audit(iid, "system", "failed", f"#{aid} crashed: {e!r}")
                if action == "isolate_service":
                    undo(action, service)  # never leave a service cut off after a crash
            except Exception as e2:
                print("could not record crash:", repr(e2), flush=True)
    return wrapper


@guarded
def run_action(aid):
    with db() as c:
        iid, action, service = c.execute("select incident_id,action,service from actions where id=%s", (aid,)).fetchone()
    set_action(aid, "running")
    audit(iid, "system", "executing", f"#{aid} {action} {service}")
    try:
        execute(action, service)
    except Exception as e:
        set_action(aid, "failed", f"execution error: {e!r}")
        audit(iid, "system", "failed", f"#{aid} {e!r}")
        return advance(iid)
    finish(aid)


@guarded
def finish(aid):
    """Verify an executed action and record the outcome. Also used to resume an action a restart interrupted."""
    with db() as c:
        iid, action, service = c.execute("select incident_id,action,service from actions where id=%s", (aid,)).fetchone()
    ok, msg = verify()
    set_action(aid, "succeeded" if ok else "failed", msg)
    audit(iid, "system", "verified_ok" if ok else "verify_failed", f"#{aid} {msg}")
    if ok:
        with db() as c:
            c.execute("update incidents set outcome='resolved' where id=%s", (iid,))
            c.execute("update actions set status='expired' where incident_id=%s and status in ('planned','pending_approval')", (iid,))
    else:
        if action == "isolate_service":
            undo(action, service)
            audit(iid, "system", "rolled_back", f"#{aid} {action} {service}")
        advance(iid)


def resume_interrupted():
    """After an ops-brain restart, actions left 'running' are re-verified rather than forgotten.
    shortcut: if the restart hit before the action executed, verify fails and the plan moves to its next action; the lost one is not retried."""
    with db() as c:
        rows = c.execute("select id,incident_id from actions where status='running'").fetchall()
    for aid, iid in rows:
        audit(iid, "system", "resumed", f"#{aid} was running when ops-brain restarted; re-verifying")
        threading.Thread(target=finish, args=(aid,), daemon=True).start()


def submit_plan(iid, root_cause, evidence, actions, actor="ai"):
    """Single entry point for plans (LLM or operator). Rejects anything outside the allow-list."""
    for a in actions:
        if a.get("action") not in ACTIONS or a.get("service") not in SERVICES:
            raise ValueError(f"not allowed: {a}")
    with db() as c:
        c.execute("insert into diagnoses(incident_id,root_cause,evidence) values(%s,%s,%s) on conflict do nothing", (iid, root_cause, __import__("json").dumps(evidence)))
        for i, a in enumerate(actions):
            c.execute("insert into actions(incident_id,pos,action,service,risk,status) values(%s,%s,%s,%s,%s,'planned')", (iid, i, a["action"], a["service"], ACTIONS[a["action"]]))
    audit(iid, actor, "diagnosed", root_cause)
    audit(iid, actor, "planned", actions)
    advance(iid)


class Plan(BaseModel):
    root_cause: str
    evidence: list[str]
    actions: list[dict]


@router.post("/incidents/{iid}/plan", dependencies=[Depends(require_ops_header)])
def plan(iid: int, p: Plan):
    try:
        submit_plan(iid, p.root_cause, p.evidence, p.actions, actor="operator")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


def _claim(aid, new_status):
    """Move an action out of pending_approval in a single UPDATE. Only one caller can win, and not once the incident is resolved."""
    with db() as c:
        row = c.execute("""update actions set status=%s where id=%s and status='pending_approval'
            and incident_id in (select id from incidents where outcome is null) returning incident_id""", (new_status, aid)).fetchone()
    if not row:
        raise HTTPException(409, "action is not awaiting approval")
    return row[0]


@router.post("/actions/{aid}/approve", dependencies=[Depends(require_ops_header)])
def approve(aid: int):
    iid = _claim(aid, "running")
    audit(iid, "human", "approved", f"#{aid}")
    threading.Thread(target=run_action, args=(aid,), daemon=True).start()
    return {"ok": True}


@router.post("/actions/{aid}/reject", dependencies=[Depends(require_ops_header)])
def reject(aid: int):
    iid = _claim(aid, "rejected")
    audit(iid, "human", "rejected", f"#{aid}")
    advance(iid)
    return {"ok": True}


@router.post("/actions/{aid}/undo", dependencies=[Depends(require_ops_header)])
def undo_action(aid: int):
    with db() as c:
        row = c.execute("select incident_id,action,service from actions where id=%s", (aid,)).fetchone()
    if not row:
        raise HTTPException(404)
    undo(row[1], row[2])
    audit(row[0], "human", "rolled_back", f"#{aid} {row[1]} {row[2]}")
    return {"ok": True}


@router.get("/incidents/{iid}")
def detail(iid: int):
    with db() as c:
        inc = c.execute("select status,outcome,started_at from incidents where id=%s", (iid,)).fetchone()
        dx = c.execute("select root_cause,evidence from diagnoses where incident_id=%s", (iid,)).fetchone()
        acts = c.execute("select id,action,service,risk,status,result from actions where incident_id=%s order by pos", (iid,)).fetchall()
        log = c.execute("select at,actor,event,detail from audit_log where incident_id=%s order by id", (iid,)).fetchall()
    if not inc:
        raise HTTPException(404)
    return {"status": inc[0], "outcome": inc[1], "started_at": inc[2], "diagnosis": dx and {"root_cause": dx[0], "evidence": dx[1]},
            "actions": [dict(zip(("id", "action", "service", "risk", "status", "result"), a)) for a in acts],
            "timeline": [dict(zip(("at", "actor", "event", "detail"), l)) for l in log]}
