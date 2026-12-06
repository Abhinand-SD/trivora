"""Self-checks for the safety paths. Run inside the ops-brain container:  python test_remediate.py"""
import remediate
from fastapi import HTTPException
from common import db, init_db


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


if __name__ == "__main__":
    test_verify_fails_when_a_service_has_no_data()
    test_double_approve_runs_once()
    print("remediate checks ok")
