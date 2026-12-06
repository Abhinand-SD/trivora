"use client";
import { useEffect, useState } from "react";

const j = (u, o) => fetch("/api/" + u, o).then(r => r.json());
const C = { ok: "var(--ok)", warn: "var(--warn)", fail: "var(--fail)" };
const RISK = { low: C.ok, medium: C.warn, high: C.fail };
const ACTION = { restart_container: "Restart container", rollback_image: "Roll back to last good image", isolate_service: "Isolate from network" };
const STATE = { planned: ["Queued", "var(--muted)"], pending_approval: ["Needs approval", C.warn], running: ["Running", C.warn], succeeded: ["Fixed it", C.ok], failed: ["Did not fix it", C.fail], rejected: ["Rejected", "var(--muted)"] };
const ACTOR = { ai: C.ok, human: C.warn, system: "var(--muted)", operator: C.warn };
const num = (v, d = 0) => (v == null ? "–" : v.toFixed(d));

function health(s) {  // same thresholds the verifier uses
  if (s.error_rate > 0.05 || s.latency_p95 > 0.5 || s.cpu_pct > 80 || /bad/.test(s.image || "")) return "fail";
  if (s.latency_p95 > 0.2) return "warn";
  return "ok";
}

function Spark({ values, color }) {
  if (values.length < 2) return <svg className="spark" />;
  const max = Math.max(...values, 0.05), W = 200, H = 38;
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * W},${H - 3 - (v / max) * (H - 8)}`).join(" ");
  return <svg className="spark" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
    <polyline points={pts} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" /></svg>;
}

function Node({ name, s, hist }) {
  const h = health(s || {}), c = C[h];
  return <article className="node" style={{ "--c": c }} aria-label={`${name}: ${h === "ok" ? "healthy" : h === "warn" ? "degraded" : "failing"}`}>
    <div className="node-head"><h2>{name}</h2><span className={"tag" + (/bad/.test(s?.image || "") ? " bad" : "")}>{s?.image?.replace("trivoora-app:", "") ?? "?"}</span></div>
    <div className="big">{s?.latency_p95 != null ? num(s.latency_p95 * 1000) : "–"}<small>ms p95</small></div>
    <Spark values={hist} color={c} />
    <div className="vitals">
      <div>Errors <b>{num((s?.error_rate ?? 0) * 100, 1)}%</b></div>
      <div>Memory <b>{num(s?.mem_mb)} MB</b></div>
      <div style={{ gridColumn: "1 / -1" }}>CPU <b>{num(s?.cpu_pct)}%</b>
        <div className="bar"><i style={{ width: `${Math.min(100, s?.cpu_pct ?? 0)}%` }} /></div></div>
    </div>
  </article>;
}

export default function Page() {
  const [status, setStatus] = useState({}), [incs, setIncs] = useState([]), [audit, setAudit] = useState([]);
  const [sel, setSel] = useState(null), [detail, setDetail] = useState(null), [err, setErr] = useState(false), [hist, setHist] = useState({});

  async function refresh() {
    try {
      const [s, i, a] = await Promise.all([j("status"), j("incidents"), j("audit")]);
      setStatus(s); setIncs(i); setAudit(a); setErr(false);
      setHist(h => Object.fromEntries(Object.entries(s).map(([k, v]) => [k, [...(h[k] || []), v.latency_p95].filter(x => x != null).slice(-40)])));
      const id = sel ?? i[0]?.id;
      if (id) setDetail({ id, ...(await j("incidents/" + id)) });
    } catch { setErr(true); }
  }
  useEffect(() => { refresh(); const t = setInterval(refresh, 3000); return () => clearInterval(t); }, [sel]);
  const [busy, setBusy] = useState(null);
  const act = async (id, verb) => { setBusy(id); try { await j(`actions/${id}/${verb}`, { method: "POST", headers: { "X-Ops": "1" } }); await refresh(); } finally { setBusy(null); } };

  const names = ["gateway", "orders", "payments"];
  const levels = names.map(n => health(status[n] || {}));
  const open = incs.find(i => i.status === "open");
  const pending = (detail?.actions || []).filter(a => a.status === "pending_approval");
  const ok = detail?.timeline?.find(t => t.event === "verified_ok");
  const secs = ok && Math.round((new Date(ok.at) - new Date(detail.started_at)) / 1000);
  const headline = err ? ["Can't reach the ops brain", "fail"]
    : open ? [`Incident ${open.id} is open`, "fail"]
    : levels.includes("fail") ? ["A service is failing", "fail"]
    : levels.includes("warn") ? ["A service is slow", "warn"] : ["All services healthy", "ok"];

  return <main className="wrap">
    <header className="top">
      <h1 className="brand">Trivora</h1>
      <div className="statusline" role="status" aria-live="polite">
        <span className="dot live" style={{ "--c": C[headline[1]] }} />{headline[0]}</div>
    </header>

    {pending.length > 0 && <section className="approve" aria-label="Waiting for your approval">
      {pending.map(a => <div className="row" key={a.id}>
        <div><strong>{ACTION[a.action] || a.action} on {a.service}</strong> <span className="muted">needs your approval ({a.risk} risk)</span></div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn" disabled={busy === a.id} onClick={() => act(a.id, "approve")}>Approve</button>
          <button className="btn ghost" disabled={busy === a.id} onClick={() => act(a.id, "reject")}>Reject</button></div>
      </div>)}
    </section>}

    <section className="chain" aria-label="Service dependency chain">
      {names.map((n, i) => [
        i > 0 && <div key={n + "l"} className="link" style={{ "--c": C[levels[i]] }} aria-hidden="true" />,
        <Node key={n} name={n} s={status[n]} hist={hist[n] || []} />])}
    </section>

    <div className="main">
      <nav className="side" aria-label="Incidents">
        <h3>Incidents</h3>
        {incs.length === 0 && <p className="muted">None yet. Inject a fault to see one.</p>}
        {incs.slice(0, 12).map(i => <button key={i.id} className="inc" aria-current={detail?.id === i.id} onClick={() => setSel(i.id)}>
          <span className="dot" style={{ "--c": i.status === "open" ? C.fail : i.outcome === "resolved" ? C.ok : "var(--muted)" }} />
          <span>Incident {i.id}<small>{i.status === "open" ? "Open" : i.outcome === "resolved" ? "Resolved" : "Closed"}, {i.alerts} alerts</small></span>
        </button>)}
      </nav>

      <div>
        {detail?.status ? <>
          <section className="sec">
            <h3>Root cause</h3>
            {detail.diagnosis ? <>
              <p className="root">{detail.diagnosis.root_cause}</p>
              <ul className="evidence">{detail.diagnosis.evidence.map((e, k) => <li key={k}>{e}</li>)}</ul>
            </> : <p className="muted">The AI is investigating. Alerts are grouped for a few seconds first.</p>}
          </section>

          {detail.outcome === "resolved" && <section className="sec recovery">
            <span className="num">{secs}s</span><span>from first alert to a verified recovery</span></section>}

          {detail.actions.length > 0 && <section className="sec">
            <h3>Fixes, in the order they are tried</h3>
            <ol className="actions">{detail.actions.map(a => { const [label, col] = STATE[a.status] || [a.status, "var(--muted)"]; return <li className="act" key={a.id}>
              <div><div className="what">{ACTION[a.action] || a.action} on {a.service}</div>{a.result && <div className="res">{a.result}</div>}</div>
              <div style={{ display: "grid", gap: 6, justifyItems: "end" }}>
                <span className="risk" style={{ "--c": RISK[a.risk] }}>{a.risk} risk</span>
                <span className="state" style={{ "--c": col }}>{label}</span></div>
            </li>; })}</ol>
          </section>}

          <section className="sec">
            <h3>Timeline</h3>
            <ol className="rail">{detail.timeline.map((t, k) => <li key={k} style={{ "--c": ACTOR[t.actor] || "var(--muted)" }}>
              <time>{new Date(t.at).toLocaleTimeString()}</time>{t.actor} {t.event.replace(/_/g, " ")} <span className="d">{t.detail.slice(0, 110)}</span></li>)}</ol>
          </section>
        </> : <p className="muted">Select an incident to see its diagnosis, fixes and timeline.</p>}

        <details className="audit">
          <summary>Audit log ({audit.length} recent entries)</summary>
          <div className="auditlist">{audit.map((t, k) => <div key={k}>{new Date(t.at).toLocaleTimeString()} incident {t.incident_id}, {t.actor} {t.event.replace(/_/g, " ")}: {t.detail.slice(0, 100)}</div>)}</div>
        </details>
      </div>
    </div>
  </main>;
}
