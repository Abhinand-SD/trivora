"""Self-checks for the safety paths. Run inside the ops-brain container:  python test_remediate.py"""
import remediate
from fastapi import HTTPException
from common import db, init_db

REAL_RUN_ACTION = remediate.run_action  # other tests stub the module attribute


def test_verify_fails_when_a_service_has_no_data():
    remediate.time.sleep = lambda s: None
    full = {(s, m): 0.01 for s in remediate.SERVICES for m in ("latency_p95", "cpu_pct", "error_rate")}
    remediate.sample = lambda: full
    assert remediate.verify()[0] is True
    gateway_down = {k: v for k, v in full.items() if k[0] != "gateway"}
    remediate.sample = lambda: gateway_down
    ok, msg = remediate.verify()
    assert not ok and "gateway" in msg, (ok, msg)  # before the fix this returned (True, "all services within SLO")


def test_double_approve_runs_once():
    init_db()
    started = []
    remediate.run_action = lambda aid: started.append(aid)
    with db() as c:
        iid = c.execute("insert into incidents default values returning id").fetchone()[0]
        aid = c.execute("insert into actions(incident_id,pos,action,service,risk,status) values(%s,0,'restart_container','orders','low','pending_approval') returning id", (iid,)).fetchone()[0]
    try:
        remediate.approve(aid)
        try:
            remediate.approve(aid)
            raise AssertionError("second approve must be refused")
        except HTTPException as e:
            assert e.status_code == 409
        try:
            remediate.reject(aid)
            raise AssertionError("reject after approve must be refused")
        except HTTPException as e:
            assert e.status_code == 409
        assert started == [aid], started
    finally:
        with db() as c:
            for t in ("audit_log", "actions"):
                c.execute(f"delete from {t} where incident_id=%s", (iid,))
            c.execute("delete from incidents where id=%s", (iid,))


def test_resolved_incident_refuses_approval():
    init_db()
    with db() as c:
        iid = c.execute("insert into incidents(outcome) values('resolved') returning id").fetchone()[0]
        aid = c.execute("insert into actions(incident_id,pos,action,service,risk,status) values(%s,0,'isolate_service','orders','high','pending_approval') returning id", (iid,)).fetchone()[0]
    try:
        remediate.approve(aid)
        raise AssertionError("approval on a resolved incident must be refused")
    except HTTPException as e:
        assert e.status_code == 409
    finally:
        with db() as c:
            c.execute("delete from actions where incident_id=%s", (iid,))
            c.execute("delete from audit_log where incident_id=%s", (iid,))
            c.execute("delete from incidents where id=%s", (iid,))


def test_post_needs_ops_header():
    try:
        remediate.require_ops_header(None)
        raise AssertionError("must refuse without header")
    except HTTPException as e:
        assert e.status_code == 403
    remediate.require_ops_header("1")


def test_recreate_checks_image_first():
    class NoImage:
        def get(self, name):
            raise LookupError(name)
    class Untouched:  # any use of the container would raise AttributeError
        pass
    remediate.dk = type("D", (), {"images": NoImage()})()
    try:
        remediate.recreate(Untouched(), "orders", "nope")
        raise AssertionError("must fail on a missing image")
    except LookupError:
        pass


def test_crashed_action_is_recorded():
    init_db()
    with db() as c:
        iid = c.execute("insert into incidents default values returning id").fetchone()[0]
        aid = c.execute("insert into actions(incident_id,pos,action,service,risk,status) values(%s,0,'restart_container','orders','low','planned') returning id", (iid,)).fetchone()[0]
    remediate.execute = lambda a, s: None
    def boom():
        raise RuntimeError("db went away")
    remediate.verify = boom
    try:
        REAL_RUN_ACTION(aid)  # must not raise
        with db() as c:
            st, res = c.execute("select status,result from actions where id=%s", (aid,)).fetchone()
            out = c.execute("select outcome from incidents where id=%s", (iid,)).fetchone()[0]
        assert st == "failed" and "crashed" in res and out == "unresolved", (st, res, out)
    finally:
        with db() as c:
            for t in ("audit_log", "actions"):
                c.execute(f"delete from {t} where incident_id=%s", (iid,))
            c.execute("delete from incidents where id=%s", (iid,))


def test_agent_is_retried():
    import agent, main
    calls = []
    def flaky(iid):
        calls.append(iid)
        if len(calls) < 3:
            raise RuntimeError("429")
        return "done"
    agent.investigate = flaky
    main.time.sleep = lambda s: None
    init_db()
    with db() as c:
        iid = c.execute("insert into incidents default values returning id").fetchone()[0]
    try:
        main.run_agent(iid)
        assert len(calls) == 3, calls
    finally:
        with db() as c:
            c.execute("delete from audit_log where incident_id=%s", (iid,))
            c.execute("delete from incidents where id=%s", (iid,))


if __name__ == "__main__":
    test_verify_fails_when_a_service_has_no_data()
    test_double_approve_runs_once()
    test_resolved_incident_refuses_approval()
    test_post_needs_ops_header()
    test_recreate_checks_image_first()
    test_crashed_action_is_recorded()
    test_agent_is_retried()
    print("remediate checks ok")
