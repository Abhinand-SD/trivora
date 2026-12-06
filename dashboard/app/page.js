"use client";
import { useEffect, useState } from "react";

const j = (u, o) => fetch("/api/" + u, o).then(r => r.json());
const box = { background: "#1a2129", borderRadius: 8, padding: 16, marginBottom: 16 };
const btn = c => ({ background: c, color: "#fff", border: 0, borderRadius: 6, padding: "6px 14px", cursor: "pointer", marginRight: 8 });
const RISK = { low: "#3fb950", medium: "#d29922", high: "#f85149" };
const f = (v, d = 2) => (v == null ? "–" : v.toFixed(d));

function health(s) {  // same thresholds as the verifier's SLO
  if (s.error_rate > 0.05 || s.latency_p95 > 0.5 || s.cpu_pct > 80) return "#f85149";
  if (s.latency_p95 > 0.2) return "#d29922";
  return "#3fb950";
}

export default function Page() {
  const [status, setStatus] = useState({}), [incs, setIncs] = useState([]), [audit, setAudit] = useState([]);
  const [sel, setSel] = useState(null), [detail, setDetail] = useState(null), [err, setErr] = useState(null);

  async function refresh() {
    try {
      const [s, i, a] = await Promise.all([j("status"), j("incidents"), j("audit")]);
      setStatus(s); setIncs(i); setAudit(a); setErr(null);
      const id = sel ?? i[0]?.id;
      if (id) setDetail({ id, ...(await j("incidents/" + id)) });
    } catch (e) { setErr("ops brain unreachable"); }
  }
  useEffect(() => { refresh(); const t = setInterval(refresh, 3000); return () => clearInterval(t); }, [sel]);
  const act = async (id, verb) => { await j(`actions/${id}/${verb}`, { method: "POST" }); refresh(); };

  const ok = detail?.timeline.find(t => t.event === "verified_ok");
  const secs = ok && Math.round((new Date(ok.at) - new Date(detail.started_at)) / 1000);

  return <main style={{ maxWidth: 1100, margin: "0 auto", padding: 24 }}>
    <h1 style={{ marginTop: 0 }}>Trivora {err && <small style={{ color: "#f85149" }}>· {err}</small>}</h1>

    <section style={{ display: "flex", gap: 16 }}>
      {Object.entries(status).map(([name, s]) => <div key={name} style={{ ...box, flex: 1, borderLeft: `6px solid ${health(s)}` }}>
        <b>{name}</b> <small style={{ opacity: .6 }}>{s.image}</small>
        <div style={{ marginTop: 8, fontSize: 14, lineHeight: 1.6 }}>p95 {f(s.latency_p95, 3)}s · err {f((s.error_rate ?? 0) * 100, 1)}%<br />cpu {f(s.cpu_pct, 0)}% · mem {f(s.mem_mb, 0)} MB</div>
      </div>)}
    </section>

    <section style={{ display: "flex", gap: 16, alignItems: "flex-start" }}>
      <div style={{ ...box, width: 260 }}>
        <b>Incidents</b>
        {incs.length === 0 && <p style={{ opacity: .6 }}>None. All quiet.</p>}
        {incs.map(i => <div key={i.id} onClick={() => setSel(i.id)} style={{ padding: 8, cursor: "pointer", borderRadius: 6, background: detail?.id === i.id ? "#27313c" : "none" }}>
          #{i.id} <span style={{ color: i.status === "open" ? "#f85149" : "#8b949e" }}>{i.status}</span>{i.outcome && <> · {i.outcome}</>}
          <div style={{ fontSize: 12, opacity: .6 }}>{i.alerts} alerts</div></div>)}
      </div>

      <div style={{ flex: 1 }}>
        {detail?.status && <>
          <div style={box}>
            <b>Incident #{detail.id} root cause</b>
            {detail.diagnosis ? <>
              <p>{detail.diagnosis.root_cause}</p>
              <ul style={{ fontSize: 14, opacity: .85 }}>{detail.diagnosis.evidence.map((e, k) => <li key={k}>{e}</li>)}</ul>
            </> : <p style={{ opacity: .6 }}>Waiting for diagnosis…</p>}
          </div>

          <div style={box}>
            <b>Actions</b>
            {detail.actions.map(a => <div key={a.id} style={{ padding: "8px 0", borderTop: "1px solid #27313c" }}>
              <span style={{ color: RISK[a.risk] }}>● {a.risk}</span> {a.action} → <b>{a.service}</b> · {a.status}
              {a.result && <div style={{ fontSize: 12, opacity: .6 }}>{a.result}</div>}
              {a.status === "pending_approval" && <div style={{ marginTop: 6 }}>
                <button style={btn("#238636")} onClick={() => act(a.id, "approve")}>Approve</button>
                <button style={btn("#6e7681")} onClick={() => act(a.id, "reject")}>Reject</button></div>}
            </div>)}
          </div>

          <div style={box}>
            <b>Recovery report</b>
            <p style={{ margin: "8px 0 0" }}>{detail.outcome === "resolved" ? `Resolved ${secs}s after first alert.` : `Outcome: ${detail.outcome ?? "in progress"}.`}</p>
          </div>

          <div style={box}>
            <b>Timeline</b>
            {detail.timeline.map((t, k) => <div key={k} style={{ fontSize: 13, padding: "3px 0" }}>
              <span style={{ opacity: .5 }}>{new Date(t.at).toLocaleTimeString()}</span> <b>{t.actor}</b> {t.event} <span style={{ opacity: .7 }}>{t.detail.slice(0, 120)}</span></div>)}
          </div>
        </>}
      </div>
    </section>

    <section style={box}>
      <b>Audit log</b>
      {audit.map((t, k) => <div key={k} style={{ fontSize: 12, padding: "2px 0", fontFamily: "monospace" }}>
        {new Date(t.at).toLocaleTimeString()} inc#{t.incident_id} {t.actor} {t.event} {t.detail.slice(0, 100)}</div>)}
    </section>
  </main>;
}
